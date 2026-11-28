"""Pure, deterministic recommendation logic: constraints, hard filters, scoring and one-line reasons.

No I/O here. `RecommendationService` loads the data and calls `recommend(...)`.
"""

from collections.abc import Iterable
from decimal import Decimal, InvalidOperation
from uuid import UUID

from .models import (
    Candidate,
    Category,
    Constraints,
    HiddenGroup,
    MenuItem,
    Preference,
    RatedItem,
    Recommendation,
)
from .text import matches_any, normalize_subject, tokens

# Tags that make two dishes "share" something meaningful (reason rule 2). Specific before generic,
# so "salmon" is named rather than "fish".
SHARED_TAGS = (
    "salmon", "tuna", "shrimp", "chicken", "beef", "lamb", "paneer", "halloumi", "tofu",
    "chickpea", "lentil", "pistachio", "coffee", "chocolate", "fish",
)
PESCATARIAN_TAGS = {"fish", "salmon", "tuna", "shrimp"}
DIET_STRICTNESS = {"pescatarian": 1, "vegetarian": 2, "vegan": 3}
CUISINE_LABELS = {
    "indian": "Indian", "burger": "burger", "italian": "Italian", "saudi": "Saudi", "lebanese": "Lebanese",
    "japanese": "Japanese", "healthy": "healthy", "cafe": "café",
}

W_DISH_FAMILY, W_CUISINE, W_TAG, W_SPICE, W_LIKE, W_QUERY = 3.0, 1.0, 0.5, 0.5, 1.5, 2.0
MAX_TAGS_COUNTED = 4
SPICE_PENALTY_PER_LEVEL, BUDGET_PENALTY = 1.0, 2.0

Affinities = dict[tuple[str, str], float]


# --- Constraints --------------------------------------------------------------------------------------


def constraints_from(preferences: Iterable[Preference]) -> Constraints:
    """Hard limits from *active* preferences (superseded/retracted rows are ignored)."""
    c = Constraints()
    for p in preferences:
        if p.status != "active":
            continue
        if p.kind == "allergy":
            c.allergens.add(p.subject)
        elif p.kind == "diet":
            if DIET_STRICTNESS.get(p.subject, 0) > DIET_STRICTNESS.get(c.diet or "", 0):
                c.diet = p.subject
        elif p.kind == "spice" and p.value is not None and p.value.isdigit():
            c.max_spice = int(p.value)
        elif p.kind == "budget" and p.value:
            try:
                c.budget = Decimal(p.value)
            except InvalidOperation:
                pass
        elif p.kind == "dislike" and p.strength <= -2:
            c.hard_dislikes.add(p.subject)
    return c


def soft_tastes(preferences: Iterable[Preference]) -> dict[str, int]:
    """Active like (+) and dislike (−) subjects with their strength."""
    return {p.subject: p.strength for p in preferences if p.status == "active" and p.kind in ("like", "dislike")}


# --- Hard filter --------------------------------------------------------------------------------------


def item_terms(item: MenuItem, cuisine: str | None = None) -> set[str]:
    """Normalised words that describe the item: ingredients, tags, dish family, cuisine and category."""
    terms = {normalize_subject(x) for x in [*item.ingredients, *item.tags]}
    terms |= {item.dish_family, item.category}
    if cuisine:
        terms.add(cuisine)
    return terms


def hide_reason(item: MenuItem, c: Constraints) -> str | None:
    """Why an item must never be recommended to this user, or None if it is allowed."""
    if not item.is_available:
        return "currently unavailable"
    for allergen in item.allergens:
        if allergen in c.allergens:
            return f"contains {allergen.replace('_', ' ')}"
    if c.diet == "vegetarian" and not item.is_vegetarian:
        return "not vegetarian"
    if c.diet == "vegan" and not item.is_vegan:
        return "not vegan"
    if c.diet == "pescatarian" and not (item.is_vegetarian or PESCATARIAN_TAGS & set(item.tags)):
        return "not pescatarian"
    if c.hard_dislikes:
        # Allergens count too: "no dairy from now on" is a -2 dislike of dairy, not an allergy.
        hit = sorted(c.hard_dislikes & ((item_terms(item) - {item.category}) | set(item.allergens)))
        if hit:
            return f"contains {hit[0].replace('_', ' ')}"
    return None


def hard_filter(items: list[MenuItem], c: Constraints) -> tuple[list[MenuItem], list[HiddenGroup]]:
    """Split items into allowed ones and hidden groups (grouped by reason, in first-seen order)."""
    kept: list[MenuItem] = []
    groups: dict[str, list[str]] = {}
    for item in items:
        reason = hide_reason(item, c)
        if reason is None:
            kept.append(item)
        else:
            groups.setdefault(reason, []).append(item.name)
    hidden = [HiddenGroup(reason=r, count=len(names), names=names) for r, names in groups.items()]
    return kept, hidden


def query_matches(item: MenuItem, query_tokens: set[str]) -> bool:
    if not query_tokens:
        return False
    haystack = [item.name, item.name_ar, item.description, item.dish_family.replace("_", " "),
                *item.ingredients, *(t.replace("_", " ") for t in item.tags)]
    return matches_any(query_tokens, haystack)


# --- Scoring ------------------------------------------------------------------------------------------


