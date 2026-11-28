import asyncio
import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from ..errors import InvalidInput
from ..models import (
    AdminOverview,
    AdminUserDetail,
    Affinity,
    ConversationOverview,
    CountItem,
    CuisineAffinity,
    FeedbackStats,
    FeedbackWithContext,
    Message,
    Order,
    Preference,
    RankedItem,
    RecentConversation,
    UserOverview,
    UserRef,
    UserSummary,
)
from ..repositories import ConversationRepo, OrderRepo, PreferenceRepo, ProfileRepo, SummaryRepo, TasteRepo
from .orders import to_order


def feedback_stats(rows: list[FeedbackWithContext], recent: int | None = None) -> FeedbackStats:
    """Pure: totals and the rows newest first (all of them, or the newest `recent`)."""
    helpful = sum(1 for r in rows if r.helpful)
    total = len(rows)
    newest = sorted(rows, key=lambda r: r.created_at, reverse=True)[:recent]
    return FeedbackStats(total=total, helpful=helpful, not_helpful=total - helpful,
                         helpful_pct=round(100 * helpful / total, 1) if total else None, recent=newest)


_ARABIC = re.compile(r"[\u0600-\u06FF]")
SPICE_LABELS = {0: "No heat", 1: "Mild", 2: "Medium", 3: "Hot"}
BUDGET_BUCKETS = [(Decimal(35), "Up to 35 SAR"), (Decimal(60), "36–60 SAR"), (None, "Over 60 SAR")]


def language_of(text: str) -> str:
    """'ar' if the text has any Arabic letter (mixed EN/AR counts as Arabic), else 'en'."""
    return "ar" if _ARABIC.search(text or "") else "en"


def _counts(pairs: list[tuple[str, UserRef]], order: list[str] | None = None, top: int = 8) -> list[CountItem]:
    """(label, user) pairs → one CountItem per label (distinct users), most common first or in `order`."""
    by: dict[str, dict[UUID, UserRef]] = defaultdict(dict)
    for label, ref in pairs:
        by[label][ref.id] = ref
    items = [CountItem(label=k, count=len(v), users=sorted(v.values(), key=lambda u: u.display_name))
             for k, v in by.items()]
    if order is not None:
        return sorted(items, key=lambda i: order.index(i.label) if i.label in order else len(order))
    return sorted(items, key=lambda i: (-i.count, i.label))[:top]


def _ranked(rows: dict[UUID, dict], top: int) -> list[RankedItem]:
    out = [RankedItem(id=k, name=v["name"], subtitle=v.get("subtitle"), orders=v["orders"],
                      ratings=len(v["stars"]),
                      avg_rating=round(sum(v["stars"]) / len(v["stars"]), 2) if v["stars"] else None)
           for k, v in rows.items()]
    return sorted(out, key=lambda r: (-r.orders, -(r.avg_rating or 0), r.name))[:top]


