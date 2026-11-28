"""Pure text helpers: Arabic/English normalisation, fuzzy matching, preference subjects."""

import re
from difflib import SequenceMatcher

_AR_DIACRITICS = re.compile(r"[ً-ْٰـ]")  # harakat, dagger alef, tatweel
_PUNCT = re.compile(r"[^\w\s]|_")
_SPACES = re.compile(r"\s+")

STOPWORDS = {
    "a", "an", "the", "and", "or", "with", "without", "for", "of", "in", "on", "at", "to", "me", "my", "i",
    "im", "want", "like", "something", "some", "anything", "please", "give", "show", "get", "have", "is",
    "are", "it", "that", "this", "can", "you", "dish", "food", "today", "really", "very", "would", "id",
    "في", "من", "مع", "على", "او", "و", "ابي", "اريد", "شي", "شيء",
}


def normalize(text: str) -> str:
    """Lowercase, strip Arabic diacritics/tatweel, unify letter forms, drop 'the'/'ال' prefixes and punctuation."""
    s = _AR_DIACRITICS.sub("", text.lower())
    s = s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ة", "ه").replace("ى", "ي")
    s = _PUNCT.sub(" ", s)
    words = []
    for w in s.split():
        if w == "the":
            continue
        if w.startswith("ال") and len(w) > 3:
            w = w[2:]
        words.append(w)
    return _SPACES.sub(" ", " ".join(words)).strip()


def similarity(query: str, candidate: str) -> float:
    """0..1. 1.0 when the normalised query is a substring of the normalised candidate."""
    q, c = normalize(query), normalize(candidate)
    if not q or not c:
        return 0.0
    if q in c:
        return 1.0
    return SequenceMatcher(None, q, c).ratio()


def tokens(text: str) -> set[str]:
    """Meaningful search tokens: normalised, singularised, without stopwords."""
    return {singular(t) for t in normalize(text).split() if t not in STOPWORDS and len(t) >= 2}


def singular(word: str) -> str:
    """Trivial English plural → singular (peanuts → peanut). Leaves 'hummus', 'glass' etc. alone."""
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def matches_any(query_tokens: set[str], haystack: list[str]) -> bool:
    """True if any query token equals, or is a prefix of, a word in the haystack."""
    words = set()
    for text in haystack:
        words |= {singular(w) for w in normalize(text).split()}
    return any(w == t or (len(t) >= 3 and w.startswith(t)) for t in query_tokens for w in words)


SUBJECT_SYNONYMS = {
    "peanut": "peanut",
    "groundnut": "peanut",
    "nut": "tree_nut",
    "tree_nut": "tree_nut",
    "wheat": "gluten",
    "milk": "dairy",
    "lactose": "dairy",
    "veggie": "vegetarian",
    "seafood": "shellfish",
    "cilantro": "coriander",  # menus say coriander; diners (and translations of كزبرة) often say cilantro
    "كزبرة": "coriander",
    "كزبره": "coriander",
    "الكزبرة": "coriander",
    "الكزبره": "coriander",
}


def normalize_subject(subject: str) -> str:
    """'Peanuts' → 'peanut', 'nuts' → 'tree_nut', 'Butter Chicken' → 'butter_chicken'."""
    s = _AR_DIACRITICS.sub("", subject.strip().lower())
    s = re.sub(r"[^\w\s-]", "", s)
    s = re.sub(r"[\s-]+", "_", s).strip("_")
    parts = s.split("_")
    parts[-1] = singular(parts[-1])
    s = "_".join(parts)
    return SUBJECT_SYNONYMS.get(s, s)
