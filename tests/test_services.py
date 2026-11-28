from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from foodies_core import InvalidInput, NotAllowed, NotFound
from foodies_core.models import AgentSettingsPatch, OrderLineIn, RatingIn, ToolCallLog

from .conftest import ADMIN, FAISAL, HANA, LAYLA, NOURA, OMAR

# --- preferences: supersede, conventions, forget -------------------------------------------------------


async def test_supersede_keeps_history(as_user):
    f = as_user(HANA)
    first = await f.preferences.remember_change("spice", "spice", value="3", evidence="I like it spicy")
    assert first.previous is None
    second = await f.preferences.remember_change("spice", "spice", value="1", evidence="milder please")
    assert second.superseded and second.previous.id == first.preference.id
    history = await f.preferences.history()
    old = next(p for p in history if p.id == first.preference.id)
    assert old.status == "superseded" and old.superseded_by == second.preference.id
    assert [p.value for p in await f.preferences.active()] == ["1"]
    assert (await f.preferences.constraints()).max_spice == 1


async def test_a_like_ends_the_opposite_dislike(as_user):
    f = as_user(HANA)
    never = await f.preferences.remember("dislike", "mushrooms", strength=-2)
    change = await f.preferences.remember_change("like", "mushroom", evidence="fine with mushrooms now")
    assert change.superseded and change.previous.id == never.id and change.previous.status == "retracted"
    assert [(p.kind, p.subject) for p in await f.preferences.active()] == [("like", "mushroom")]
    assert (await f.preferences.constraints()).hard_dislikes == set()


async def test_identical_remember_is_a_no_op(as_user):
    f = as_user(HANA)
    a = await f.preferences.remember("allergy", "Peanuts")
    b = await f.preferences.remember_change("allergy", "peanut")
    assert b.preference.id == a.id and not b.superseded
    assert a.subject == "peanut" and a.strength == -2  # convention enforced


async def test_hana_goes_vegetarian(as_user, world):
    f = as_user(HANA)
    await f.preferences.remember("diet", "veggie")
    rec = await f.recommendations.recommend(world.restaurant("spice-route").id)
    assert all(c.is_vegetarian for c in rec.candidates)


@pytest.mark.parametrize("kind,subject,value", [
    ("allergy", "broccoli", None), ("diet", "keto", None), ("spice", "spice", "7"), ("budget", "budget", "-3"),
    ("budget", "budget", "cheap"), ("mood", "happy", None),
])
async def test_invalid_preferences_are_refused(as_user, kind, subject, value):
    with pytest.raises(InvalidInput):
        await as_user(HANA).preferences.remember(kind, subject, value=value)


async def test_lenient_spice_and_like_strength(as_user):
    f = as_user(HANA)
    assert (await f.preferences.remember("spice", "mild")).value == "1"
    assert (await f.preferences.remember("dislike", "olives", strength=2)).strength == -2
    assert (await f.preferences.remember("budget", "budget", value="40 SAR")).value == "40"


async def test_forget_by_subject(as_user):
    f = as_user(NOURA)
    gone = await f.preferences.forget_by_subject("like", "Salmon")
    assert gone.status == "retracted"
    with pytest.raises(NotFound):
        await f.preferences.forget_by_subject("like", "salmon")


async def test_other_users_preferences_are_invisible(as_user):
    assert await as_user(HANA).preferences.history(user_id=LAYLA) == []
    admin_view = await as_user(ADMIN, admin=True).preferences.history(user_id=LAYLA)
    assert {p.status for p in admin_view} == {"active", "superseded"}


# --- restaurants ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("query,expected", [
    ("spice route", "Spice Route"), ("Tandor", "Tandoor House"), ("مسار التوابل", "Spice Route"),
    ("مطبخ نجد", "Najd Kitchen"), ("الارز و الزيتون", "Cedar & Olive"), ("sakura", "Sakura Sushi"),
    ("japanese", "Sakura Sushi"),
])
async def test_find_restaurant_en_ar(as_user, query, expected):
    matches = await as_user(HANA).restaurants.find(query)
    assert matches and matches[0].name == expected


