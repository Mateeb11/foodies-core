"""Integration tests against the hosted Supabase project, signed in as seeded demo users.

Skipped unless SUPABASE_URL, SUPABASE_ANON_KEY and DEMO_PASSWORD (demo account password, provided privately)
are set. Write tests run as the empty demo user Yousef and need SUPABASE_SERVICE_ROLE_KEY to clean up after
themselves (preferences and orders cannot be deleted by users).
"""

import asyncio
import os
from uuid import UUID

import pytest
from supabase import AsyncClientOptions, acreate_client

from foodies_core import CoreConfig, Foodies, NotAllowed, NotFound
from foodies_core.models import AgentSettingsPatch, OrderLineIn, RatingIn, ToolCallLog

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not all(os.getenv(v) for v in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "DEMO_PASSWORD")),
                       reason="SUPABASE_URL / SUPABASE_ANON_KEY / DEMO_PASSWORD not set"),
]
needs_service = pytest.mark.skipif(not os.getenv("SUPABASE_SERVICE_ROLE_KEY"),
                                   reason="SUPABASE_SERVICE_ROLE_KEY not set")

PASSWORD = os.getenv("DEMO_PASSWORD", "")  # provided privately; never hard-coded
USERS = {
    "admin": "00000000-0000-4000-a000-000000000001",
    "layla": "00000000-0000-4000-a000-000000000011",
    "omar": "00000000-0000-4000-a000-000000000012",
    "noura": "00000000-0000-4000-a000-000000000013",
    "faisal": "00000000-0000-4000-a000-000000000014",
    "reem": "00000000-0000-4000-a000-000000000015",
    "hana": "00000000-0000-4000-a000-000000000021",
    "yousef": "00000000-0000-4000-a000-000000000022",
}
_tokens: dict[str, str] = {}


async def sign_in(name: str) -> str:
    if name not in _tokens:
        client = await acreate_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_ANON_KEY"],
                                      AsyncClientOptions(persist_session=False, auto_refresh_token=False))
        res = await client.auth.sign_in_with_password({"email": f"{name}@foodies.demo", "password": PASSWORD})
        _tokens[name] = res.session.access_token
    return _tokens[name]


async def as_user(name: str) -> Foodies:
    return await Foodies.for_user(CoreConfig.from_env(), await sign_in(name), user_id=USERS[name])


async def restaurant_id(f: Foodies, slug: str) -> UUID:
    return next(r.id for r in await f.restaurants.list() if r.slug == slug)


async def top_pick(name: str, slug: str, **kw):
    f = await as_user(name)
    return await f.recommendations.recommend(await restaurant_id(f, slug), **kw)


# --- the persona demos, on the real seed --------------------------------------------------------------


async def test_layla_cross_restaurant_reason():
    rec = await top_pick("layla", "tandoor-house")
    top = rec.candidates[0]
    assert top.name == "Murgh Makhani"
    assert top.reason == "You rated the Butter Chicken at Spice Route 5★ — this is the closest match here."


async def test_omar_hidden_items_and_chana_masala():
    rec = await top_pick("omar", "spice-route")
    assert rec.candidates[0].name == "Chana Masala"
    hidden = {g.reason: g.names for g in rec.hidden}
    assert "Peanut Chaat" in hidden.get("contains peanut", [])
    assert "Butter Chicken" in hidden.get("not vegetarian", [])
    assert all(c.is_vegetarian and "peanut" not in c.allergens for c in rec.candidates)


async def test_noura_gluten_free_salmon():
    # Real history: Noura (coeliac) ordered the Grilled Salmon at Bella Napoli herself and rated it 5★.
    rec = await top_pick("noura", "bella-napoli", limit=50)
    assert rec.candidates[0].name == "Grilled Salmon"
    assert rec.candidates[0].reason == "You rated this 5★ last time."
    assert all("gluten" not in c.allergens for c in rec.candidates)
    hidden = {g.reason: g.names for g in rec.hidden}
    assert {"Margherita Pizza", "Diavola Pizza", "Fettuccine Alfredo", "Tiramisu"} <= set(hidden["contains gluten"])
    assert len(hidden["contains gluten"]) == 8


