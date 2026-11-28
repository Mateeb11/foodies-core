import pytest

from foodies_core.geo import haversine_m
from foodies_core.text import normalize, normalize_subject, similarity, tokens


def test_haversine_known_distance():
    # Spice Route → Qahwa & Crumb is roughly 5 km across central Riyadh
    d = haversine_m(24.69370, 46.68530, 24.66800, 46.73300)
    assert 5_500 < d < 5_700
    assert haversine_m(24.7, 46.6, 24.7, 46.6) == 0


def test_normalize_arabic_forms():
    assert normalize("مَطْبَخ نَجْد") == "مطبخ نجد"  # diacritics
    assert normalize("الأرز والزيتون") == "ارز والزيتون"  # ال prefix + alef forms
    assert normalize("قهوة") == "قهوه"  # taa marbuta
    assert normalize("The  Spice-Route!") == "spice route"


def test_similarity_substring_and_typos():
    assert similarity("spice", "Spice Route") == 1.0
    assert similarity("tandor house", "Tandoor House") > 0.8
    assert similarity("pizza", "Sakura Sushi") < 0.5


@pytest.mark.parametrize("raw,expected", [
    ("Peanuts", "peanut"), ("nuts", "tree_nut"), ("tree nuts", "tree_nut"), ("wheat", "gluten"),
    ("Milk", "dairy"), ("lactose", "dairy"), ("veggie", "vegetarian"), ("Butter Chicken", "butter_chicken"),
    ("chickpeas", "chickpea"), ("hummus", "hummus"), ("Cilantro", "coriander"), ("الكزبرة", "coriander"),
])
def test_normalize_subject(raw, expected):
    assert normalize_subject(raw) == expected


def test_tokens_drop_stopwords():
    assert tokens("I want something with chicken please") == {"chicken"}