def score_item(
    item: MenuItem,
    cuisine: str,
    c: Constraints,
    affinities: Affinities,
    tastes: dict[str, int],
    query_tokens: set[str],
) -> float:
    a = affinities.get
    tag_scores = sorted((a(("tag", t), 0.0) for t in set(item.tags)), key=abs, reverse=True)
    terms = item_terms(item, cuisine)
    score = (
        W_DISH_FAMILY * a(("dish_family", item.dish_family), 0.0)
        + W_CUISINE * a(("cuisine", cuisine), 0.0)
        + W_TAG * sum(tag_scores[:MAX_TAGS_COUNTED])
        + W_SPICE * a(("spice", str(item.spice_level)), 0.0)
        + W_LIKE * sum(strength / 2 for subject, strength in tastes.items() if subject in terms)
        + (W_QUERY if query_matches(item, query_tokens) else 0.0)
    )
    if c.max_spice is not None and item.spice_level > c.max_spice:
        score -= SPICE_PENALTY_PER_LEVEL * (item.spice_level - c.max_spice)
    if c.budget is not None and item.category == "main" and item.price > c.budget:
        score -= BUDGET_PENALTY
    return round(score, 3)


def _pick_rated(item: MenuItem, rated: list[RatedItem]) -> RatedItem | None:
    """Prefer a rating from another restaurant, then more stars, then more shared tags, then newest."""
    if not rated:
        return None
    return max(
        rated,
        key=lambda r: (
            r.restaurant_id != item.restaurant_id,
            r.stars,
            len(set(r.tags) & set(item.tags)),
            r.rated_at,
        ),
    )


def reason_for(
    item: MenuItem,
    cuisine: str,
    affinities: Affinities,
    tastes: dict[str, int],
    rated: list[RatedItem],
    query: str,
    query_tokens: set[str],
) -> str:
    """One short English line; the first rule that applies wins."""
    again = [r for r in rated if r.stars >= 4 and r.menu_item_id == item.id]
    if again:
        best = max(again, key=lambda r: (r.stars, r.rated_at))
        return f"You rated this {best.stars}★ last time."
    loved = [r for r in rated if r.stars >= 4 and r.menu_item_id != item.id]

    same_family = _pick_rated(item, [r for r in loved if r.dish_family == item.dish_family])
    if same_family:
        return (f"You rated the {same_family.item_name} at {same_family.restaurant_name} "
                f"{same_family.stars}★ — this is the closest match here.")

    item_shared = [t for t in SHARED_TAGS if t in item.tags]
    sharing = _pick_rated(item, [r for r in loved if set(item_shared) & set(r.tags)])
    if sharing:
        tag = next(t for t in item_shared if t in sharing.tags)
        return (f"Shares {tag} with the {sharing.item_name} you rated {sharing.stars}★ "
                f"at {sharing.restaurant_name}.")

    terms = item_terms(item, cuisine)
    liked = sorted((s for s, v in tastes.items() if v > 0 and s in terms), key=lambda s: (-tastes[s], s))
    if liked:
        return f"You told me you like {liked[0].replace('_', ' ')}."

    if query_matches(item, query_tokens):
        return f'Matches "{query.strip()}".'

    if affinities.get(("cuisine", cuisine), 0.0) > 0:
        return f"You've enjoyed {CUISINE_LABELS.get(cuisine, cuisine)} food before."

    return f"A popular {item.category} that fits your preferences."


def _money(d: Decimal) -> str:
    return str(int(d)) if d == d.to_integral_value() else f"{d:.2f}"


def warnings_for(item: MenuItem, c: Constraints, rated: list[RatedItem]) -> list[str]:
    out = []
    if c.max_spice is not None and item.spice_level > c.max_spice:
        out.append(f"Spicier than you usually like ({item.spice_level}/3)")
    if c.budget is not None and item.category == "main" and item.price > c.budget:
        out.append(f"Over your usual budget ({_money(c.budget)} SAR)")
    disliked = [r for r in rated if r.stars <= 2 and r.dish_family == item.dish_family]
    if disliked:
        r = min(disliked, key=lambda r: (r.stars, -r.rated_at.timestamp()))
        out.append(f"Similar to the {r.item_name} you rated {r.stars}★")
    return out


def recommend(
    items: list[MenuItem],
    cuisine: str,
    constraints: Constraints,
    affinities: Affinities,
    tastes: dict[str, int],
    rated: list[RatedItem],
    query: str = "",
    category: Category | None = None,
    max_price: Decimal | None = None,
    limit: int = 5,
    restaurant_id: UUID | None = None,
) -> Recommendation:
    """Rank one restaurant's menu for one user. Deterministic for the same input."""
    requested = [
        i for i in items
        if (category is None or i.category == category) and (max_price is None or i.price <= max_price)
    ]
    allowed, hidden = hard_filter(requested, constraints)
    q_tokens = tokens(query)

    scored = [(score_item(i, cuisine, constraints, affinities, tastes, q_tokens), i) for i in allowed]
    # Ties: mains first (sensible default for a new user), then cheaper, then by name.
    scored.sort(key=lambda si: (-si[0], si[1].category != "main", si[1].price, si[1].name))

    candidates = [
        Candidate(
            id=i.id, name=i.name, category=i.category, price=i.price, spice_level=i.spice_level,
            is_vegetarian=i.is_vegetarian, allergens=i.allergens, score=s,
            reason=reason_for(i, cuisine, affinities, tastes, rated, query, q_tokens),
            warnings=warnings_for(i, constraints, rated),
        )
        for s, i in scored[: max(1, limit)]
    ]
    rid = restaurant_id or (items[0].restaurant_id if items else None)
    return Recommendation(restaurant_id=rid, candidates=candidates, hidden=hidden)