def build_overview(
    users: list[UserRef],
    last_active: dict[UUID, datetime | None],
    conversations: list[ConversationOverview],
    user_messages: int,
    feedback_total: int,
    feedback_helpful: int,
    orders: list[Order],
    preferences: list[Preference],
    affinities: dict[UUID, list[Affinity]],
    now: datetime,
    recent: int = 10,
) -> AdminOverview:
    """Pure: aggregate already-loaded rows (for `users` only) into the admin overview."""
    ids = {u.id for u in users}
    ref = {u.id: u for u in users}
    convs = [c for c in conversations if c.user_id in ids]

    def active_within(days: int) -> int:
        cutoff = now - timedelta(days=days)
        return sum(1 for u in users if (t := last_active.get(u.id)) is not None and t >= cutoff)

    served = [o for o in orders if o.user_id in ids and o.status == "served"]
    revenue = sum((o.total for o in served), Decimal(0))
    restaurants: dict[UUID, dict] = {}
    dishes: dict[UUID, dict] = {}
    all_stars: list[int] = []
    for o in served:
        r = restaurants.setdefault(o.restaurant_id, {"name": o.restaurant_name, "orders": 0, "stars": []})
        r["orders"] += 1
        for li in o.items:
            d = dishes.setdefault(li.menu_item_id, {"name": li.name, "subtitle": o.restaurant_name,
                                                    "orders": 0, "stars": []})
            d["orders"] += li.quantity
            if li.rating is not None:
                d["stars"].append(li.rating.stars)
                r["stars"].append(li.rating.stars)
                all_stars.append(li.rating.stars)

    cuisines: dict[str, dict] = {}
    for uid, rows in affinities.items():
        if uid not in ids:
            continue
        for a in rows:
            if a.attribute_type == "cuisine" and a.score > 0:
                c = cuisines.setdefault(a.attribute_value, {"score": 0.0, "users": {}})
                c["score"] += a.score
                c["users"][uid] = ref[uid]
    top_cuisines = sorted(
        (CuisineAffinity(cuisine=k, users=len(v["users"]), score=round(v["score"], 2),
                         user_refs=sorted(v["users"].values(), key=lambda u: u.display_name))
         for k, v in cuisines.items()),
        key=lambda c: (-c.users, -c.score, c.cuisine))[:8]

    prefs = [p for p in preferences if p.user_id in ids]
    active = [p for p in prefs if p.status == "active"]

    def subjects(kind: str) -> list[CountItem]:
        return _counts([(p.subject, ref[p.user_id]) for p in active if p.kind == kind])

    spice = []
    budget = []
    for p in active:
        if p.kind == "spice" and p.value is not None and p.value.strip().isdigit():
            spice.append((SPICE_LABELS.get(int(p.value), p.value), ref[p.user_id]))
        if p.kind == "budget" and p.value is not None:
            try:
                amount = Decimal(p.value)
            except ArithmeticError:
                continue
            label = next(lbl for limit, lbl in BUDGET_BUCKETS if limit is None or amount <= limit)
            budget.append((label, ref[p.user_id]))
    users_with_prefs = len({p.user_id for p in prefs})

    langs = [(language_of(c.title), ref[c.user_id]) for c in convs]
    lang_items = []
    for code in ("en", "ar"):
        n = sum(1 for lbl, _ in langs if lbl == code)
        who = {u.id: u for lbl, u in langs if lbl == code}
        lang_items.append(CountItem(label=code, count=n, users=sorted(who.values(), key=lambda u: u.display_name)))

    newest = sorted(convs, key=lambda c: c.updated_at, reverse=True)[:recent]
    return AdminOverview(
        generated_at=now,
        users_total=len(users),
        users_active_7d=active_within(7),
        users_active_30d=active_within(30),
        conversations=len(convs),
        user_messages=user_messages,
        orders_served=len(served),
        revenue=revenue,
        avg_order_value=(revenue / len(served)).quantize(Decimal("0.01")) if served else None,
        ratings=len(all_stars),
        avg_rating=round(sum(all_stars) / len(all_stars), 2) if all_stars else None,
        feedback_total=feedback_total,
        feedback_helpful_pct=round(100 * feedback_helpful / feedback_total, 1) if feedback_total else None,
        top_restaurants=_ranked(restaurants, 5),
        top_dishes=_ranked(dishes, 8),
        top_cuisines=top_cuisines,
        allergies=subjects("allergy"),
        diets=subjects("diet"),
        likes=subjects("like"),
        dislikes=subjects("dislike"),
        spice=_counts(spice, order=list(SPICE_LABELS.values())),
        budget=_counts(budget, order=[lbl for _, lbl in BUDGET_BUCKETS]),
        preferences_total=len(prefs),
        preferences_active=len(active),
        preferences_superseded=sum(1 for p in prefs if p.status == "superseded"),
        preferences_retracted=sum(1 for p in prefs if p.status == "retracted"),
        preferences_per_user=round(len(prefs) / users_with_prefs, 1) if users_with_prefs else None,
        languages=lang_items,
        recent=[RecentConversation(id=c.id, user_id=c.user_id, display_name=c.display_name, email=c.email,
                                   title=c.title, language=language_of(c.title), message_count=c.message_count,
                                   updated_at=c.updated_at) for c in newest],
    )


class AdminService:
    """Needs an admin JWT. RLS in the database is the real enforcement; this is just the read model."""

    def __init__(self, profiles: ProfileRepo, prefs: PreferenceRepo, taste: TasteRepo, orders: OrderRepo,
                 conversations: ConversationRepo, summaries: SummaryRepo, user_id: UUID | None = None):
        self.user_id = user_id  # the viewing admin, left out of the overview's user numbers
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

    async def overview(self, now: datetime | None = None) -> AdminOverview:
        """Platform-wide numbers for the admin landing page. Reuses the per-user admin reads (fine for a
        demo-sized platform; a SQL aggregate would replace the per-user loop at scale)."""
        now = now or datetime.now(UTC)
        overviews, convs, feedback, user_messages = await asyncio.gather(
            self.profiles.list_overview(), self.convs.list_overview(None, 1000, 0), self.convs.all_feedback(),
            self.convs.count_messages("user"))
        users = [u for u in overviews if u.id != self.user_id]

        async def per_user(uid: UUID):
            return await asyncio.gather(self.prefs.list(uid, include_history=True), self.taste.affinities(uid),
                                        self.orders.list_for_user(uid, limit=500))

        loaded = await asyncio.gather(*(per_user(u.id) for u in users))
        return build_overview(
            users=[UserRef(id=u.id, display_name=u.display_name or u.email) for u in users],
            last_active={u.id: u.last_active_at for u in users},
            conversations=convs,
            user_messages=user_messages,
            feedback_total=len(feedback),
            feedback_helpful=sum(1 for r in feedback if r.helpful),
            orders=[to_order(o, now) for _, _, rows in loaded for o in rows],
            preferences=[p for prefs, _, _ in loaded for p in prefs],
            affinities={u.id: aff for u, (_, aff, _) in zip(users, loaded, strict=True)},
            now=now,
        )

    async def save_summary(self, user_id: UUID, summary: str, model: str) -> UserSummary:
        if not summary.strip():
            raise InvalidInput("Summary is empty")
        return await self.summaries.save(user_id, summary.strip(), model)