async def test_faisal_dairy_free_and_cross_restaurant():
    # Faisal went dairy-free: every Smash Lab burger (Classic Smash included) is hidden for its dairy.
    rec = await top_pick("faisal", "smash-lab", limit=50)
    hidden = {g.reason: g.names for g in rec.hidden}
    assert {"Classic Smash", "Triple Smash", "Mushroom Swiss Smash"} <= set(hidden["contains dairy"])
    assert rec.candidates and all("dairy" not in c.allergens for c in rec.candidates)
    # ...and beef carries over from the Ember Double Smash he rated 5★ to a restaurant he never ordered at.
    rec = await top_pick("faisal", "cedar-olive")
    assert rec.candidates[0].name == "Beef Shawarma Wrap"
    assert "Double Smash you rated 5★ at Ember Burger Co." in rec.candidates[0].reason
    assert all("dairy" not in c.allergens for c in rec.candidates)
    assert "Mixed Grill" in {g.reason: g.names for g in rec.hidden}["contains dairy"]


async def test_reem_kunafa():
    rec = await top_pick("reem", "cedar-olive", category="dessert")
    assert rec.candidates[0].name == "Kunafa Nabulsieh"
    assert "Pistachio Kunafa at Najd Kitchen 5★" in rec.candidates[0].reason


# --- reads, isolation, admin ---------------------------------------------------------------------------


async def test_restaurants_menu_and_taste():
    f = await as_user("layla")
    assert len(await f.restaurants.list()) == 10
    assert (await f.restaurants.find("مسار التوابل"))[0].slug == "spice-route"
    sr = await restaurant_id(f, "spice-route")
    items = await f.menu.for_restaurant(sr)
    assert len(items) >= 12
    cards = await f.menu.cards([items[1].id, items[0].id])
    assert [c.id for c in cards] == [items[1].id, items[0].id] and cards[0].restaurant_name == "Spice Route"
    profile = await f.taste.profile(top=50)
    assert profile.constraints.max_spice == 3  # the superseding value (medium → very hot)
    assert profile.constraints.hard_dislikes == {"mushroom"}
    assert profile.affinities[0].attribute_value == "indian" and profile.affinities[0].score > 0
    assert any(a.attribute_value == "butter_chicken" and a.score > 0 for a in profile.affinities)
    assert any(a.attribute_value == "mushroom" and a.score < 0 for a in profile.affinities)
    orders = await f.orders.recent(limit=20)
    served = [o for o in orders if o.status == "served"]
    assert len(served) == 4 and {o.status for o in orders} <= {"served", "cancelled"}
    assert all(i.rating is not None for o in served for i in o.items)
    assert any(i.name == "Butter Chicken" and i.rating.stars == 5 for o in served for i in o.items)
    text = await f.taste.prompt_context(None)
    assert "Pistachio Croissant @ Qahwa & Crumb" in text and "max_spice=3" in text and "never=mushroom" in text


async def test_user_isolation():
    layla = await as_user("layla")
    omar = await as_user("omar")
    assert await layla.preferences.history(user_id=UUID(USERS["omar"])) == []
    omar_order = (await omar.orders.recent())[0]
    with pytest.raises(NotFound):
        await layla.orders.get(omar_order.id)
    assert [u.email for u in await layla.admin.users()] == ["layla@foodies.demo"]
    assert all(c.user_id == UUID(USERS["layla"]) for c in await layla.admin.conversations())
    with pytest.raises((NotAllowed, NotFound)):
        await layla.settings.get()


async def test_admin_views():
    admin = (await as_user("admin")).admin
    users = await admin.users()
    assert {"layla@foodies.demo", "hana@foodies.demo"} <= {u.email for u in users}
    detail = await admin.user_detail(UUID(USERS["layla"]))
    assert "superseded" in {p.status for p in detail.preferences}
    assert detail.orders and detail.affinities
    convs = await admin.conversations(limit=100)
    assert len({c.user_id for c in convs}) >= 5
    _, messages = await admin.transcript(convs[-1].id)
    assert messages
    stats = await admin.feedback_stats()
    assert stats.total >= 5 and stats.not_helpful >= 1


async def test_settings_service_role_and_admin():
    svc = await Foodies.for_service(CoreConfig.from_env()) if os.getenv("SUPABASE_SERVICE_ROLE_KEY") else None
    admin = await as_user("admin")
    settings = await admin.settings.get()
    assert settings.provider in ("openrouter", "gemini", "openai", "anthropic")
    assert {k.provider for k in await admin.settings.key_status()} == {"gemini", "openai", "anthropic"}
    same = await admin.settings.update(AgentSettingsPatch(genui_enabled=settings.genui_enabled))
    assert same.genui_enabled == settings.genui_enabled
    if svc:
        assert (await svc.settings.get()).model == (await admin.settings.get()).model
        status = {k.provider: k.has_key for k in await admin.settings.key_status()}
        assert (await svc.settings.get_key("gemini") is not None) == status["gemini"]


# --- writes (as the empty user Yousef, cleaned up with the service role) ------------------------------


