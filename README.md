# What Should I Cook?

A personal recipe manager: save recipes from links, photos, or by typing
them in, track what's currently in your pantry, and see which saved
recipes you can actually make right now.

![What Should I Cook? screenshot](docs/screenshot.png)

## What it does

- **Add recipes three ways** — paste a link (scrapes the page), upload or
  take a photo (OCR, e.g. a cookbook page or an Instagram screenshot,
  with a built-in crop/rotate tool), or type one in by hand.
- **Review before saving** — every add goes through a preview step where
  you can fix the extracted title/ingredients before anything is stored.
- **Track your pantry** as a simple list of what you currently have.
- **See what you can make** — saved recipes ranked by how many of their
  ingredients you already have, including basic English ↔ Dutch
  ingredient matching (onion/ui, chicken/kip, salmon/zalm, etc.) and
  regional synonyms (eggplant/aubergine, zucchini/courgette, ...).
- **Edit any saved recipe** afterward if the extraction wasn't perfect.
- **Duplicate detection** — adding something with a title that already
  exists asks for confirmation instead of silently creating a copy.
- Installable on your phone as an app (PWA) once deployed.

## Project layout

```
WhatShouldICook/
├── extract_ingredients.py   # scraping + OCR + ingredient parsing
├── matching.py               # pantry <-> recipe ingredient matching
├── db.py                     # Supabase (Postgres) storage
├── pantry.py                 # pantry read/write, thin wrapper over db.py
├── recipe_manager.py          # core logic + the CLI (this file's functions
│                              #   are also what api.py calls)
├── api.py                    # FastAPI backend, serves the frontend too
├── config.py                 # loads secrets from .env
├── frontend/                 # the web app (single HTML file + icons)
├── requirements.txt          # local dependencies (Python 3.8-compatible)
├── requirements-docker.txt   # deployment dependencies (modern Python)
├── Dockerfile                # used for the Render deployment
└── data/                     # local scratch space (gitignored)
```

## Setup

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
```

You'll also need [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki)
installed separately (it's a system program, not a Python package) if you
want to use the photo/screenshot features.

Copy `.env.example` to `.env` and fill in `DATABASE_URL` — a Supabase
Postgres connection string (see `db.py` for the two tables it expects:
`recipes` and `pantry`).

## Using it from the command line

Everything the web app does is also available as a CLI via
`recipe_manager.py`. This is the fastest way to add a lot of recipes at
once, or to fix something without opening the browser.

### Adding recipes

```bash
# From a URL — scrapes and saves directly (no preview step, unlike the web app)
python recipe_manager.py add "https://example.com/some-recipe"
python recipe_manager.py add "<url1>" "<url2>" "<url3>"     # several at once
python recipe_manager.py add "<url>" --force                 # re-extract, ignoring the cache

# From a photo (screenshot or a photo of a book page)
python recipe_manager.py add-photo path/to/photo.jpg --title "Recipe name" --source "Instagram screenshot"
# --title is recommended for photos — auto-detected titles from OCR are often wrong

# Typed in by hand
python recipe_manager.py add-manual --title "Grandma's Soup" -i "2 cups broth" -i "1 onion, diced" -i "1 tsp thyme" --source "Family recipe box"
# repeat -i for each ingredient
```

If a recipe with the same title already exists, you'll be asked to
confirm before it adds a duplicate (`y`/`N`), or pass `--force` to skip
the prompt.

### Viewing and managing recipes

```bash
python recipe_manager.py list                    # title, status, ingredient count for everything
python recipe_manager.py show "<url>"             # full detail for one recipe (JSON)
python recipe_manager.py remove "<url>"           # delete one
python recipe_manager.py export                  # local JSON snapshot of everything, at data/recipes_export.json
```

### Editing a recipe

```bash
python recipe_manager.py edit "<url>" --title "New name"
python recipe_manager.py edit "<url>" -i "2 cups flour" -i "1 egg"   # replaces ALL ingredients
python recipe_manager.py edit "<url>" --source "Updated source"
```

Any argument you leave out keeps its current value — this is a partial
edit, not a full replace. Fixing the ingredients on a recipe that
previously failed to extract automatically clears its error status.

### Pantry

```bash
python recipe_manager.py pantry add flour eggs butter salt
python recipe_manager.py pantry remove eggs
python recipe_manager.py pantry list
python recipe_manager.py pantry clear             # empty it out entirely
```

### Finding what you can make

```bash
python recipe_manager.py match                    # ranked by ingredient overlap
python recipe_manager.py match --top 5              # just the top 5
python recipe_manager.py match --show-missing        # also list what's missing per recipe
```

Only recipes with at least one matching ingredient are shown.

## Running the web app locally

```bash
uvicorn api:app --reload
```

Then open `http://127.0.0.1:8000/` — this serves both the API and the
frontend from the same place, so it behaves identically to the deployed
version.

## Deployment

Deployed as a single Docker service on [Render](https://render.com)
(free tier). The `Dockerfile` uses Playwright's official base image
(`mcr.microsoft.com/playwright/python`) so Chromium's system
dependencies come pre-installed, and installs `tesseract-ocr` via
`apt-get` for the photo/OCR features. Set `DATABASE_URL` as an
environment variable in Render's dashboard, same as your local `.env`.

Once deployed, open the URL on your phone and use the browser's
"Install" (or "Add to Home Screen") option — the app has a manifest and
icons set up for this already.

## Keeping secrets out of git

- **`.env`** — your actual secrets (just `DATABASE_URL` right now).
  Gitignored, never committed. `.env.example` documents what's needed
  without real values.
- **`data/`** — anything generated locally (the JSON export). Gitignored
  except for a `.gitkeep` placeholder.

For any new script: `import config` and read from there rather than
`os.environ` directly, and add new secrets to both `.env.example` and
`config.py` at the same time you add them to your own `.env`.