async def test_find_empty_and_nonsense(as_user):
    f = as_user(HANA)
    assert len(await f.restaurants.find("", limit=3)) == 10
    assert await f.restaurants.find("xqzv") == []


async def test_geofence(as_user, world):
    f = as_user(HANA)
    sr = world.restaurant("spice-route")
    inside = await f.restaurants.resolve_location(sr.lat + 0.0005, sr.lng)  # ~55 m north
    assert inside.inside and inside.inside.name == "Spice Route"
    outside = await f.restaurants.resolve_location(sr.lat + 0.003, sr.lng)  # ~330 m
    assert outside.inside is None
    assert outside.nearby[0].name == "Spice Route" and not outside.nearby[0].inside
    assert 300 < outside.nearby[0].distance_m < 360


# --- menu ----------------------------------------------------------------------------------------------


async def test_menu_search_and_cards(as_user, world):
    f = as_user(OMAR)
    sr = world.restaurant("spice-route").id
    assert [i.name for i in await f.menu.search(sr, "chickpeas")] == ["Chana Masala"]
    constraints = await f.preferences.constraints()
    safe = await f.menu.search(sr, constraints=constraints)
    assert "Peanut Chaat" not in [i.name for i in safe] and all(i.is_vegetarian for i in safe)
    assert {i.category for i in await f.menu.search(sr, category="drink")} == {"drink"}
    a, b = world.item("smash-lab", "cola").id, world.item("spice-route", "garlic-naan").id
    cards = await f.menu.cards([b, a, world.restaurant("spice-route").id])  # last id is not a menu item
    assert [(c.name, c.restaurant_name) for c in cards] == [("Garlic Naan", "Spice Route"), ("Cola", "Smash Lab")]


# --- orders and ratings --------------------------------------------------------------------------------


async def test_order_lifecycle_and_rating(as_user, world):
    f = as_user(HANA)
    sr = world.restaurant("spice-route").id
    order = await f.orders.propose(sr, [OrderLineIn(menu_item_id=world.item("spice-route", "garlic-naan").id,
                                                    quantity=2)])
    assert order.status == "draft" and str(order.total) == "18" and order.items[0].line_total == 18
    order = await f.orders.confirm(order.id)
    assert order.status == "confirmed" and order.seconds_since_confirmed == 0
    with pytest.raises(InvalidInput, match="not served"):
        await f.ratings.rate(order.id, [RatingIn(order_item_id=order.items[0].id, stars=5)])
    later = datetime.now(UTC) + timedelta(seconds=15)
    assert (await f.orders.get(order.id, now=later)).status == "preparing"
    # pretend the kitchen finished (confirmed 31 s ago)
    world.orders[order.id] = world.orders[order.id].model_copy(
        update={"confirmed_at": datetime.now(UTC) - timedelta(seconds=31)})
    assert (await f.orders.get(order.id)).status == "served"
    rated = await f.ratings.rate(order.id, [RatingIn(order_item_id=order.items[0].id, stars=5, comment="great")])
    assert rated.items[0].rating.stars == 5
    # the rating now feeds the taste profile
    profile = await f.taste.profile()
    assert profile.recent_ratings[0].item_name == "Garlic Naan"
    assert any(a.attribute_value == "naan" and a.score > 0 for a in profile.affinities)


async def test_cannot_rate_a_line_from_another_order(as_user, world):
    f = as_user(LAYLA)
    mine = (await f.orders.recent())[0]
    other = (await as_user(FAISAL).orders.recent())[0]
    with pytest.raises(NotAllowed):
        await f.ratings.rate(mine.id, [RatingIn(order_item_id=other.items[0].id, stars=1)])


async def test_cancel_rules_and_isolation(as_user, world):
    f = as_user(HANA)
    order = await f.orders.propose(world.restaurant("smash-lab").id,
                                   [OrderLineIn(menu_item_id=world.item("smash-lab", "cola").id)])
    assert (await f.orders.cancel(order.id)).status == "cancelled"
    with pytest.raises(InvalidInput):
        await f.orders.confirm(order.id)
    with pytest.raises(NotFound):
        await as_user(LAYLA).orders.get(order.id)
    with pytest.raises(InvalidInput):  # item from another restaurant
        await f.orders.propose(world.restaurant("smash-lab").id,
                               [OrderLineIn(menu_item_id=world.item("spice-route", "garlic-naan").id)])