async def _cleanup_yousef() -> None:
    client = await acreate_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"],
                                  AsyncClientOptions(persist_session=False, auto_refresh_token=False))
    uid = USERS["yousef"]
    for table in ("ratings", "orders", "conversations"):
        await client.table(table).delete().eq("user_id", uid).execute()
    # superseded_by points at other rows of the same user: clear it before deleting
    await client.table("user_preferences").update({"superseded_by": None}).eq("user_id", uid).execute()
    await client.table("user_preferences").delete().eq("user_id", uid).execute()


@pytest.fixture
async def yousef():
    await _cleanup_yousef()
    yield await as_user("yousef")
    await _cleanup_yousef()


@needs_service
async def test_memory_evolves_and_drives_recommendations(yousef):
    f = yousef
    sr = await restaurant_id(f, "spice-route")
    await f.preferences.remember("allergy", "peanuts", evidence="I'm allergic to peanuts")
    first = await f.preferences.remember_change("spice", "spice", value="3")
    again = await f.preferences.remember_change("spice", "spice", value="3")
    assert again.preference.id == first.preference.id and not again.superseded  # identical → no-op
    change = await f.preferences.remember_change("spice", "spice", value="1")
    assert change.superseded and change.previous.id == first.preference.id
    history = await f.preferences.history()
    assert next(p for p in history if p.id == first.preference.id).superseded_by == change.preference.id
    await f.preferences.remember("diet", "vegetarian")
    rec = await f.recommendations.recommend(sr, limit=20)
    assert all(c.is_vegetarian and "peanut" not in c.allergens for c in rec.candidates)
    assert (await f.preferences.forget_by_subject("diet", "vegetarian")).status == "retracted"


@needs_service
async def test_conversation_and_feedback(yousef):
    f = yousef
    conv = await f.conversations.start("Integration test")
    await f.conversations.set_current_restaurant(conv.id, await restaurant_id(f, "smash-lab"))
    await f.conversations.log_user_message(conv.id, "hi")
    reply = await f.conversations.log_assistant_message(
        conv.id, "Hello!", [ToolCallLog(name="recommend", args={"limit": 3}, ok=True, summary="3 picks")])
    fb = await f.conversations.feedback(reply.id, helpful=False, comment="meh")
    assert fb.helpful is False
    fb = await f.conversations.feedback(reply.id, helpful=True)  # upsert
    messages = await f.conversations.transcript(conv.id)
    assert messages[1].feedback.helpful and messages[1].tool_calls[0].args == {"limit": 3}
    assert (await f.conversations.list_mine())[0].helpful_count == 1
    await f.conversations.delete(conv.id)
    with pytest.raises(NotFound):
        await f.conversations.get(conv.id)


@needs_service
async def test_order_confirm_serve_rate(yousef):
    f = yousef
    sl = await restaurant_id(f, "smash-lab")
    items = {i.slug: i for i in await f.menu.for_restaurant(sl)}
    order = await f.orders.propose(sl, [OrderLineIn(menu_item_id=items["classic-smash"].id, quantity=2)])
    assert order.status == "draft" and order.total == items["classic-smash"].price * 2
    order = await f.orders.confirm(order.id)
    assert order.status == "confirmed"
    with pytest.raises(Exception, match="(?i)not served"):
        await f.ratings.rate(order.id, [RatingIn(order_item_id=order.items[0].id, stars=5)])
    await asyncio.sleep(31)
    assert (await f.orders.get(order.id)).status == "served"
    rated = await f.ratings.rate(order.id, [RatingIn(order_item_id=order.items[0].id, stars=5)])
    assert rated.items[0].rating.stars == 5
    # the new rating shows up in the taste profile and the next recommendation elsewhere
    rec = await f.recommendations.recommend(await restaurant_id(f, "ember-burger"))
    assert "Classic Smash at Smash Lab 5★" in rec.candidates[0].reason


async def test_admin_overview_matches_user_rows():
    admin = (await as_user("admin")).admin
    o = await admin.overview()
    users = [u for u in await admin.users() if u.email != "admin@foodies.demo"]
    assert o.users_total == len(users)
    assert o.conversations == sum(u.conversations_count for u in users)
    assert o.preferences_active == sum(u.active_preferences for u in users)
    assert o.orders_served > 0 and o.revenue > 0 and o.top_restaurants and o.recent
    assert o.user_messages > 0 and {i.label for i in o.languages} == {"en", "ar"}
    mine = await (await as_user("layla")).admin.overview()  # RLS: a diner only aggregates their own rows
    assert mine.users_total == 0 and mine.conversations == 0
