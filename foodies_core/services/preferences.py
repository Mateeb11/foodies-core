from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from uuid import UUID

from ..errors import InvalidInput, NotFound
from ..models import (
    ALLERGENS,
    DIETS,
    PREFERENCE_KINDS,
    Constraints,
    Preference,
    PreferenceChange,
    PreferenceKind,
    PreferenceSource,
    Restaurant,
    TasteProfile,
)
from ..repositories import OrderRepo, PreferenceRepo, TasteRepo
from ..scoring import constraints_from
from ..status import kitchen_status
from ..text import normalize_subject

SPICE_WORDS = {"none": "0", "no": "0", "mild": "1", "medium": "2", "hot": "3", "very_hot": "3"}


def _validated(kind: str, subject: str, strength: int, value: str | None) -> tuple[str, int, str | None]:
    """Apply the preference conventions. Returns (subject, strength, value) or raises InvalidInput."""
    if kind not in PREFERENCE_KINDS:
        raise InvalidInput(f"Unknown preference kind '{kind}'. Use one of: {', '.join(PREFERENCE_KINDS)}")
    subject = normalize_subject(subject)
    if kind == "allergy":
        if subject not in ALLERGENS:
            raise InvalidInput(f"Unknown allergen '{subject}'. Use one of: {', '.join(ALLERGENS)}")
        return subject, -2, None
    if kind == "diet":
        if subject not in DIETS:
            raise InvalidInput(f"Unknown diet '{subject}'. Use one of: {', '.join(DIETS)}")
        return subject, 2, None
    if kind == "spice":
        raw = normalize_subject(value if value is not None else subject)
        raw = SPICE_WORDS.get(raw, raw)
        if raw not in ("0", "1", "2", "3"):
            raise InvalidInput("Spice preference needs a value from 0 (none) to 3 (very hot)")
        return "spice", 1, raw
    if kind == "budget":
        raw = (value if value is not None else subject).lower().replace("sar", "").strip()
        try:
            amount = Decimal(raw)
        except InvalidOperation:
            raise InvalidInput("Budget preference needs a positive amount in SAR") from None
        if amount <= 0:
            raise InvalidInput("Budget preference needs a positive amount in SAR")
        return "budget", 1, str(int(amount)) if amount == amount.to_integral_value() else f"{amount:.2f}"
    if not subject:
        raise InvalidInput("Preference subject is empty")
    strength = max(-2, min(2, int(strength)))
    if kind == "like":
        strength = abs(strength) or 1
    elif kind == "dislike":
        strength = -(abs(strength) or 1)
    return subject, strength, value



OPPOSITE_KIND: dict[str, str] = {"like": "dislike", "dislike": "like"}

class PreferenceService:
    def __init__(self, repo: PreferenceRepo, user_id: UUID | None, taste: "TasteService | None" = None):
        self.repo = repo
        self.user_id = user_id
        self.taste = taste

    async def active(self) -> list[Preference]:
        return await self.repo.list(self.user_id)

    async def history(self, user_id: UUID | None = None) -> list[Preference]:
        """Every row (active, superseded, retracted), newest first."""
        rows = await self.repo.list(user_id or self.user_id, include_history=True)
        return sorted(rows, key=lambda p: p.created_at, reverse=True)

    async def remember_change(
        self,
        kind: PreferenceKind,
        subject: str,
        strength: int = 1,
        value: str | None = None,
        source: PreferenceSource = "stated",
        evidence: str | None = None,
        conversation_id: UUID | None = None,
    ) -> PreferenceChange:
        """Like `remember`, but also returns the row that was replaced (if any).

        A like and a dislike of the same subject cannot both hold: saving one retracts the other
        ("I'm fine with mushrooms now" ends "never mushrooms").
        """
        subject, strength, value = _validated(kind, subject, strength, value)
        active = await self.active()
        before = next((p for p in active if p.kind == kind and p.subject == subject), None)
        opposite = OPPOSITE_KIND.get(kind)
        contrary = next((p for p in active if p.kind == opposite and p.subject == subject), None)
        saved = await self.repo.remember(kind, subject, strength, value, source, evidence or None, conversation_id)
        previous = before if before is not None and before.id != saved.id else None
        if previous is not None:
            previous = previous.model_copy(update={"status": "superseded", "superseded_by": saved.id})
        if contrary is not None:
            retracted = await self.repo.retract(contrary.id)
            previous = previous or retracted
        return PreferenceChange(preference=saved, previous=previous)

    async def remember(
        self,
        kind: PreferenceKind,
        subject: str,
        strength: int = 1,
        value: str | None = None,
        source: PreferenceSource = "stated",
        evidence: str | None = None,
        conversation_id: UUID | None = None,
    ) -> Preference:
        """Store a lasting preference. A different value for the same (kind, subject) supersedes the old one."""
        change = await self.remember_change(kind, subject, strength, value, source, evidence, conversation_id)
        return change.preference

    async def forget(self, preference_id: UUID) -> Preference:
        return await self.repo.retract(preference_id)

    async def forget_by_subject(self, kind: PreferenceKind, subject: str) -> Preference:
        subject = kind if kind in ("spice", "budget") else normalize_subject(subject)
        row = next((p for p in await self.active() if p.kind == kind and p.subject == subject), None)
        if row is None:
            raise NotFound(f"No active {kind} preference for '{subject}'")
        return await self.repo.retract(row.id)

    async def constraints(self) -> Constraints:
        return constraints_from(await self.active())


