from uuid import UUID

from ..errors import InvalidInput
from ..models import (
    AdminUserDetail,
    ConversationOverview,
    FeedbackStats,
    FeedbackWithContext,
    Message,
    UserOverview,
    UserSummary,
)
from ..repositories import ConversationRepo, OrderRepo, PreferenceRepo, ProfileRepo, SummaryRepo, TasteRepo
from .orders import to_order


def feedback_stats(rows: list[FeedbackWithContext], recent: int = 20) -> FeedbackStats:
    """Pure: totals and the newest `recent` rows."""
    helpful = sum(1 for r in rows if r.helpful)
    total = len(rows)
    newest = sorted(rows, key=lambda r: r.created_at, reverse=True)[:recent]
    return FeedbackStats(total=total, helpful=helpful, not_helpful=total - helpful,
                         helpful_pct=round(100 * helpful / total, 1) if total else None, recent=newest)


class AdminService:
    """Needs an admin JWT. RLS in the database is the real enforcement; this is just the read model."""

    def __init__(self, profiles: ProfileRepo, prefs: PreferenceRepo, taste: TasteRepo, orders: OrderRepo,
                 conversations: ConversationRepo, summaries: SummaryRepo):
        self.profiles = profiles
        self.prefs = prefs
        self.taste = taste
        self.orders = orders
        self.convs = conversations
        self.summaries = summaries

    async def users(self) -> list[UserOverview]:
        return await self.profiles.list_overview()

    async def user_detail(self, user_id: UUID) -> AdminUserDetail:
        prefs = await self.prefs.list(user_id, include_history=True)
        affinities = await self.taste.affinities(user_id)
        return AdminUserDetail(
            profile=await self.profiles.get(user_id),
            preferences=sorted(prefs, key=lambda p: p.created_at, reverse=True),
            affinities=sorted(affinities, key=lambda a: -abs(a.score)),
            orders=[to_order(o) for o in await self.orders.list_for_user(user_id, limit=50)],
            summary=await self.summaries.get(user_id),
        )

    async def conversations(self, user_id: UUID | None = None, limit: int = 50,
                            offset: int = 0) -> list[ConversationOverview]:
        return await self.convs.list_overview(user_id, limit, offset)

    async def transcript(self, conversation_id: UUID) -> tuple[ConversationOverview, list[Message]]:
        return await self.convs.overview(conversation_id), await self.convs.messages(conversation_id)

    async def feedback_stats(self) -> FeedbackStats:
        return feedback_stats(await self.convs.all_feedback())

    async def save_summary(self, user_id: UUID, summary: str, model: str) -> UserSummary:
        if not summary.strip():
            raise InvalidInput("Summary is empty")
        return await self.summaries.save(user_id, summary.strip(), model)
