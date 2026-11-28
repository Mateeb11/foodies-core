from uuid import UUID

import pytest

from foodies_core import Foodies

from .fakes import FakeRepositories, World

LAYLA = UUID("00000000-0000-4000-a000-000000000011")
OMAR = UUID("00000000-0000-4000-a000-000000000012")
NOURA = UUID("00000000-0000-4000-a000-000000000013")
FAISAL = UUID("00000000-0000-4000-a000-000000000014")
REEM = UUID("00000000-0000-4000-a000-000000000015")
HANA = UUID("00000000-0000-4000-a000-000000000021")
ADMIN = UUID("00000000-0000-4000-a000-000000000001")


def build_world() -> World:
    """The five personas from contracts/00-overview.md, plus an empty user and an admin."""
    w = World()
    for uid, email, name in [(LAYLA, "layla", "Layla"), (OMAR, "omar", "Omar"), (NOURA, "noura", "Noura"),
                             (FAISAL, "faisal", "Faisal"), (REEM, "reem", "Reem"), (HANA, "hana", "Hana"),
                             (ADMIN, "admin", "Admin")]:
        w.add_user(uid, f"{email}@foodies.demo", name)

    # Layla — the spice lover
    w.add_pref(LAYLA, "spice", "spice", value="2", days_ago=40)
    w.add_pref(LAYLA, "spice", "spice", value="3", days_ago=25)
    w.add_pref(LAYLA, "like", "butter_chicken", strength=2)
    w.add_pref(LAYLA, "dislike", "mushroom", strength=-1)
    w.add_history(LAYLA, "spice-route", [("butter-chicken", 5), ("garlic-naan", 4), ("mango-lassi", 5)], 30)
    w.add_history(LAYLA, "ember-burger", [("spicy-jalapeno-smash", 4), ("truffle-fries", 3)], 14)

    # Omar — the careful vegetarian
    w.add_pref(OMAR, "diet", "vegetarian", strength=2)
    w.add_pref(OMAR, "allergy", "peanut", strength=-2)
    w.add_pref(OMAR, "budget", "budget", value="35", days_ago=30)
    w.add_pref(OMAR, "budget", "budget", value="45", days_ago=12)
    w.add_pref(OMAR, "like", "chickpea", strength=1)
    w.add_history(OMAR, "cedar-olive", [("falafel-wrap", 5), ("fattoush", 5), ("ayran", 3)], 20)
    w.add_history(OMAR, "green-bowl", [("falafel-bowl", 4), ("spicy-chickpea-bowl", 4)], 9)

    # Noura — gluten-free, loves salmon
    w.add_pref(NOURA, "allergy", "gluten", strength=-2)
    w.add_pref(NOURA, "spice", "spice", value="1")
    w.add_pref(NOURA, "like", "salmon", strength=2)
    w.add_pref(NOURA, "dislike", "coriander", strength=-2)
    w.add_pref(NOURA, "cuisine", "japanese", strength=1)
    w.add_history(NOURA, "sakura-sushi", [("salmon-sashimi", 5), ("edamame", 4), ("miso-soup", 3)], 25)
    w.add_history(NOURA, "green-bowl", [("salmon-poke-bowl", 5), ("green-salad", 3)], 7)

    # Faisal — burger and grill guy
    w.add_pref(FAISAL, "like", "beef", strength=2)
    w.add_pref(FAISAL, "like", "lamb", strength=1)
    w.add_pref(FAISAL, "dislike", "truffle", strength=-1, source="inferred")
    w.add_pref(FAISAL, "spice", "spice", value="0", days_ago=40)
    w.add_pref(FAISAL, "spice", "spice", value="1", days_ago=10)
    w.add_history(FAISAL, "najd-kitchen", [("lamb-kabsa", 5), ("luqaimat", 4), ("saudi-coffee", 4)], 35)
    w.add_history(FAISAL, "ember-burger", [("double-smash", 5), ("truffle-fries", 2), ("vanilla-shake", 4)], 18)

    # Reem — sweet tooth
    w.add_pref(REEM, "like", "pistachio", strength=2)
    w.add_pref(REEM, "spice", "spice", value="0")
    w.add_pref(REEM, "like", "dessert", strength=1)
    w.add_history(REEM, "najd-kitchen", [("pistachio-kunafa", 5), ("saudi-coffee", 5)], 28)
    w.add_history(REEM, "bella-napoli", [("tiramisu", 5), ("margherita-pizza", 4)], 12)
    w.add_history(REEM, "qahwa-crumb", [("iced-spanish-latte", 4), ("pistachio-croissant", 5)], 5)
    return w


@pytest.fixture
def world() -> World:
    return build_world()


@pytest.fixture
def as_user(world):
    def make(user_id: UUID, admin: bool = False) -> Foodies:
        return Foodies(FakeRepositories(world, user_id, admin=admin), user_id)

    return make
