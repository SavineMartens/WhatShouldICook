"""
extract_ingredients.py

Given a recipe URL, try four strategies in order of reliability:
  1. schema.org JSON-LD "Recipe" markup (clean, structured — most food-blog sites)
  2. An HTML heading (h1-h4 / strong / b) whose text is "ingredients",
     followed by a <ul>/<ol> list (common on DIY / craft / how-to sites)
  3. Free-text pattern matching: scan all text for a block after a short
     line containing the word "ingredients" (e.g. "Step 1: Ingredients")
     and split it into ingredient entries
  4. Unit-density detection: no "Ingredients" heading required at all —
     scan every line for measurement patterns (quantity + unit, or
     "juice of ...") and find the contiguous block where these cluster,
     pulling in short adjacent no-quantity lines too (e.g. "Maldon salt,
     for finishing"). Used for sites that just drop a list under a
     "YIELD: ..." line with no explicit ingredients heading at all.

Fetching automatically falls back to a headless browser (Playwright) when
the plain HTML response looks too thin to be real content — common on
JS-rendered sites like Instructables. Install with:
    pip install playwright
    playwright install chromium

Usage:
    python extract_ingredients.py "<url>"

Returns a dict:
    {
        "url": ...,
        "title": "Confit Fennel with Saffron" | None,
        "method": "json-ld" | "heading-list" | "regex-fallback" | "unit-density-fallback" | "none",
        "ingredients": [ "2 fennel, halved", "60g unsalted butter", ... ]
    }
"""

import json
import re
import sys
from typing import Optional

import requests
from bs4 import BeautifulSoup

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,nl;q=0.8",
}

# If the plain-requests HTML has less visible text than this, assume the
# page is JS-rendered and re-fetch it with a headless browser instead.
MIN_TEXT_LENGTH_THRESHOLD = 500

# Shared list of measurement units, used by both QUANTITY_PATTERN and
# MEASURE_UNIT_RE so metric/imperial coverage stays consistent everywhere.
# Includes metric abbreviations (g, kg, ml, cl, dl) as well as spelled-out
# forms (gram/grams, litre/liter, etc.) since sites vary in which they use.
UNIT_WORDS = (
    r"g|gram[s]?|kg|kilogram[s]?|kilo[s]?|mg|milligram[s]?|"
    r"ml|milliliter[s]?|millilitre[s]?|cl|centiliter[s]?|centilitre[s]?|"
    r"dl|deciliter[s]?|decilitre[s]?|l|liter[s]?|litre[s]?|"
    r"oz|ounce[s]?|lb[s]?|pound[s]?|"
    r"cup[s]?|tbsp|tablespoon[s]?|tsp|teaspoon[s]?|"
    r"pinch(?:es)?|clove[s]?|slice[s]?|can[s]?|piece[s]?|"
    r"stick[s]?|pod[s]?|strip[s]?|bag[s]?|dozen|bunch(?:es)?|sprig[s]?|"
    # Dutch measurement words (theelepel = tsp, eetlepel = tbsp, etc.)
    r"theelepel[s]?|eetlepel[s]?|snufje[s]?|teentje[s]?|blikje[s]?|blik(?:jes)?|"
    r"plakje[s]?|plak(?:ken)?|takje[s]?|zakje[s]?|ons|druppel[s]?"
)

# Matches things like: "1 cup flour", "60g butter", "2 tbsp sugar", "1/2 tsp salt"
# Cookbooks often typeset fractions as single Unicode characters
# ("½ tbsp") rather than "1/2 tbsp" — without these, a line like that
# has no ASCII digit at all and gets missed as a quantity entirely.
_FRACTION_CHARS = "½⅓⅔¼¾⅕⅙⅐⅛⅑⅒⅖⅗⅘⅚⅜⅝⅞"

QUANTITY_PATTERN = re.compile(
    rf"^\s*([\d{_FRACTION_CHARS}][\d/.\s{_FRACTION_CHARS}]*)\s*(?:{UNIT_WORDS})?\s+",
    re.IGNORECASE,
)

INGREDIENT_WORD_RE = re.compile(r"\bingredients?\b", re.IGNORECASE)

# A line/element counts as an "ingredients heading" if it contains the
# word "ingredients" AND reads like a short title rather than a sentence
# (so "Step 1: Ingredients" and "INGREDIENTS you'll need" both match, but
# "mix all the ingredients together for five minutes" does not).
MAX_HEADING_WORDS = 6


