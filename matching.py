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


# Words that turn a base ingredient into a meaningfully different
# product — having the plain ingredient doesn't mean you have these.
# "chicken" in the pantry shouldn't satisfy a recipe that calls for
# "chicken stock"; you can't substitute one for the other.
DERIVATIVE_WORDS = {
    "stock", "broth", "powder", "extract", "paste", "sauce", "juice",
    "zest", "oil", "vinegar", "flour", "flakes", "chips", "essence",
    "syrup", "jam", "jelly", "puree", "concentrate", "seasoning",
    "bouillon", "cube", "granules",
    # Dutch equivalents, for when these appear as their own separate
    # word rather than fused into a compound (see the SYNONYM_GROUPS
    # comment below on Dutch compounding — this doesn't catch
    # "uipoeder", only a standalone "poeder").
    "poeder", "saus", "siroop",
}


# Groups of regional/dialect names — including across English and
# Dutch — for the same ingredient. All variants in a group get
# rewritten to the first entry (the canonical form) before matching,
# so "aubergine"/"eggplant"/"aubergine" all line up regardless of
# which name either side uses. Deliberately conservative: left out
# anything genuinely ambiguous, like "paprika" (the dried spice in
# English, but unambiguously the vegetable in Dutch — the same word
# means different things depending on which language it's from, and
# this matching has no way to tell which language a given word is in).
#
# Known limitation: Dutch commonly fuses words into compounds
# ("kippenbouillon", "tomatensaus") with no space at all — since
# matching works word-by-word, it can recognize a standalone "kip" or
# "ui" but can't look inside a compound to find the parts. Add new
# groups the same way as these if you hit a common ingredient that's
# still missing.
SYNONYM_GROUPS = [
    ["eggplant", "eggplants", "aubergine", "aubergines"],
    ["chickpea", "chickpeas", "garbanzo bean", "garbanzo beans", "garbanzos"],
    ["arugula", "rocket"],
    ["zucchini", "zucchinis", "courgette", "courgettes"],
    ["bell pepper", "bell peppers", "capsicum", "capsicums"],

    # English <-> Dutch
    ["onion", "onions", "ui", "uien"],
    ["garlic", "knoflook"],
    ["chicken", "kip", "kippen"],
    ["beef", "rundvlees", "rund"],
    ["pork", "varkensvlees", "varken"],
    ["fish", "vis"],
    ["salmon", "zalm"],
    ["egg", "eggs", "ei", "eieren"],
    ["milk", "melk"],
    ["butter", "boter"],
    ["cheese", "kaas"],
    ["cream", "room"],
    ["flour", "bloem"],
    ["sugar", "suiker"],
    ["salt", "zout"],
    ["pepper", "peper"],
    ["oil", "olie"],
    ["vinegar", "azijn"],
    ["rice", "rijst"],
    ["potato", "potatoes", "aardappel", "aardappelen", "aardappels"],
    ["tomato", "tomatoes", "tomaat", "tomaten"],
    ["carrot", "carrots", "wortel", "wortels", "wortelen"],
    ["lemon", "lemons", "citroen", "citroenen"],
    ["apple", "apples", "appel", "appels"],
    ["mushroom", "mushrooms", "champignon", "champignons"],
    ["spinach", "spinazie"],
    ["cabbage", "kool"],
    ["cucumber", "cucumbers", "komkommer", "komkommers"],
    ["lettuce", "sla"],
    ["parsley", "peterselie"],
    ["basil", "basilicum"],
    ["thyme", "tijm"],
    ["ginger", "gember"],
    ["honey", "honing"],
    ["yeast", "gist"],
    ["cinnamon", "kaneel"],
    ["nutmeg", "nootmuskaat"],
    ["walnut", "walnuts", "walnoot", "walnoten"],
    ["almond", "almonds", "amandel", "amandelen"],
    ["chocolate", "chocolade"],
    ["yogurt", "yoghurt"],
]

# Longer phrases first, so a multi-word variant ("garbanzo beans")
# gets replaced before a shorter one that might be its substring.
_SYNONYM_REPLACEMENTS = sorted(
    (
        (variant, group[0])
        for group in SYNONYM_GROUPS
        for variant in group[1:]
    ),
    key=lambda pair: -len(pair[0]),
)
_SYNONYM_RE_PAIRS = [
    (re.compile(rf"\b{re.escape(variant)}\b"), canonical)
    for variant, canonical in _SYNONYM_REPLACEMENTS
]


def apply_synonyms(text: str) -> str:
    for pattern, canonical in _SYNONYM_RE_PAIRS:
        text = pattern.sub(canonical, text)
    return text


def normalize(text: str) -> str:
    text = text.lower()
    text = _NON_ALNUM_RE.sub(" ", text)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    text = apply_synonyms(text)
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
    so a pantry entry doesn't loosely match on just one shared word.

    Also rejects the match if the ingredient line has a "derivative"
    word (stock, powder, juice, etc.) that the pantry item itself
    doesn't specify — otherwise plain "chicken" would satisfy a recipe
    that actually needs "chicken stock"."""
    core_words = normalize(extract_core_ingredient(ingredient_line)).split()
    pantry_words = normalize(pantry_item).split()
    if not pantry_words or not core_words:
        return False
    if not all(any(_word_matches(pw, cw) for cw in core_words) for pw in pantry_words):
        return False

    pantry_words_set = set(pantry_words)
    for word in core_words:
        if word in DERIVATIVE_WORDS and word not in pantry_words_set:
            return False
    return True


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