def _ago(ts: datetime, now: datetime) -> str:
    days = (now - ts).days
    if days <= 0:
        return "today"
    return "1 day ago" if days == 1 else f"{days} days ago"


class TasteService:
    """The portable taste profile: active preferences + affinities + ratings, across all restaurants."""

    def __init__(self, prefs: PreferenceRepo, taste: TasteRepo, orders: OrderRepo, user_id: UUID | None):
        self.prefs = prefs
        self.taste = taste
        self.orders = orders
        self.user_id = user_id

    async def profile(self, user_id: UUID | None = None, top: int = 10) -> TasteProfile:
        uid = user_id or self.user_id
        prefs = await self.prefs.list(uid)
        affinities = sorted(await self.taste.affinities(uid), key=lambda a: -abs(a.score))[:top]
        rated = await self.taste.rated_items(uid, limit=top)
        return TasteProfile(preferences=prefs, affinities=affinities, recent_ratings=rated,
                            constraints=constraints_from(prefs))

    async def prompt_context(self, current_restaurant: Restaurant | None, now: datetime | None = None) -> str:
        """Compact plain-text block for the system instruction (≤ ~40 lines)."""
        now = now or datetime.now(UTC)
        p = await self.profile(top=8)
        lines = ["Active preferences:"]
        for pref in p.preferences:
            what = f"{pref.subject}={pref.value}" if pref.value is not None else pref.subject
            strength = f" ({pref.strength:+d})" if pref.kind in ("like", "dislike", "cuisine", "other") else ""
            said = f' ({pref.source} "{pref.evidence}")' if pref.evidence else f" ({pref.source})"
            lines.append(f"- {pref.kind}: {what}{strength}{said}")
        if not p.preferences:
            lines.append("- none yet")
        c = p.constraints
        lines.append(
            "Constraints: allergens=" + (",".join(sorted(c.allergens)) or "none")
            + f"; diet={c.diet or 'none'}; max_spice={c.max_spice if c.max_spice is not None else 'none'}"
            + f"; budget_per_main={str(c.budget) + ' SAR' if c.budget is not None else 'none'}"
            + "; never=" + (",".join(sorted(c.hard_dislikes)) or "none")
        )
        lines.append("Top taste affinities (from ratings, orders and likes):")
        lines += [f"{a.score:+.2f} {a.attribute_type} {a.attribute_value}" for a in p.affinities] or ["none yet"]
        lines.append("Recently rated:")
        lines += [
            f"★{r.stars} {r.item_name} @ {r.restaurant_name}, {_ago(r.rated_at, now)}"
            + (f' — "{r.comment}"' if r.comment else "")
            for r in p.recent_ratings[:5]
        ] or ["none yet"]
        lines.append("Recent orders:")
        orders = await self.orders.list_for_user(self.user_id, limit=3)
        lines += [
            f"{o.restaurant_name}: " + ", ".join(f"{li.quantity}x {li.name}" for li in o.items)
            + f" ({kitchen_status(o.lifecycle, o.confirmed_at, now)}, {_ago(o.created_at, now)})"
            for o in orders
        ] or ["none yet"]
        if current_restaurant:
            r = current_restaurant
            lines.append(f"Current restaurant: {r.name} ({r.cuisine}), id {r.id}")
        else:
            lines.append("Current restaurant: none")
        return "\n".join(lines)