# --- conversations, feedback, admin -------------------------------------------------------------------


async def test_conversation_feedback_and_admin_stats(as_user, world):
    f = as_user(HANA)
    conv = await f.conversations.start("Lunch")
    await f.conversations.set_current_restaurant(conv.id, world.restaurant("spice-route").id)
    await f.conversations.log_user_message(conv.id, "something spicy")
    reply = await f.conversations.log_assistant_message(
        conv.id, "Try the vindaloo.", [ToolCallLog(name="recommend", args={}, ok=True, summary="5 picks")])
    await f.conversations.feedback(reply.id, helpful=True)
    msgs = await f.conversations.transcript(conv.id)
    assert [m.role for m in msgs] == ["user", "assistant"] and msgs[1].feedback.helpful
    assert (await f.conversations.list_mine())[0].helpful_count == 1
    assert (await f.conversations.set_current_restaurant(conv.id, None)).current_restaurant_id is None
    with pytest.raises(NotAllowed):
        await f.conversations.feedback(msgs[0].id, helpful=False)  # user messages cannot be rated
    with pytest.raises(NotFound):
        await as_user(LAYLA).conversations.transcript(conv.id)

    admin = as_user(ADMIN, admin=True).admin
    overview, transcript = await admin.transcript(conv.id)
    assert overview.email == "hana@foodies.demo" and transcript[1].tool_calls[0].name == "recommend"
    stats = await admin.feedback_stats()
    assert (stats.total, stats.helpful, stats.helpful_pct) == (1, 1, 100.0)
    assert stats.recent[0].user_email == "hana@foodies.demo"


def test_feedback_stats_lists_every_row_newest_first():
    from datetime import UTC, datetime, timedelta
    from uuid import uuid4

    from foodies_core.models import FeedbackWithContext
    from foodies_core.services.admin import feedback_stats

    t0 = datetime(2026, 11, 1, tzinfo=UTC)
    rows = [FeedbackWithContext(message_id=uuid4(), helpful=i % 3 != 0, comment=None,
                                created_at=t0 + timedelta(hours=i), conversation_id=uuid4(),
                                message_excerpt="x", user_email="u@foodies.demo")
            for i in range(51)]
    stats = feedback_stats(rows)
    assert len(stats.recent) == stats.total == 51  # the admin page used to see only the newest 20
    assert stats.recent[0].created_at == t0 + timedelta(hours=50)
    assert len(feedback_stats(rows, recent=5).recent) == 5


async def test_admin_user_detail_and_summary(as_user):
    admin = as_user(ADMIN, admin=True).admin
    users = await admin.users()
    assert len(users) == 7
    detail = await admin.user_detail(LAYLA)
    assert detail.profile.email == "layla@foodies.demo"
    assert [p.status for p in detail.preferences].count("superseded") == 1
    assert detail.orders and detail.orders[0].status == "served" and detail.summary is None
    await admin.save_summary(LAYLA, "- Loves heat", "test-model")
    assert (await admin.user_detail(LAYLA)).summary.summary == "- Loves heat"
    assert len(await as_user(HANA).admin.users()) == 1  # a normal user only sees themself


async def test_prompt_context(as_user, world):
    f = as_user(LAYLA)
    text = await f.taste.prompt_context(world.restaurant("tandoor-house"))
    assert "- spice: spice=3" in text and "spice=2" not in text  # superseded value is not shown
    assert "★5 Butter Chicken @ Spice Route, 30 days ago" in text
    assert "Current restaurant: Tandoor House (indian)" in text
    assert len(text.splitlines()) <= 40


# --- settings and profiles -----------------------------------------------------------------------------


async def test_settings_require_key_for_non_platform_provider(as_user):
    s = as_user(ADMIN, admin=True).settings
    with pytest.raises(InvalidInput):
        await s.update(AgentSettingsPatch(provider="anthropic", model="claude-x"))
    with pytest.raises(InvalidInput):
        await s.set_key("openrouter", "k")
    await s.set_key("anthropic", "secret")
    assert {k.provider: k.has_key for k in await s.key_status()}["anthropic"]
    updated = await s.update(AgentSettingsPatch(provider="anthropic", model="claude-x", genui_enabled=False))
    assert updated.provider == "anthropic" and not updated.genui_enabled
    assert await s.get_key("anthropic") == "secret"
    with pytest.raises(NotAllowed):
        await as_user(HANA).settings.get()


