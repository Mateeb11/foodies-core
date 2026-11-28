"""Repository interfaces (typing.Protocol). Services depend only on these.

`supabase_repo.py` implements them for Supabase; `tests/fakes.py` implements them in memory.
Any other backend (plain Postgres, SQLite, an HTTP API) only has to implement these methods.
All methods return models and raise `foodies_core.errors.*`.
"""

from __future__ import annotations

from typing import Any, Protocol
from uuid import UUID

from .models import (
    Affinity,
    AgentSettings,
    Conversation,
    ConversationOverview,
    Feedback,
    FeedbackWithContext,
    MenuItem,
    Message,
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


class RestaurantRepo(Protocol):
    async def list_active(self) -> list[Restaurant]: ...
    async def get(self, restaurant_id: UUID) -> Restaurant: ...


class MenuRepo(Protocol):
    async def list_for_restaurant(self, restaurant_id: UUID) -> list[MenuItem]: ...
    async def get_many(self, ids: list[UUID]) -> list[MenuItem]: ...


class PreferenceRepo(Protocol):
    async def list(self, user_id: UUID, include_history: bool = False) -> list[Preference]: ...

    async def remember(
        self,
        kind: str,
        subject: str,
        strength: int,
        value: str | None,
        source: str,
        evidence: str | None,
        conversation_id: UUID | None,
    ) -> Preference:
        """Insert for the calling user; supersedes an active (kind, subject) row unless identical."""
        ...

    async def retract(self, preference_id: UUID) -> Preference: ...


class TasteRepo(Protocol):
    async def affinities(self, user_id: UUID) -> list[Affinity]: ...
    async def rated_items(self, user_id: UUID, limit: int = 50) -> list[RatedItem]: ...  # newest first


class OrderRepo(Protocol):
    async def create_draft(
        self, restaurant_id: UUID, lines: list[OrderLineIn], conversation_id: UUID | None
    ) -> UUID: ...
    async def confirm(self, order_id: UUID) -> None: ...
    async def cancel(self, order_id: UUID) -> None: ...
    async def get(self, order_id: UUID) -> OrderRow: ...
    async def list_for_user(self, user_id: UUID, limit: int = 20) -> list[OrderRow]: ...  # newest first


class RatingRepo(Protocol):
    async def rate(self, order_item_id: UUID, stars: int, comment: str | None) -> Rating: ...


class ConversationRepo(Protocol):
    async def create(self, title: str) -> Conversation: ...
    async def get(self, conversation_id: UUID) -> Conversation: ...
    async def overview(self, conversation_id: UUID) -> ConversationOverview: ...
    async def list_overview(
        self, user_id: UUID | None, limit: int, offset: int
    ) -> list[ConversationOverview]: ...  # user_id None = every visible conversation (admin); newest first
    async def update(
        self,
        conversation_id: UUID,
        *,
        title: str | None = None,
        current_restaurant_id: UUID | None = None,
        clear_restaurant: bool = False,
    ) -> Conversation: ...
    async def delete(self, conversation_id: UUID) -> None: ...
    async def add_message(
        self, conversation_id: UUID, role: str, content: str, tool_calls: list[ToolCallLog] | None
    ) -> Message: ...
    async def messages(self, conversation_id: UUID) -> list[Message]: ...  # oldest first, with feedback
    async def set_feedback(self, message_id: UUID, helpful: bool, comment: str | None) -> Feedback: ...
    async def all_feedback(self) -> list[FeedbackWithContext]: ...  # newest first
    async def count_messages(self, role: str) -> int: ...  # every visible message with this role


class ProfileRepo(Protocol):
    async def get(self, user_id: UUID) -> Profile: ...
    async def update(self, user_id: UUID, *, display_name: str | None, locale: str | None) -> Profile: ...
    async def list_overview(self) -> list[UserOverview]: ...


class SummaryRepo(Protocol):
    async def get(self, user_id: UUID) -> UserSummary | None: ...
    async def save(self, user_id: UUID, summary: str, model: str) -> UserSummary: ...


class SettingsRepo(Protocol):
    async def get(self) -> AgentSettings: ...
    async def update(self, patch: dict[str, Any], updated_by: UUID | None) -> AgentSettings: ...
    async def key_status(self) -> list[ProviderKeyStatus]: ...
    async def set_key(self, provider: Provider, api_key: str) -> None: ...
    async def delete_key(self, provider: Provider) -> None: ...
    async def get_key(self, provider: Provider) -> str | None: ...  # service role only


class Repositories(Protocol):
    """The bundle a `Foodies` facade is built from."""

    restaurants: RestaurantRepo
    menu: MenuRepo
    preferences: PreferenceRepo
    taste: TasteRepo
    orders: OrderRepo
    ratings: RatingRepo
    conversations: ConversationRepo
    profiles: ProfileRepo
    summaries: SummaryRepo
    settings: SettingsRepo
