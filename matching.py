"""
matching.py

Turns messy ingredient lines like "2 3.5oz. bags roasted chestnuts" or
"1/2 theelepel pandanpasta" into something comparable against a plain
pantry item name like "chestnuts" or "salt": strip the leading
quantity/unit (reusing the same pattern extract_ingredients.py uses),
drop parenthetical asides and filler phrases ("for garnish", "to
taste"), then compare word-by-word with simple prefix matching so
plurals and small variations ("egg" vs "eggs", "cardamom pod" vs
"cardamom pods") still line up without needing an exact string match.
"""

import re

from extract_ingredients import QUANTITY_PATTERN

_PAREN_RE = re.compile(r"\([^)]*\)")
_FILLER_RE = re.compile(
    r"\b(for garnish|for finishing|for serving|to taste|optional|"
    r"see note|see tip|plus more)\b",
    re.IGNORECASE,
)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]")
_WHITESPACE_RE = re.compile(r"\s+")

# Words shorter than this only match on an exact hit, not a prefix —
# stops something like pantry item "oil" matching a stray "oi" typo,
# or worse, matching too broadly against short unrelated words.
MIN_WORD_LENGTH_FOR_PREFIX_MATCH = 4


def normalize(text: str) -> str:
    text = text.lower()
    text = _NON_ALNUM_RE.sub(" ", text)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    return text


def extract_core_ingredient(line: str) -> str:
    """Strip the leading quantity/unit, parenthetical asides, and
    common filler phrases, leaving roughly just the ingredient name."""
    text = QUANTITY_PATTERN.sub("", line.strip(), count=1)
    text = _PAREN_RE.sub("", text)
    text = _FILLER_RE.sub("", text)
    return text.strip(" ,.-")


def _word_matches(a: str, b: str) -> bool:
    if not a or not b:
        return False
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    if len(shorter) < MIN_WORD_LENGTH_FOR_PREFIX_MATCH:
        return shorter == longer
    return longer.startswith(shorter)


def ingredient_matches_pantry_item(ingredient_line: str, pantry_item: str) -> bool:
    """True if every word of pantry_item has a matching (prefix-aware)
    word somewhere in the ingredient line's core text. Multi-word
    pantry items ('cardamom pods') require all their words to be found,
    so a pantry entry doesn't loosely match on just one shared word."""
    core_words = normalize(extract_core_ingredient(ingredient_line)).split()
    pantry_words = normalize(pantry_item).split()
    if not pantry_words or not core_words:
        return False
    return all(any(_word_matches(pw, cw) for cw in core_words) for pw in pantry_words)


def match_recipes(pantry_items: list, db: dict) -> list:
    """Rank recipes in db by how many ingredients overlap with pantry_items.
    Only considers recipes with status "ok" (ingredients successfully
    extracted). Returns a list of dicts sorted by matched_count
    descending, with recipes needing fewer additional ingredients
    breaking ties."""
    results = []
    for url, entry in db.items():
        if entry.get("status") != "ok":
            continue
        ingredients = entry.get("ingredients", [])
        matched, missing = [], []
        for ing in ingredients:
            if any(ingredient_matches_pantry_item(ing, item) for item in pantry_items):
                matched.append(ing)
            else:
                missing.append(ing)
        results.append(
            {
                "url": url,
                "title": entry.get("title") or url,
                "source": entry.get("source"),
                "matched_count": len(matched),
                "total_count": len(ingredients),
                "matched": matched,
                "missing": missing,
            }
        )
    results.sort(key=lambda r: (r["matched_count"], -len(r["missing"])), reverse=True)
    return results