def is_ingredient_heading(text: str) -> bool:
    text = text.strip()
    if not text or len(text.split()) > MAX_HEADING_WORDS:
        return False
    return bool(INGREDIENT_WORD_RE.search(text))


def render_with_playwright(url: str) -> str:
    """Load the page in a real (headless) browser and return the fully
    rendered HTML, for sites that inject content via JavaScript."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(user_agent=HEADERS["User-Agent"])
        page.goto(url, wait_until="networkidle", timeout=20000)
        html = page.content()
        browser.close()
    return html


def fetch_soup(url: str) -> BeautifulSoup:
    html = None
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        html = resp.text
    except requests.exceptions.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else None
        if status in (403, 429, 503):
            # Likely bot-detection (Cloudflare and similar) rather than a
            # real 404/500 — worth retrying with a real browser engine.
            print(
                f"[info] Got {status} from plain requests for {url}; "
                f"retrying with a headless browser",
                file=sys.stderr,
            )
        else:
            raise
    except requests.exceptions.RequestException as exc:
        print(
            f"[warn] Plain requests failed ({exc}); "
            f"retrying with a headless browser for {url}",
            file=sys.stderr,
        )

    soup = BeautifulSoup(html, "html.parser") if html is not None else None
    visible_text = soup.get_text(strip=True) if soup is not None else ""

    if soup is None or len(visible_text) < MIN_TEXT_LENGTH_THRESHOLD:
        # Either the plain request was blocked/failed outright, or the HTML
        # it did return looks too thin to be real content (JS-rendered
        # page). Either way, re-fetch with a headless browser.
        try:
            rendered_html = render_with_playwright(url)
            soup = BeautifulSoup(rendered_html, "html.parser")
        except Exception as exc:  # playwright not installed, browser failure, etc.
            detail = f"{type(exc).__name__}: {exc}" if str(exc) else f"{type(exc).__name__} (no message)"
            if soup is None:
                # We have nothing at all to fall back to — surface the error.
                raise RuntimeError(
                    f"Could not fetch {url}: plain requests was blocked/failed "
                    f"and Playwright render also failed ({detail})"
                ) from exc
            print(
                f"[warn] Playwright render failed ({detail}); "
                f"falling back to plain requests HTML for {url}",
                file=sys.stderr,
            )

    return soup


def try_json_ld(soup: BeautifulSoup) -> Optional[list]:
    for tag in soup.find_all("script", type="application/ld+json"):
        if not tag.string:
            continue
        try:
            data = json.loads(tag.string)
        except json.JSONDecodeError:
            continue

        candidates = data if isinstance(data, list) else data.get("@graph", [data])
        for item in candidates:
            if not isinstance(item, dict):
                continue
            item_type = item.get("@type")
            types = item_type if isinstance(item_type, list) else [item_type]
            if "Recipe" in types and "recipeIngredient" in item:
                ingredients = item["recipeIngredient"]
                if ingredients:
                    return ingredients
    return None


def try_heading_list(soup: BeautifulSoup) -> Optional[list]:
    """Find a heading/bold element whose text is 'Ingredients', then grab
    the next <ul>/<ol> sibling (searching a few elements forward in case
    of wrapper divs)."""
    candidates = soup.find_all(["h1", "h2", "h3", "h4", "h5", "strong", "b", "p"])
    for el in candidates:
        text = el.get_text(strip=True)
        if not is_ingredient_heading(text):
            continue

        node = el
        for _ in range(6):  # look a few siblings ahead for the list
            node = node.find_next_sibling()
            if node is None:
                break
            if node.name in ("ul", "ol"):
                items = [li.get_text(" ", strip=True) for li in node.find_all("li")]
                items = [i for i in items if i]
                if items:
                    return items
            # some sites nest the list inside a wrapper div
            nested = node.find(["ul", "ol"]) if hasattr(node, "find") else None
            if nested:
                items = [li.get_text(" ", strip=True) for li in nested.find_all("li")]
                items = [i for i in items if i]
                if items:
                    return items
    return None


# Words that signal a recipe-metadata line (yield, servings, timing) rather
# than an actual ingredient, even though such lines often contain a number.
METADATA_LINE_RE = re.compile(
    r"\b(yield|serves|servings|prep\s*time|cook\s*time|total\s*time|makes)\b",
    re.IGNORECASE,
)

MEASURE_UNIT_RE = re.compile(rf"\b(?:{UNIT_WORDS})\b", re.IGNORECASE)
HAS_DIGIT_RE = re.compile(rf"[\d{_FRACTION_CHARS}]")
JUICE_OF_RE = re.compile(r"\bjuice of\b", re.IGNORECASE)

# A short line signals a sub-section label — "Voor de vulling:", "For
# the filling:", "Sauce:" — regardless of language; treat these as free
# passes that extend an ingredient block without counting against the
# gap budget, and exclude them from the final ingredient output.
# Not every cookbook uses a trailing colon for this ("For the green
# sauce", "To serve" with no colon at all), so two extra patterns catch
# the common English conventions that don't.
MAX_HEADER_WORDS = 6

_FOR_THE_HEADER_RE = re.compile(r"^for\s+the\s+.{1,40}$", re.IGNORECASE)
_COMMON_HEADER_PHRASES = {
    "to serve", "to garnish", "for serving", "for garnish",
    "garnish", "toppings", "topping", "for the topping",
}


def is_section_header(line: str) -> bool:
    stripped = line.strip()
    if not stripped or len(stripped.split()) > MAX_HEADER_WORDS:
        return False
    if stripped.endswith(":"):
        return True
    lowered = stripped.rstrip(":").lower()
    if lowered in _COMMON_HEADER_PHRASES:
        return True
    if _FOR_THE_HEADER_RE.match(stripped):
        return True
    return False


def is_measurement_line(line: str) -> bool:
    """A line 'looks like' an ingredient measurement if it has a number
    together with a unit word, or matches a phrase pattern like
    'juice of 1 orange'. Recipe-metadata lines (yield/servings/time) are
    excluded even if they technically contain a number + unit word."""
    if METADATA_LINE_RE.search(line):
        return False
    if JUICE_OF_RE.search(line):
        return True
    return bool(HAS_DIGIT_RE.search(line) and MEASURE_UNIT_RE.search(line))


# How many consecutive no-unit lines (e.g. "1 egg", "Maldon salt, for
# finishing") can bridge a gap between measurement lines within one block.
MAX_CONSECUTIVE_GAP = 3


# Tesseract sometimes misreads a small vulgar-fraction glyph (½, ¼) as
# a standalone "Y", "¥", or "Ya" at the start of a line — observed
# directly from real photo OCR output, not a guess. Narrow pattern
# (must be followed by whitespace) so it doesn't catch real words like
# "Yellow onion".
_MISREAD_FRACTION_RE = re.compile(r"^(?:[Y¥]%?|Ya)\s")


def _classify_line(line: str) -> str:
    if is_section_header(line):
        return "header"
    if is_measurement_line(line):
        return "measured"

    stripped = line.strip()
    is_short = (
        stripped
        and len(stripped.split()) <= 10
        and not stripped.endswith((".", "!", "?"))
        and not METADATA_LINE_RE.search(stripped)
    )

    # A line with no recognized unit word can still clearly be an
    # ingredient if it leads with a quantity — whole-count items like
    # "3 spring onions" or "½ hispi cabbage" never get a unit word at
    # all. Treat these the same as "measured" (extends the run, resets
    # the gap budget) rather than burning limited gap tolerance on them.
    if is_short and (
        stripped[0] in _FRACTION_CHARS + "0123456789"
        or _MISREAD_FRACTION_RE.match(stripped)
    ):
        return "counted"

    if is_short:
        return "short"
    return "other"


def try_unit_density_fallback(soup: BeautifulSoup) -> Optional[list]:
    """Find the contiguous block of lines with the highest concentration
    of measurement-like lines — no 'Ingredients' heading required at all.
    Section-label lines ("Voor de vulling:") get a free pass so multiple
    ingredient sub-lists merge into one block; short no-unit lines (e.g.
    'Maldon salt, for finishing', '1 ei') can bridge small gaps too;
    bare-count items with no unit at all ('3 spring onions') count as
    real ingredient lines in their own right, not just gap-filler."""
    full_text = soup.get_text("\n", strip=True)
    lines = [l.strip() for l in full_text.split("\n") if l.strip()]
    n = len(lines)
    kinds = [_classify_line(l) for l in lines]
    STRONG_KINDS = ("measured", "counted")

    runs = []  # (start, end, score)
    i = 0
    while i < n:
        if kinds[i] not in STRONG_KINDS:
            i += 1
            continue
        start = end = i
        gap_count = 0
        j = i
        while j + 1 < n:
            nxt = kinds[j + 1]
            if nxt in STRONG_KINDS:
                j += 1
                end = j
                gap_count = 0
            elif nxt == "header":
                # free pass: doesn't consume the gap budget
                j += 1
                end = j
            elif nxt == "short" and gap_count < MAX_CONSECUTIVE_GAP:
                j += 1
                end = j
                gap_count += 1
            else:
                break
        score = sum(1 for k in range(start, end + 1) if kinds[k] in STRONG_KINDS)
        runs.append((start, end, score))
        i = end + 1

    if not runs:
        return None

    # Keep every run that independently clears the minimum score, not
    # just the single best one — a real recipe's sub-sections (main
    # list, sauce, dressing, ...) can be separated by a stretch of
    # plain-text lines wide enough to break one contiguous run even
    # though each section is clearly real ingredients on its own.
    # Silently dropping a whole valid section is worse than the small
    # risk of including something extra, especially since ingredients
    # can be reviewed/edited before saving.
    qualifying = [r for r in runs if r[2] >= 3]
    if not qualifying:
        return None

    result = []
    for start, end, _ in qualifying:
        # Drop section-header lines from the output — useful for
        # keeping a block contiguous but aren't ingredients themselves.
        result.extend(lines[k] for k in range(start, end + 1) if kinds[k] != "header")
    return result or None


def try_regex_fallback(soup: BeautifulSoup) -> Optional[list]:
    """Last resort: find the word 'Ingredients' anywhere in the page text,
    take the text block that follows it (up to the next likely section
    heading like 'Steps'/'Instructions'/'Method'/'Directions'), and split
    it into lines that look like quantity + ingredient entries."""
    full_text = soup.get_text("\n", strip=True)
    lines = [l for l in full_text.split("\n") if l.strip()]

    start_idx = None
    for i, line in enumerate(lines):
        if is_ingredient_heading(line):
            start_idx = i + 1
            break

    if start_idx is None:
        return None

    stop_words = re.compile(
        r"^(steps?|instructions?|method|directions?|preparation|notes?)\b",
        re.IGNORECASE,
    )

    block = []
    for line in lines[start_idx:]:
        if stop_words.match(line.strip()):
            break
        block.append(line)
        if len(block) > 40:  # safety cap
            break

    # Keep lines that look like ingredient entries: start with a number/quantity,
    # or are short (<12 words) and don't look like prose sentences.
    ingredients = []
    for line in block:
        clean = line.strip("-•* \t")
        if not clean:
            continue
        if QUANTITY_PATTERN.match(clean):
            ingredients.append(clean)
        elif len(clean.split()) <= 8 and not clean.endswith("."):
            # short, non-sentence lines are often ingredients even without
            # an explicit quantity prefix ("Coconut flakes", "Sweetener to taste")
            ingredients.append(clean)

    return ingredients or None


def try_extract_title(soup: BeautifulSoup) -> Optional[str]:
    """Best-effort recipe title: JSON-LD Recipe 'name' first (most
    reliable when present), then the og:title meta tag, then the page's
    <title> element."""
    for tag in soup.find_all("script", type="application/ld+json"):
        if not tag.string:
            continue
        try:
            data = json.loads(tag.string)
        except json.JSONDecodeError:
            continue
        candidates = data if isinstance(data, list) else data.get("@graph", [data])
        for item in candidates:
            if not isinstance(item, dict):
                continue
            item_type = item.get("@type")
            types = item_type if isinstance(item_type, list) else [item_type]
            if "Recipe" in types and item.get("name"):
                return item["name"].strip()

    og_title = soup.find("meta", property="og:title")
    if og_title and og_title.get("content"):
        return og_title["content"].strip()

    if soup.title and soup.title.string:
        return soup.title.string.strip()

    return None


def preprocess_for_ocr(pil_image):
    """Light preprocessing to help Tesseract read real camera photos,
    not just clean screenshots: grayscale, a contrast stretch, and a
    modest upscale for smaller images (more pixels to work with helps
    on lower-resolution or slightly-blurry phone photos). Deliberately
    conservative — aggressive thresholding/binarization can sometimes
    hurt accuracy more than it helps, so this stays light-touch rather
    than trying to force everything to pure black-and-white."""
    from PIL import ImageOps
    from PIL import Image as PILImage

    image = pil_image.convert("L")  # grayscale
    image = ImageOps.autocontrast(image, cutoff=1)

    min_dimension = 1500
    if max(image.size) < min_dimension:
        scale = min_dimension / max(image.size)
        new_size = (round(image.width * scale), round(image.height * scale))
        image = image.resize(new_size, PILImage.LANCZOS)

    return image


# Parenthetical unit conversions to non-metric units (oz, cup/cups,
# inches) are redundant once a metric measurement is already given
# outside the parens — and they're also the single biggest source of
# OCR garbling we've seen ("10%0z" from a misread "10½oz"). Rather than
# trying to perfectly OCR these, just discard them outright. Other
# parentheticals (optional notes, prep instructions like "(crushed)")
# are left alone — only ones that look like a unit conversion get cut.
_PAREN_GROUP_RE = re.compile(r"\s*\([^)]*\)")
_IMPERIAL_UNIT_IN_PAREN_RE = re.compile(
    r"\b[o0]z\b|\bcups?\b|\d[\s-]*in(?:ch(?:es)?)?\b|\d[o0][z2]\b",
    re.IGNORECASE,
)


def strip_redundant_unit_parens(line: str) -> str:
    def _maybe_strip(match):
        return "" if _IMPERIAL_UNIT_IN_PAREN_RE.search(match.group(0)) else match.group(0)

    cleaned = _PAREN_GROUP_RE.sub(_maybe_strip, line)
    return re.sub(r"\s{2,}", " ", cleaned).strip(" ,")


def clean_ingredients_list(ingredients: list) -> list:
    cleaned = [strip_redundant_unit_parens(i) for i in ingredients]
    return [i for i in cleaned if i]


def extract_ingredients_from_image(image) -> dict:
    """OCR an image (screenshot or a book photo) and run the extracted
    text through the same heading/regex/unit-density fallback functions
    used for Instagram captions. `image` can be a file path, raw bytes,
    or a PIL Image — whatever's convenient for the caller."""
    import io
    import html as html_module

    import pytesseract
    from PIL import Image as PILImage

    if isinstance(image, (bytes, bytearray)):
        pil_image = PILImage.open(io.BytesIO(image))
    elif isinstance(image, PILImage.Image):
        pil_image = image
    else:
        pil_image = PILImage.open(image)  # assume a path

    pil_image = preprocess_for_ocr(pil_image)
    text = pytesseract.image_to_string(pil_image)

    escaped = html_module.escape(text)
    soup = BeautifulSoup(f"<html><body><pre>{escaped}</pre></body></html>", "html.parser")

    title = None
    stripped = text.strip()
    if stripped:
        title = stripped.splitlines()[0].strip()[:80]

    ingredients = try_heading_list(soup)
    if ingredients:
        ingredients = clean_ingredients_list(ingredients)
        return {"title": title, "method": "photo-heading-list", "ingredients": ingredients}

    ingredients = try_regex_fallback(soup)
    if ingredients:
        ingredients = clean_ingredients_list(ingredients)
        return {"title": title, "method": "photo-regex-fallback", "ingredients": ingredients}

    ingredients = try_unit_density_fallback(soup)
    if ingredients:
        ingredients = clean_ingredients_list(ingredients)
        return {"title": title, "method": "photo-unit-density-fallback", "ingredients": ingredients}

    return {"title": title, "method": "photo-none", "ingredients": []}


def extract_ingredients(url: str) -> dict:
    soup = fetch_soup(url)
    title = try_extract_title(soup)

    ingredients = try_json_ld(soup)
    if ingredients:
        ingredients = clean_ingredients_list(ingredients)
        return {"url": url, "title": title, "method": "json-ld", "ingredients": ingredients}

    ingredients = try_heading_list(soup)
    if ingredients:
        ingredients = clean_ingredients_list(ingredients)
        return {"url": url, "title": title, "method": "heading-list", "ingredients": ingredients}

    ingredients = try_regex_fallback(soup)
    if ingredients:
        ingredients = clean_ingredients_list(ingredients)
        return {"url": url, "title": title, "method": "regex-fallback", "ingredients": ingredients}

    ingredients = try_unit_density_fallback(soup)
    if ingredients:
        ingredients = clean_ingredients_list(ingredients)
        return {
            "url": url,
            "title": title,
            "method": "unit-density-fallback",
            "ingredients": ingredients,
        }

    return {"url": url, "title": title, "method": "none", "ingredients": []}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python extract_ingredients.py <url>")
        sys.exit(1)

    result = extract_ingredients(sys.argv[1])
    print(json.dumps(result, indent=2, ensure_ascii=False))