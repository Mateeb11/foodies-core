"""In-memory fakes of the repository Protocols.

`World` holds the shared state (like the database); `FakeRepositories(world, user_id)` is one caller's view
of it with a crude imitation of row-level security (own rows only, unless `admin=True`). The preference and
order fakes mirror the RPC rules in foodies-db (supabase/schemas/70_rpcs.sql), and `affinities` mirrors the
taste_affinity view.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from foodies_core.errors import InvalidInput, NotAllowed, NotFound
from foodies_core.models import (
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
    ProviderKeyStatus,
    RatedItem,
    Rating,
    Restaurant,
    ToolCallLog,
    UserOverview,
    UserSummary,
)
from foodies_core.status import SERVED_SECONDS

from . import catalog


def now() -> datetime:
    return datetime.now(UTC)


class World:
    def __init__(self) -> None:
        self.restaurants: dict[UUID, Restaurant] = {r.id: r for r in catalog.restaurants().values()}
        self.items_by_slug = catalog.menu_items()
        self.menu: dict[UUID, MenuItem] = {i.id: i for i in self.items_by_slug.values()}
        self.preferences: list[Preference] = []
        self.orders: dict[UUID, OrderRow] = {}
        self.ratings: dict[UUID, tuple[UUID, Rating]] = {}  # order_item_id -> (user_id, rating)
        self.conversations: dict[UUID, Conversation] = {}
        self.messages: list[Message] = []
        self.feedback: dict[UUID, tuple[UUID, Feedback]] = {}  # message_id -> (user_id, feedback)
        self.profiles: dict[UUID, Profile] = {}
        self.summaries: dict[UUID, UserSummary] = {}
        self.settings = AgentSettings(provider="openrouter", model="google/gemini-3.8-flash", reasoning_effort="low",
                                      thinking_enabled=False, thinking_budget=None, genui_enabled=True,
                                      persona_prompt="You are Foodies.", updated_at=now())
        self.keys: dict[str, tuple[str, datetime]] = {}

    # --- fixture helpers ---

    def item(self, restaurant_slug: str, item_slug: str) -> MenuItem:
        return self.items_by_slug[(restaurant_slug, item_slug)]

    def restaurant(self, slug: str) -> Restaurant:
        return next(r for r in self.restaurants.values() if r.slug == slug)

    def add_user(self, user_id: UUID, email: str, name: str) -> None:
        self.profiles[user_id] = Profile(id=user_id, email=email, display_name=name, locale="en",
                                         created_at=now() - timedelta(days=60))

    def add_pref(self, user_id: UUID, kind: str, subject: str, strength: int = 1, value: str | None = None,
                 days_ago: int = 30, source: str = "stated") -> Preference:
        """Insert as the seed does (bypassing the RPC), but still supersede an active row with the same key."""
        ts = now() - timedelta(days=days_ago)
        p = Preference(id=uuid4(), user_id=user_id, kind=kind, subject=subject, value=value, strength=strength,
                       status="active", superseded_by=None, source=source, evidence=None, conversation_id=None,
                       created_at=ts, updated_at=ts)
        self._supersede(user_id, kind, subject, p.id)
        self.preferences.append(p)
        return p

    def add_history(self, user_id: UUID, restaurant_slug: str, rated: list[tuple[str, int | None]],
                    days_ago: int, comment: str | None = None) -> OrderRow:
        """A confirmed, long-served order; each (item_slug, stars) line is rated unless stars is None."""
        ts = now() - timedelta(days=days_ago)
        r = self.restaurant(restaurant_slug)
        lines = []
        for slug, stars in rated:
            mi = self.item(restaurant_slug, slug)
            line = OrderLine(id=uuid4(), menu_item_id=mi.id, name=mi.name, unit_price=mi.price, quantity=1,
                             note=None, line_total=mi.price)
            lines.append(line)
            if stars is not None:
                self.ratings[line.id] = (user_id, Rating(id=uuid4(), order_item_id=line.id, menu_item_id=mi.id,
                                                         stars=stars, comment=comment, created_at=ts))
        order = OrderRow(id=uuid4(), user_id=user_id, restaurant_id=r.id, restaurant_name=r.name,
                         conversation_id=None, lifecycle="confirmed", total=sum(li.line_total for li in lines),
                         created_at=ts, confirmed_at=ts, items=lines)
        self.orders[order.id] = order
        return order

    def _supersede(self, user_id: UUID, kind: str, subject: str, new_id: UUID) -> None:
        for i, p in enumerate(self.preferences):
            if p.user_id == user_id and p.kind == kind and p.subject == subject and p.status == "active":
                self.preferences[i] = p.model_copy(update={"status": "superseded", "superseded_by": new_id,
                                                           "updated_at": now()})


class _Base:
    def __init__(self, world: World, user_id: UUID | None, admin: bool = False):
        self.w = world
        self.user_id = user_id
        self.admin = admin

    def _visible(self, owner: UUID) -> bool:
        return self.admin or owner == self.user_id

    def _require_user(self) -> UUID:
        if self.user_id is None:
            raise NotAllowed("No user")
        return self.user_id


class FakeRestaurantRepo(_Base):
    async def list_active(self) -> list[Restaurant]:
        return sorted((r for r in self.w.restaurants.values() if r.is_active), key=lambda r: r.name)

    async def get(self, restaurant_id: UUID) -> Restaurant:
        if restaurant_id not in self.w.restaurants:
            raise NotFound("Restaurant not found")
        return self.w.restaurants[restaurant_id]


class FakeMenuRepo(_Base):
    async def list_for_restaurant(self, restaurant_id: UUID) -> list[MenuItem]:
        return [i for i in self.w.menu.values() if i.restaurant_id == restaurant_id]

    async def get_many(self, ids: list[UUID]) -> list[MenuItem]:
        return [self.w.menu[i] for i in ids if i in self.w.menu]


class FakePreferenceRepo(_Base):
    async def list(self, user_id: UUID, include_history: bool = False) -> list[Preference]:
        rows = [p for p in self.w.preferences if p.user_id == user_id and self._visible(p.user_id)]
        return [p for p in rows if include_history or p.status == "active"]

    async def remember(self, kind, subject, strength, value, source, evidence, conversation_id) -> Preference:
        uid = self._require_user()
        current = next((p for p in self.w.preferences if p.user_id == uid and p.kind == kind
                        and p.subject == subject and p.status == "active"), None)
        if current and (current.value, current.strength) == (value, strength):
            return current  # identical → unchanged (RPC rule)
        ts = now()
        new = Preference(id=uuid4(), user_id=uid, kind=kind, subject=subject, value=value, strength=strength,
                         status="active", superseded_by=None, source=source, evidence=evidence,
                         conversation_id=conversation_id, created_at=ts, updated_at=ts)
        self.w._supersede(uid, kind, subject, new.id)
        self.w.preferences.append(new)
        return new

    async def retract(self, preference_id: UUID) -> Preference:
        for i, p in enumerate(self.w.preferences):
            if p.id == preference_id and p.user_id == self.user_id and p.status == "active":
                self.w.preferences[i] = p.model_copy(update={"status": "retracted", "updated_at": now()})
                return self.w.preferences[i]
        raise NotFound("Preference not found")


class FakeTasteRepo(_Base):
    async def rated_items(self, user_id: UUID, limit: int = 50) -> list[RatedItem]:
        out = []
        for order in self.w.orders.values():
            if order.user_id != user_id or not self._visible(order.user_id):
                continue
            for line in order.items:
                if line.id not in self.w.ratings:
                    continue
                _, rating = self.w.ratings[line.id]
                mi = self.w.menu[line.menu_item_id]
                r = self.w.restaurants[mi.restaurant_id]
                out.append(RatedItem(
                    rating_id=rating.id, stars=rating.stars, comment=rating.comment, rated_at=rating.created_at,
                    order_item_id=line.id, menu_item_id=mi.id, item_name=mi.name, restaurant_id=r.id,
                    restaurant_name=r.name, cuisine=r.cuisine, dish_family=mi.dish_family, tags=mi.tags,
                    spice_level=mi.spice_level, category=mi.category))
        return sorted(out, key=lambda x: x.rated_at, reverse=True)[:limit]

    async def affinities(self, user_id: UUID) -> list[Affinity]:
        """Same signals and weights as the taste_affinity view."""
        signals: list[tuple[str, str, float, datetime]] = []

        def emit(mi: MenuItem, signal: float, ts: datetime) -> None:
            w = signal * math.exp(-((now() - ts).total_seconds() / 86400) / 45)
            cuisine = self.w.restaurants[mi.restaurant_id].cuisine
            attrs = [("dish_family", mi.dish_family), ("cuisine", cuisine), ("spice", str(mi.spice_level))]
            attrs += [("tag", t) for t in mi.tags]
            signals.extend((t, v, w, ts) for t, v in attrs)

        for r in await self.rated_items(user_id, limit=1000):
            emit(self.w.menu[r.menu_item_id], (r.stars - 3) / 2, r.rated_at)
        for order in self.w.orders.values():
            if order.user_id == user_id and order.lifecycle == "confirmed":
                for line in order.items:
                    if line.id not in self.w.ratings:
                        emit(self.w.menu[line.menu_item_id], 0.25, order.created_at)
        for p in self.w.preferences:
            if p.user_id == user_id and p.status == "active":
                if p.kind in ("like", "dislike"):
                    signals.append(("term", p.subject, p.strength / 2, p.created_at))
                elif p.kind == "cuisine":
                    signals.append(("cuisine", p.subject, p.strength / 2, p.created_at))

        grouped: dict[tuple[str, str], list[tuple[float, datetime]]] = defaultdict(list)
        for t, v, w, ts in signals:
            grouped[(t, v)].append((w, ts))
        return [
            Affinity(attribute_type=t, attribute_value=v, score=round(sum(w for w, _ in rows), 3), signals=len(rows),
                     last_signal_at=max(ts for _, ts in rows))
            for (t, v), rows in grouped.items()
        ]


class FakeOrderRepo(_Base):
    async def create_draft(self, restaurant_id: UUID, lines: list[OrderLineIn], conversation_id: UUID | None) -> UUID:
        uid = self._require_user()
        out = []
        for li in lines:
            mi = self.w.menu.get(li.menu_item_id)
            if mi is None or mi.restaurant_id != restaurant_id or not mi.is_available:
                raise InvalidInput("Item is not available at this restaurant")
            out.append(OrderLine(id=uuid4(), menu_item_id=mi.id, name=mi.name, unit_price=mi.price,
                                 quantity=li.quantity, note=li.note, line_total=mi.price * li.quantity))
        r = self.w.restaurants[restaurant_id]
        order = OrderRow(id=uuid4(), user_id=uid, restaurant_id=r.id, restaurant_name=r.name,
                         conversation_id=conversation_id, lifecycle="draft",
                         total=sum((li.line_total for li in out), Decimal(0)), created_at=now(), confirmed_at=None,
                         items=out)
        self.w.orders[order.id] = order
        return order.id

    def _own(self, order_id: UUID) -> OrderRow:
        order = self.w.orders.get(order_id)
        if order is None or order.user_id != self.user_id:
            raise NotFound("Order not found")
        return order

    async def confirm(self, order_id: UUID) -> None:
        order = self._own(order_id)
        if order.lifecycle == "cancelled":
            raise InvalidInput("Order is cancelled")
        if order.lifecycle == "draft":
            self.w.orders[order_id] = order.model_copy(update={"lifecycle": "confirmed", "confirmed_at": now()})

    async def cancel(self, order_id: UUID) -> None:
        order = self._own(order_id)
        if order.lifecycle != "draft":
            raise InvalidInput("Only draft orders can be cancelled")
        self.w.orders[order_id] = order.model_copy(update={"lifecycle": "cancelled"})

    def _with_ratings(self, order: OrderRow) -> OrderRow:
        items = [li.model_copy(update={"rating": self.w.ratings[li.id][1] if li.id in self.w.ratings else None})
                 for li in order.items]
        return order.model_copy(update={"items": items})

    async def get(self, order_id: UUID) -> OrderRow:
        order = self.w.orders.get(order_id)
        if order is None or not self._visible(order.user_id):
            raise NotFound("Order not found")
        return self._with_ratings(order)

    async def list_for_user(self, user_id: UUID, limit: int = 20) -> list[OrderRow]:
        rows = [o for o in self.w.orders.values() if o.user_id == user_id and self._visible(o.user_id)]
        return [self._with_ratings(o) for o in sorted(rows, key=lambda o: o.created_at, reverse=True)[:limit]]


class FakeRatingRepo(_Base):
    async def rate(self, order_item_id: UUID, stars: int, comment: str | None) -> Rating:
        order = next((o for o in self.w.orders.values() if any(li.id == order_item_id for li in o.items)), None)
        if order is None or order.user_id != self.user_id:
            raise NotAllowed("Not your order")
        if order.confirmed_at is None or (now() - order.confirmed_at).total_seconds() < SERVED_SECONDS:
            raise InvalidInput("Order not served yet")
        line = next(li for li in order.items if li.id == order_item_id)
        rating = Rating(id=uuid4(), order_item_id=order_item_id, menu_item_id=line.menu_item_id, stars=stars,
                        comment=comment, created_at=now())
        self.w.ratings[order_item_id] = (order.user_id, rating)
        return rating


class FakeConversationRepo(_Base):
    def _conv(self, conversation_id: UUID) -> Conversation:
        c = self.w.conversations.get(conversation_id)
        if c is None or not self._visible(c.user_id):
            raise NotFound("Conversation not found")
        return c

    def _overview(self, c: Conversation) -> ConversationOverview:
        msgs = [m for m in self.w.messages if m.conversation_id == c.id]
        fbs = [self.w.feedback[m.id][1] for m in msgs if m.id in self.w.feedback]
        p = self.w.profiles.get(c.user_id)
        return ConversationOverview(**c.model_dump(), email=p.email if p else "",
                                    display_name=p.display_name if p else "", message_count=len(msgs),
                                    helpful_count=sum(f.helpful for f in fbs),
                                    unhelpful_count=sum(not f.helpful for f in fbs))

    async def create(self, title: str) -> Conversation:
        c = Conversation(id=uuid4(), user_id=self._require_user(), title=title, current_restaurant_id=None,
                         created_at=now(), updated_at=now())
        self.w.conversations[c.id] = c
        return c

    async def get(self, conversation_id: UUID) -> Conversation:
        return self._conv(conversation_id)

    async def overview(self, conversation_id: UUID) -> ConversationOverview:
        return self._overview(self._conv(conversation_id))

    async def list_overview(self, user_id: UUID | None, limit: int, offset: int) -> list[ConversationOverview]:
        rows = [c for c in self.w.conversations.values()
                if self._visible(c.user_id) and (user_id is None or c.user_id == user_id)]
        rows.sort(key=lambda c: c.updated_at, reverse=True)
        return [self._overview(c) for c in rows[offset: offset + limit]]

    async def update(self, conversation_id: UUID, *, title: str | None = None,
                     current_restaurant_id: UUID | None = None, clear_restaurant: bool = False) -> Conversation:
        c = self._conv(conversation_id)
        if c.user_id != self.user_id:
            raise NotFound("Conversation not found")
        patch: dict[str, Any] = {"updated_at": now()}
        if title is not None:
            patch["title"] = title
        if current_restaurant_id is not None or clear_restaurant:
            patch["current_restaurant_id"] = current_restaurant_id
        self.w.conversations[c.id] = c.model_copy(update=patch)
        return self.w.conversations[c.id]

    async def delete(self, conversation_id: UUID) -> None:
        c = self._conv(conversation_id)
        if c.user_id != self.user_id:
            raise NotFound("Conversation not found")
        del self.w.conversations[c.id]
        self.w.messages = [m for m in self.w.messages if m.conversation_id != c.id]

    async def add_message(self, conversation_id: UUID, role: str, content: str,
                          tool_calls: list[ToolCallLog] | None) -> Message:
        c = self._conv(conversation_id)
        if c.user_id != self.user_id:
            raise NotAllowed("Not your conversation")
        m = Message(id=uuid4(), conversation_id=c.id, role=role, content=content, tool_calls=tool_calls,
                    created_at=now())
        self.w.messages.append(m)
        self.w.conversations[c.id] = c.model_copy(update={"updated_at": now()})
        return m

    async def messages(self, conversation_id: UUID) -> list[Message]:
        self._conv(conversation_id)
        return [m.model_copy(update={"feedback": self.w.feedback[m.id][1] if m.id in self.w.feedback else None})
                for m in self.w.messages if m.conversation_id == conversation_id]

    async def set_feedback(self, message_id: UUID, helpful: bool, comment: str | None) -> Feedback:
        m = next((m for m in self.w.messages if m.id == message_id), None)
        if m is None or m.role != "assistant" or self.w.conversations[m.conversation_id].user_id != self.user_id:
            raise NotAllowed("Feedback only on assistant messages of your own conversations")
        fb = Feedback(message_id=message_id, helpful=helpful, comment=comment, created_at=now())
        self.w.feedback[message_id] = (self.user_id, fb)
        return fb

    async def all_feedback(self) -> list[FeedbackWithContext]:
        out = []
        for mid, (uid, fb) in self.w.feedback.items():
            if not self._visible(uid):
                continue
            m = next(m for m in self.w.messages if m.id == mid)
            out.append(FeedbackWithContext(**fb.model_dump(), conversation_id=m.conversation_id,
                                           message_excerpt=m.content[:200], user_email=self.w.profiles[uid].email))
        return sorted(out, key=lambda f: f.created_at, reverse=True)

    async def count_messages(self, role: str) -> int:
        return sum(1 for m in self.w.messages
                   if m.role == role and self._visible(self.w.conversations[m.conversation_id].user_id))


class FakeProfileRepo(_Base):
    async def get(self, user_id: UUID) -> Profile:
        if user_id not in self.w.profiles or not self._visible(user_id):
            raise NotFound("Profile not found")
        return self.w.profiles[user_id]

    async def update(self, user_id: UUID, *, display_name: str | None, locale: str | None) -> Profile:
        if user_id != self.user_id:
            raise NotFound("Profile not found")
        patch = {k: v for k, v in {"display_name": display_name, "locale": locale}.items() if v is not None}
        self.w.profiles[user_id] = self.w.profiles[user_id].model_copy(update=patch)
        return self.w.profiles[user_id]

    async def list_overview(self) -> list[UserOverview]:
        out = []
        for p in self.w.profiles.values():
            if not self._visible(p.id):
                continue
            out.append(UserOverview(
                id=p.id, email=p.email, display_name=p.display_name, created_at=p.created_at,
                active_preferences=sum(1 for x in self.w.preferences if x.user_id == p.id and x.status == "active"),
                orders_count=sum(1 for o in self.w.orders.values() if o.user_id == p.id),
                ratings_count=sum(1 for uid, _ in self.w.ratings.values() if uid == p.id),
                conversations_count=sum(1 for c in self.w.conversations.values() if c.user_id == p.id),
                last_active_at=max(
                    [c.updated_at for c in self.w.conversations.values() if c.user_id == p.id]
                    + [o.created_at for o in self.w.orders.values() if o.user_id == p.id]
                    + [x.updated_at for x in self.w.preferences if x.user_id == p.id], default=None)))
        return out


class FakeSummaryRepo(_Base):
    async def get(self, user_id: UUID) -> UserSummary | None:
        if not self.admin:
            return None
        return self.w.summaries.get(user_id)

    async def save(self, user_id: UUID, summary: str, model: str) -> UserSummary:
        if not self.admin:
            raise NotAllowed("Admins only")
        self.w.summaries[user_id] = UserSummary(user_id=user_id, summary=summary, model=model, generated_at=now())
        return self.w.summaries[user_id]


class FakeSettingsRepo(_Base):
    def _admin(self) -> None:
        if not self.admin:
            raise NotAllowed("Admins only")

    async def get(self) -> AgentSettings:
        self._admin()
        return self.w.settings

    async def update(self, patch: dict[str, Any], updated_by: UUID | None) -> AgentSettings:
        self._admin()
        self.w.settings = self.w.settings.model_copy(update={**patch, "updated_at": now()})
        return self.w.settings

    async def key_status(self) -> list[ProviderKeyStatus]:
        self._admin()
        return [ProviderKeyStatus(provider=p, has_key=p in self.w.keys,
                                  updated_at=self.w.keys[p][1] if p in self.w.keys else None)
                for p in ("gemini", "openai", "anthropic")]

    async def set_key(self, provider: str, api_key: str) -> None:
        self._admin()
        self.w.keys[provider] = (api_key, now())

    async def delete_key(self, provider: str) -> None:
        self._admin()
        self.w.keys.pop(provider, None)

    async def get_key(self, provider: str) -> str | None:
        self._admin()
        return self.w.keys[provider][0] if provider in self.w.keys else None


class FakeRepositories:
    def __init__(self, world: World, user_id: UUID | None, admin: bool = False):
        args = (world, user_id, admin)
        self.restaurants = FakeRestaurantRepo(*args)
        self.menu = FakeMenuRepo(*args)
        self.preferences = FakePreferenceRepo(*args)
        self.taste = FakeTasteRepo(*args)
        self.orders = FakeOrderRepo(*args)
        self.ratings = FakeRatingRepo(*args)
        self.conversations = FakeConversationRepo(*args)
        self.profiles = FakeProfileRepo(*args)
        self.summaries = FakeSummaryRepo(*args)
        self.settings = FakeSettingsRepo(*args)