async def test_profile_update(as_user):
    p = as_user(HANA).profiles
    assert (await p.update_me(display_name="  Hana  A. ", locale="ar")).display_name == "Hana A."
    with pytest.raises(InvalidInput):
        await p.update_me(locale="fr")


# --- admin overview -----------------------------------------------------------------------------------


async def test_admin_overview_aggregates_every_user(as_user, world):
    hana = as_user(HANA)
    conv = await hana.conversations.start("هلا، وش عندكم حلا؟")
    await hana.conversations.log_user_message(conv.id, "هلا، وش عندكم حلا؟")
    reply = await hana.conversations.log_assistant_message(conv.id, "Try the kunafa.", None)
    await hana.conversations.feedback(reply.id, helpful=False, comment="too short")
    en = await as_user(LAYLA).conversations.start("Hi! What's good at Spice Route?")
    await as_user(LAYLA).conversations.log_user_message(en.id, "Hi! What's good at Spice Route?")

    o = await as_user(ADMIN, admin=True).admin.overview()
    assert o.users_total == 6  # the viewing admin is left out
    # 7 days: Hana + Layla chatted, Reem ordered 5 days ago, Omar + Faisal changed a preference (fixture: now)
    assert o.users_active_30d == 6 and o.users_active_7d == 5
    assert (o.conversations, o.user_messages) == (2, 2)
    assert (o.feedback_total, o.feedback_helpful_pct) == (1, 0.0)
    assert o.orders_served == len(world.orders) == 11  # the personas' served history orders
    assert o.revenue == sum(x.total for x in world.orders.values())
    assert o.avg_order_value == (o.revenue / 11).quantize(Decimal("0.01"))
    stars = [r.stars for _, r in world.ratings.values()]
    assert o.ratings == len(stars) == 27 and o.avg_rating == round(sum(stars) / 27, 2)
    top = o.top_restaurants[0]
    assert top.orders == 2 and top.name in {"Green Bowl Co.", "Najd Kitchen", "Ember Burger Co."}
    assert {d.name for d in o.top_dishes} >= {"Saudi Coffee", "Truffle Fries"}  # ordered twice each
    assert next(d for d in o.top_dishes if d.name == "Saudi Coffee").avg_rating == 4.5
    assert [(i.label, i.count) for i in o.allergies] == [("gluten", 1), ("peanut", 1)]
    assert [i.label for i in o.diets] == ["vegetarian"] and o.diets[0].users[0].display_name == "Omar"
    assert ("pistachio", 1) in [(i.label, i.count) for i in o.likes]
    assert [(i.label, i.count) for i in o.spice] == [("No heat", 1), ("Mild", 2), ("Hot", 1)]
    assert [(i.label, i.count) for i in o.budget] == [("36–60 SAR", 1)]
    assert (o.preferences_superseded, o.preferences_retracted) == (3, 0)
    assert o.preferences_total == o.preferences_active + 3
    assert {c.cuisine for c in o.top_cuisines} >= {"indian", "saudi"}
    assert [(i.label, i.count) for i in o.languages] == [("en", 1), ("ar", 1)]
    assert [r.display_name for r in o.recent] == ["Layla", "Hana"] and o.recent[1].language == "ar"


async def test_admin_overview_empty_platform_has_no_averages():
    from foodies_core import Foodies

    from .fakes import FakeRepositories, World

    w = World()
    w.add_user(ADMIN, "admin@foodies.demo", "Admin")
    o = await Foodies(FakeRepositories(w, ADMIN, admin=True), ADMIN).admin.overview()
    assert (o.users_total, o.orders_served, o.revenue) == (0, 0, 0)
    assert o.avg_order_value is None and o.avg_rating is None and o.feedback_helpful_pct is None
    assert o.preferences_per_user is None and o.recent == []
