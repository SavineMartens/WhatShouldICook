# recipe-matcher

Extracts ingredient lists from recipe URLs you give it, and caches the
results locally so you only ever scrape a given recipe once.

## Setup

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
```

That's it — no accounts, no API keys, nothing to register. Copy
`.env.example` to `.env` only once this project actually needs a
secret (it doesn't yet).

## Usage

```bash
python recipe_manager.py add "https://www.greatbritishchefs.com/recipes/confit-fennel-saffron-recipe"
python recipe_manager.py add "<url1>" "<url2>" "<url3>"   # add several at once

python recipe_manager.py list                              # see everything saved
python recipe_manager.py show "<url>"                      # full detail for one recipe
python recipe_manager.py remove "<url>"                    # drop one from the db

python recipe_manager.py add "<url>" --force                # re-extract, ignoring the cache
```

Results are cached in `data/recipe_db.json`, keyed by URL, with the
title, ingredient list, extraction method used, and status
(`ok` / `no_ingredients_found` / `error`). Re-adding a URL that's
already cached with `status: "ok"` is a no-op unless you pass `--force`.

## Keeping secrets out of git

Everything that's either a secret or personal data lives in two
gitignored places, so nothing needs special handling when you add new
scripts:

- **`.env`** — any future API keys or secrets. Loaded by `config.py`
  via `python-dotenv`. `.env.example` is the only version that's
  committed — it documents which variables are needed without
  containing real values.
- **`data/`** — anything generated or personal: right now just
  `recipe_db.json`, your saved recipes. The folder itself stays in
  git (via `data/.gitkeep`) but its contents never do.

**For any new script:** `import config` and use `config.DATA_DIR`,
`config.RECIPE_DB_FILE`, etc., rather than reading `os.environ` or
hardcoding paths directly. If you add something that needs a secret
(e.g. a nutrition-lookup API), add it to `.env.example` (with a
placeholder value) and `config.py` at the same time you add it to
your own `.env`, so the pattern stays consistent.
