"""Supabase implementation of the repository Protocols — the only module that imports `supabase`.

Table, view and RPC names live here and nowhere else. Every call goes through PostgREST, either with the
caller's JWT (row-level security applies) or with the service role (settings and Vault keys only).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import httpx
from postgrest.exceptions import APIError
from supabase import AsyncClient, AsyncClientOptions, acreate_client

from .config import CoreConfig
from .errors import Conflict, FoodiesError, InvalidInput, NotAllowed, NotFound, UpstreamError
from .models import (
    Affinity,
    AgentSettings,
    Conversation,
    ConversationOverview,
    Feedback,
    FeedbackWithContext,
    MenuItem,
    Message,
    OrderLine,
    OrderLineIn,
    OrderRow,
    Preference,
    Profile,
    Provider,
    ProviderKeyStatus,
    RatedItem,
    Rating,
    Restaurant,
    ToolCallLog,
    UserOverview,
    UserSummary,
)

_ERRORS: dict[str, type[FoodiesError]] = {
    "42501": NotAllowed,  # insufficient privilege / RLS
    "PGRST301": NotAllowed,  # JWT invalid
    "PGRST303": NotAllowed,  # JWT expired
    "P0002": NotFound,
    "PGRST116": NotFound,  # .single() with no row
    "22023": InvalidInput,
    "22P02": InvalidInput,  # invalid text representation (e.g. bad uuid)
    "23502": InvalidInput,
    "23503": InvalidInput,  # foreign key
    "23514": InvalidInput,  # check constraint
    "23505": Conflict,
}


async def _run(query: Any) -> Any:
    """Execute a PostgREST request and translate failures into core errors."""
    try:
        return (await query.execute()).data
    except APIError as e:
        raise _ERRORS.get(e.code or "", UpstreamError)(e.message or "Database error") from e
    except httpx.HTTPError as e:
        raise UpstreamError(f"Database unreachable: {type(e).__name__}") from e


def _one(data: Any, what: str) -> dict[str, Any]:
    """First row of a result (RPCs may return an object or a one-element list)."""
    if isinstance(data, list):
        data = data[0] if data else None
    if not data:
        raise NotFound(f"{what} not found")
    return data


def _embedded(value: Any) -> dict[str, Any] | None:
    """A to-one embed comes back as an object, a list or null depending on how PostgREST sees the FK."""
    if isinstance(value, list):
        return value[0] if value else None
    return value


class _Repo:
    def __init__(self, client: AsyncClient):
        self.db = client


class SupabaseRestaurantRepo(_Repo):
    async def list_active(self) -> list[Restaurant]:
        rows = await _run(self.db.table("restaurants").select("*").eq("is_active", True).order("name"))
        return [Restaurant(**r) for r in rows]

    async def get(self, restaurant_id: UUID) -> Restaurant:
        rows = await _run(self.db.table("restaurants").select("*").eq("id", str(restaurant_id)))
        return Restaurant(**_one(rows, "Restaurant"))


class SupabaseMenuRepo(_Repo):
    async def list_for_restaurant(self, restaurant_id: UUID) -> list[MenuItem]:
        q = self.db.table("menu_items").select("*").eq("restaurant_id", str(restaurant_id))
        return [MenuItem(**r) for r in await _run(q.order("category").order("name"))]

    async def get_many(self, ids: list[UUID]) -> list[MenuItem]:
        if not ids:
            return []
        rows = await _run(self.db.table("menu_items").select("*").in_("id", [str(i) for i in ids]))
        return [MenuItem(**r) for r in rows]


class SupabasePreferenceRepo(_Repo):
    async def list(self, user_id: UUID, include_history: bool = False) -> list[Preference]:
        q = self.db.table("user_preferences").select("*").eq("user_id", str(user_id))
        if not include_history:
            q = q.eq("status", "active")
        return [Preference(**r) for r in await _run(q.order("created_at"))]

    async def remember(self, kind, subject, strength, value, source, evidence, conversation_id) -> Preference:
        params = {
            "p_kind": kind, "p_subject": subject, "p_strength": strength, "p_value": value,
            "p_source": source, "p_evidence": evidence,
            "p_conversation_id": str(conversation_id) if conversation_id else None,
        }
        return Preference(**_one(await _run(self.db.rpc("remember_preference", params)), "Preference"))

    async def retract(self, preference_id: UUID) -> Preference:
        data = await _run(self.db.rpc("retract_preference", {"p_id": str(preference_id)}))
        return Preference(**_one(data, "Preference"))


class SupabaseTasteRepo(_Repo):
    async def affinities(self, user_id: UUID) -> list[Affinity]:
        rows = await _run(self.db.table("taste_affinity").select("*").eq("user_id", str(user_id)))
        return [Affinity(**r) for r in rows]

    async def rated_items(self, user_id: UUID, limit: int = 50) -> list[RatedItem]:
        q = self.db.table("rated_items").select("*").eq("user_id", str(user_id))
        return [RatedItem(**r) for r in await _run(q.order("rated_at", desc=True).limit(limit))]


_ORDER_SELECT = "*, restaurants(name), order_items(*, ratings(*))"


def _order_row(r: dict[str, Any]) -> OrderRow:
    lines = []
    for li in r.get("order_items") or []:
        rating = _embedded(li.get("ratings"))
        lines.append(OrderLine(**li, rating=Rating(**rating) if rating else None))
    restaurant = _embedded(r.get("restaurants")) or {}
    return OrderRow(
        **{k: v for k, v in r.items() if k not in ("order_items", "restaurants", "status")},
        lifecycle=r["status"],
        restaurant_name=restaurant.get("name", ""),
        items=lines,
    )


class SupabaseOrderRepo(_Repo):
    async def create_draft(self, restaurant_id: UUID, lines: list[OrderLineIn],
                           conversation_id: UUID | None) -> UUID:
        params = {
            "p_restaurant_id": str(restaurant_id),
            "p_items": [li.model_dump(mode="json") for li in lines],
            "p_conversation_id": str(conversation_id) if conversation_id else None,
        }
        return UUID(_one(await _run(self.db.rpc("create_draft_order", params)), "Order")["id"])

    async def confirm(self, order_id: UUID) -> None:
        await _run(self.db.rpc("confirm_order", {"p_order_id": str(order_id)}))

    async def cancel(self, order_id: UUID) -> None:
        await _run(self.db.rpc("cancel_order", {"p_order_id": str(order_id)}))

    async def get(self, order_id: UUID) -> OrderRow:
        rows = await _run(self.db.table("orders").select(_ORDER_SELECT).eq("id", str(order_id)))
        return _order_row(_one(rows, "Order"))

    async def list_for_user(self, user_id: UUID, limit: int = 20) -> list[OrderRow]:
        q = self.db.table("orders").select(_ORDER_SELECT).eq("user_id", str(user_id))
        return [_order_row(r) for r in await _run(q.order("created_at", desc=True).limit(limit))]


class SupabaseRatingRepo(_Repo):
    async def rate(self, order_item_id: UUID, stars: int, comment: str | None) -> Rating:
        params = {"p_order_item_id": str(order_item_id), "p_stars": stars, "p_comment": comment}
        return Rating(**_one(await _run(self.db.rpc("rate_order_item", params)), "Rating"))


def _message(r: dict[str, Any]) -> Message:
    fb = _embedded(r.get("message_feedback"))
    calls = r.get("tool_calls")
    return Message(
        **{k: v for k, v in r.items() if k not in ("message_feedback", "tool_calls", "user_id")},
        tool_calls=[ToolCallLog(**c) for c in calls] if calls is not None else None,
        feedback=Feedback(**fb) if fb else None,
    )


class SupabaseConversationRepo(_Repo):
    async def create(self, title: str) -> Conversation:
        rows = await _run(self.db.table("conversations").insert({"title": title}))
        return Conversation(**_one(rows, "Conversation"))

    async def get(self, conversation_id: UUID) -> Conversation:
        rows = await _run(self.db.table("conversations").select("*").eq("id", str(conversation_id)))
        return Conversation(**_one(rows, "Conversation"))

    async def overview(self, conversation_id: UUID) -> ConversationOverview:
        q = self.db.table("conversation_overview").select("*").eq("id", str(conversation_id))
        return ConversationOverview(**_one(await _run(q), "Conversation"))

    async def list_overview(self, user_id: UUID | None, limit: int, offset: int) -> list[ConversationOverview]:
        q = self.db.table("conversation_overview").select("*")
        if user_id is not None:
            q = q.eq("user_id", str(user_id))
        q = q.order("updated_at", desc=True).range(offset, offset + limit - 1)
        return [ConversationOverview(**r) for r in await _run(q)]

    async def update(self, conversation_id: UUID, *, title: str | None = None,
                     current_restaurant_id: UUID | None = None, clear_restaurant: bool = False) -> Conversation:
        patch: dict[str, Any] = {}
        if title is not None:
            patch["title"] = title
        if current_restaurant_id is not None or clear_restaurant:
            patch["current_restaurant_id"] = str(current_restaurant_id) if current_restaurant_id else None
        if not patch:
            return await self.get(conversation_id)
        rows = await _run(self.db.table("conversations").update(patch).eq("id", str(conversation_id)))
        return Conversation(**_one(rows, "Conversation"))

    async def delete(self, conversation_id: UUID) -> None:
        rows = await _run(self.db.table("conversations").delete().eq("id", str(conversation_id)))
        _one(rows, "Conversation")

    async def add_message(self, conversation_id: UUID, role: str, content: str,
                          tool_calls: list[ToolCallLog] | None) -> Message:
        row = {
            "conversation_id": str(conversation_id), "role": role, "content": content,
            "tool_calls": [c.model_dump(mode="json") for c in tool_calls] if tool_calls is not None else None,
        }
        return _message(_one(await _run(self.db.table("messages").insert(row)), "Message"))

    async def messages(self, conversation_id: UUID) -> list[Message]:
        q = self.db.table("messages").select("*, message_feedback(*)").eq("conversation_id", str(conversation_id))
        return [_message(r) for r in await _run(q.order("created_at"))]

    async def set_feedback(self, message_id: UUID, helpful: bool, comment: str | None) -> Feedback:
        row = {"message_id": str(message_id), "helpful": helpful, "comment": comment}
        rows = await _run(self.db.table("message_feedback").upsert(row, on_conflict="message_id"))
        return Feedback(**_one(rows, "Feedback"))

    async def all_feedback(self) -> list[FeedbackWithContext]:
        q = self.db.table("message_feedback").select("*, messages(content, conversation_id)")
        rows = await _run(q.order("created_at", desc=True))
        user_ids = sorted({r["user_id"] for r in rows})
        emails: dict[str, str] = {}
        if user_ids:
            profiles = await _run(self.db.table("profiles").select("id, email").in_("id", user_ids))
            emails = {p["id"]: p["email"] for p in profiles}
        out = []
        for r in rows:
            msg = _embedded(r.get("messages")) or {}
            content = msg.get("content", "")
            out.append(FeedbackWithContext(
                message_id=r["message_id"], helpful=r["helpful"], comment=r.get("comment"),
                created_at=r["created_at"], conversation_id=msg.get("conversation_id"),
                message_excerpt=content[:200] + ("…" if len(content) > 200 else ""),
                user_email=emails.get(r["user_id"], ""),
            ))
        return out

    async def count_messages(self, role: str) -> int:
        q = self.db.table("messages").select("id", count="exact", head=True).eq("role", role)
        try:
            return (await q.execute()).count or 0
        except APIError as e:
            raise _ERRORS.get(e.code or "", UpstreamError)(e.message or "Database error") from e
        except httpx.HTTPError as e:
            raise UpstreamError(f"Database unreachable: {type(e).__name__}") from e


class SupabaseProfileRepo(_Repo):
    async def get(self, user_id: UUID) -> Profile:
        rows = await _run(self.db.table("profiles").select("*").eq("id", str(user_id)))
        return Profile(**_one(rows, "Profile"))

    async def update(self, user_id: UUID, *, display_name: str | None, locale: str | None) -> Profile:
        patch = {k: v for k, v in {"display_name": display_name, "locale": locale}.items() if v is not None}
        rows = await _run(self.db.table("profiles").update(patch).eq("id", str(user_id)))
        return Profile(**_one(rows, "Profile"))

    async def list_overview(self) -> list[UserOverview]:
        rows = await _run(self.db.table("user_overview").select("*").order("created_at"))
        return [UserOverview(**r) for r in rows]


class SupabaseSummaryRepo(_Repo):
    async def get(self, user_id: UUID) -> UserSummary | None:
        rows = await _run(self.db.table("user_summaries").select("*").eq("user_id", str(user_id)))
        return UserSummary(**rows[0]) if rows else None

    async def save(self, user_id: UUID, summary: str, model: str) -> UserSummary:
        row = {"user_id": str(user_id), "summary": summary, "model": model,
               "generated_at": datetime.now(UTC).isoformat()}
        rows = await _run(self.db.table("user_summaries").upsert(row, on_conflict="user_id"))
        return UserSummary(**_one(rows, "Summary"))


class SupabaseSettingsRepo(_Repo):
    async def get(self) -> AgentSettings:
        rows = await _run(self.db.table("agent_settings").select("*").eq("id", 1))
        return AgentSettings(**_one(rows, "Agent settings"))

    async def update(self, patch: dict[str, Any], updated_by: UUID | None) -> AgentSettings:
        row = {**patch, "updated_by": str(updated_by) if updated_by else None}
        rows = await _run(self.db.table("agent_settings").update(row).eq("id", 1))
        return AgentSettings(**_one(rows, "Agent settings"))

    async def key_status(self) -> list[ProviderKeyStatus]:
        return [ProviderKeyStatus(**r) for r in await _run(self.db.rpc("provider_key_status")) or []]

    async def set_key(self, provider: Provider, api_key: str) -> None:
        await _run(self.db.rpc("set_provider_key", {"p_provider": provider, "p_api_key": api_key}))

    async def delete_key(self, provider: Provider) -> None:
        await _run(self.db.rpc("delete_provider_key", {"p_provider": provider}))

    async def get_key(self, provider: Provider) -> str | None:
        data = await _run(self.db.rpc("get_provider_key", {"p_provider": provider}))
        return data or None


class SupabaseRepositories:
    """A `Repositories` bundle over one Supabase client."""

    def __init__(self, client: AsyncClient):
        self.client = client
        self.restaurants = SupabaseRestaurantRepo(client)
        self.menu = SupabaseMenuRepo(client)
        self.preferences = SupabasePreferenceRepo(client)
        self.taste = SupabaseTasteRepo(client)
        self.orders = SupabaseOrderRepo(client)
        self.ratings = SupabaseRatingRepo(client)
        self.conversations = SupabaseConversationRepo(client)
        self.profiles = SupabaseProfileRepo(client)
        self.summaries = SupabaseSummaryRepo(client)
        self.settings = SupabaseSettingsRepo(client)

    @classmethod
    async def for_user(cls, cfg: CoreConfig, jwt: str) -> SupabaseRepositories:
        options = AsyncClientOptions(
            headers={"Authorization": f"Bearer {jwt}"}, auto_refresh_token=False, persist_session=False
        )
        client = await acreate_client(cfg.supabase_url, cfg.anon_key, options)
        client.postgrest.auth(jwt)
        return cls(client)

    @classmethod
    async def for_service(cls, cfg: CoreConfig) -> SupabaseRepositories:
        if not cfg.service_role_key:
            raise RuntimeError("SUPABASE_SERVICE_ROLE_KEY is required for the service facade")
        options = AsyncClientOptions(auto_refresh_token=False, persist_session=False)
        return cls(await acreate_client(cfg.supabase_url, cfg.service_role_key, options))
