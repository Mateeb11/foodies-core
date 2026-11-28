"""Each persona's demo (see the foodies-db README), end to end through RecommendationService + fakes."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from foodies_core import scoring
from foodies_core.models import Constraints, Preference, RatedItem

from .catalog import menu_items, uid
from .conftest import FAISAL, HANA, LAYLA, NOURA, OMAR, REEM


async def recommend(as_user, world, user, restaurant_slug, **kw):
    return await as_user(user).recommendations.recommend(world.restaurant(restaurant_slug).id, **kw)


async def test_layla_cross_restaurant_butter_chicken(as_user, world):
    rec = await recommend(as_user, world, LAYLA, "tandoor-house")
    top = rec.candidates[0]
    assert top.name == "Murgh Makhani"
    assert top.reason == "You rated the Butter Chicken at Spice Route 5★ — this is the closest match here."
    assert top.warnings == []  # spice 1 is well under her (superseding) max of 3


async def test_omar_peanut_and_meat_hidden_chana_first(as_user, world):
    rec = await recommend(as_user, world, OMAR, "spice-route")
    names = [c.name for c in rec.candidates]
    assert names[0] == "Chana Masala"
    assert rec.candidates[0].reason.startswith("Shares chickpea with the Falafel Wrap you rated 5★")
    hidden = {g.reason: g.names for g in rec.hidden}
    assert hidden["contains peanut"] == ["Peanut Chaat"]
    assert set(hidden["not vegetarian"]) == {"Butter Chicken", "Lamb Biryani", "Chicken Vindaloo"}
    assert not {"Peanut Chaat", "Butter Chicken"} & set(names)


async def test_omar_budget_uses_superseding_value(as_user, world):
    # Paneer Butter Masala is 46 SAR: over the active budget (45), under nothing else
    rec = await recommend(as_user, world, OMAR, "spice-route", category="main", limit=10)
    paneer = next(c for c in rec.candidates if c.name == "Paneer Butter Masala")
    assert "Over your usual budget (45 SAR)" in paneer.warnings


async def test_noura_gluten_free_only_salmon_reason(as_user, world):
    rec = await recommend(as_user, world, NOURA, "bella-napoli", limit=10)
    names = [c.name for c in rec.candidates]
    assert names[0] == "Grilled Salmon"
    assert rec.candidates[0].reason == "Shares salmon with the Salmon Sashimi you rated 5★ at Sakura Sushi."
    assert all("gluten" not in c.allergens for c in rec.candidates)
    assert set(next(g.names for g in rec.hidden if g.reason == "contains gluten")) == {
        "Margherita Pizza", "Diavola Pizza", "Tiramisu"}


async def test_faisal_classic_smash_and_fries_warning(as_user, world):
    rec = await recommend(as_user, world, FAISAL, "smash-lab", limit=10)
    top = rec.candidates[0]
    assert top.name == "Classic Smash"
    assert top.reason == "You rated the Double Smash at Ember Burger Co. 5★ — this is the closest match here."
    fries = next(c for c in rec.candidates if c.name == "Sweet Potato Fries")
    assert "Similar to the Truffle Fries you rated 2★" in fries.warnings
    hot = next(c for c in rec.candidates if c.name == "Nashville Hot Chicken")
    assert "Spicier than you usually like (3/3)" in hot.warnings
    assert hot.score < top.score


async def test_reem_kunafa_from_najd(as_user, world):
    for kw in ({}, {"category": "dessert"}):
        rec = await recommend(as_user, world, REEM, "cedar-olive", **kw)
        top = rec.candidates[0]
        assert top.name == "Kunafa Nabulsieh"
        assert top.reason == "You rated the Pistachio Kunafa at Najd Kitchen 5★ — this is the closest match here."


async def test_empty_profile_is_stable_and_honest(as_user, world):
    a = await recommend(as_user, world, HANA, "spice-route")
    b = await recommend(as_user, world, HANA, "spice-route")
    assert a == b
    assert [c.category for c in a.candidates[:3]] == ["main"] * 3  # mains first, cheapest first
    prices = [c.price for c in a.candidates if c.category == "main"]
    assert prices == sorted(prices)
    assert a.candidates[0].reason == "A popular main that fits your preferences."
    assert a.hidden == []


async def test_query_boosts_matching_items(as_user, world):
    rec = await recommend(as_user, world, HANA, "spice-route", query="something with lamb")
    assert rec.candidates[0].name == "Lamb Biryani"
    assert rec.candidates[0].reason == 'Matches "something with lamb".'


# --- pure scoring edge cases ---------------------------------------------------------------------------


def _pref(kind, subject, value=None, strength=1, status="active"):
    t = datetime.now(UTC)
    return Preference(id=uuid4(), user_id=HANA, kind=kind, subject=subject, value=value, strength=strength,
                      status=status, superseded_by=None, source="stated", evidence=None, conversation_id=None,
                      created_at=t, updated_at=t)


def test_allergen_is_never_recommended_even_with_perfect_affinity():
    items = [i for (r, _), i in menu_items().items() if r == "spice-route"]
    affinities = {("dish_family", "chaat"): 10.0, ("tag", "street_food"): 10.0}
    rec = scoring.recommend(items, "indian", Constraints(allergens={"peanut"}), affinities,
                            {"peanut": 2}, [], query="peanut chaat", limit=20)
    assert "Peanut Chaat" not in [c.name for c in rec.candidates]
    assert rec.hidden[0].reason == "contains peanut"


def test_superseded_and_retracted_preferences_are_ignored():
    c = scoring.constraints_from([
        _pref("spice", "spice", "1", status="superseded"),
        _pref("spice", "spice", "3"),
        _pref("allergy", "peanut", strength=-2, status="retracted"),
        _pref("budget", "budget", "45"),
        _pref("diet", "vegetarian", strength=2),
        _pref("diet", "vegan", strength=2),
        _pref("dislike", "coriander", strength=-2),
        _pref("dislike", "mushroom", strength=-1),
    ])
    assert c.max_spice == 3 and c.allergens == set() and c.budget == Decimal("45")
    assert c.diet == "vegan"  # strictest wins
    assert c.hard_dislikes == {"coriander"}  # only -2 dislikes are hard
    assert scoring.soft_tastes([_pref("like", "beef", strength=2, status="superseded")]) == {}


def test_spice_and_budget_penalties():
    item = menu_items()[("spice-route", "chicken-vindaloo")]  # spice 3, 49 SAR main
    base = scoring.score_item(item, "indian", Constraints(), {}, {}, set())
    hot = scoring.score_item(item, "indian", Constraints(max_spice=1), {}, {}, set())
    pricey = scoring.score_item(item, "indian", Constraints(budget=Decimal("40")), {}, {}, set())
    assert base - hot == 2.0  # 1.0 per level over
    assert base - pricey == 2.0
    assert scoring.warnings_for(item, Constraints(max_spice=1, budget=Decimal("40")), []) == [
        "Spicier than you usually like (3/3)", "Over your usual budget (40 SAR)"]


def test_hard_dislike_hides_by_ingredient():
    item = menu_items()[("spice-route", "chana-masala")]  # has garam masala
    assert scoring.hide_reason(item, Constraints(hard_dislikes={"garam_masala"})) == "contains garam masala"


def test_hard_dislike_of_an_allergen_hides_items_listing_it():
    items = menu_items()
    no_dairy = Constraints(hard_dislikes={"dairy"})
    assert scoring.hide_reason(items[("ember-burger", "vanilla-shake")], no_dairy) == "contains dairy"
    assert scoring.hide_reason(items[("najd-kitchen", "lamb-kabsa")], no_dairy) is None


def test_same_restaurant_rating_loses_to_other_restaurant():
    items = menu_items()
    target = items[("tandoor-house", "murgh-makhani")]

    def rated(slug, restaurant, name, stars, rid):
        return RatedItem(rating_id=uuid4(), stars=stars, comment=None, rated_at=datetime.now(UTC),
                         order_item_id=uuid4(), menu_item_id=uuid4(), item_name=name, restaurant_id=rid,
                         restaurant_name=restaurant, cuisine="indian", dish_family="butter_chicken", tags=[],
                         spice_level=1, category="main")

    same = rated("x", "Tandoor House", "Old Makhani", 5, uid("tandoor-house"))
    other = rated("y", "Spice Route", "Butter Chicken", 4, uid("spice-route"))
    reason = scoring.reason_for(target, "indian", {}, {}, [same, other], "", set())
    assert reason.startswith("You rated the Butter Chicken at Spice Route 4★")
