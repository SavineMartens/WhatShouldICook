"""
api.py

Small HTTP API wrapping the existing pantry / recipe_manager / db
logic, so a future frontend (a web page or Android app) can call it
instead of using the command line.

Run locally with:
    uvicorn api:app --reload

Then open http://127.0.0.1:8000/docs — FastAPI generates an
interactive page there where you can try each endpoint without
needing any frontend built yet.

Starting with just the pantry endpoints (matches the "chips with an X"
UI): list, add, remove one, clear all. Recipe endpoints come next.
"""

import sys
import asyncio

# Windows-only fix: asyncio's default event loop on Windows doesn't
# support launching subprocesses, which is exactly what Playwright
# needs to do to start a browser. Without this, Playwright fails with
# a bare "NotImplementedError" (no message) the moment it's called
# from inside a uvicorn request handler — this must run before uvicorn
# creates its own event loop, so it needs to stay at module import time.
if sys.platform.startswith("win"):
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from typing import List, Optional

from fastapi import FastAPI, HTTPException, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import db
import pantry
from matching import match_recipes
from recipe_manager import (
    add_recipe,
    add_manual_recipe,
    add_photo_recipe,
    edit_recipe,
    preview_recipe,
    preview_photo_recipe,
    save_recipe_result,
    DuplicateRecipeError,
)

app = FastAPI(title="recipe-matcher API")

# This is a single-user personal tool, not a public service, so a
# permissive CORS policy is fine here — it just lets the frontend
# page (opened as a local file, or served from a different origin
# than the API) make requests to these endpoints at all.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class PantryItemsIn(BaseModel):
    items: List[str]


class RecipeUrlIn(BaseModel):
    url: str


class ManualRecipeIn(BaseModel):
    title: str
    ingredients: List[str]
    source: Optional[str] = None
    force: bool = False


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/pantry")
def get_pantry():
    return {"items": pantry.load_pantry()}


@app.post("/pantry")
def add_pantry_items(payload: PantryItemsIn):
    items = pantry.add_items(payload.items)
    return {"items": items}


@app.delete("/pantry/{item}")
def remove_pantry_item(item: str):
    removed = pantry.remove_item(item)
    if not removed:
        raise HTTPException(status_code=404, detail=f"'{item}' not found in pantry")
    return {"removed": item}


@app.delete("/pantry")
def clear_pantry():
    count = pantry.clear()
    return {"cleared": count}


@app.get("/recipes")
def get_recipes():
    return {"recipes": list(db.list_recipes().values())}


@app.post("/recipes")
def add_recipe_endpoint(payload: RecipeUrlIn):
    add_recipe(payload.url)  # writes straight to the db; may take a few seconds
    entry = db.get_recipe(payload.url)
    if entry is None:
        raise HTTPException(status_code=500, detail="Recipe was not saved — check server logs")
    return entry


def _duplicate_response(exc: DuplicateRecipeError) -> HTTPException:
    existing = exc.existing_entry
    return HTTPException(
        status_code=409,
        detail=(
            f"A recipe called \"{existing.get('title')}\" already exists "
            f"({len(existing.get('ingredients', []))} ingredients)."
        ),
    )


@app.post("/recipes/manual")
def add_manual_recipe_endpoint(payload: ManualRecipeIn):
    if not payload.ingredients:
        raise HTTPException(status_code=422, detail="At least one ingredient is required")
    try:
        return add_manual_recipe(payload.title, payload.ingredients, payload.source, force=payload.force)
    except DuplicateRecipeError as exc:
        raise _duplicate_response(exc)


@app.post("/recipes/photo")
async def add_photo_recipe_endpoint(
    file: UploadFile = File(...),
    title: Optional[str] = Form(None),
    source: Optional[str] = Form(None),
    force: bool = Form(False),
):
    image_bytes = await file.read()
    try:
        return add_photo_recipe(image_bytes, source=source, title_override=title, force=force)
    except DuplicateRecipeError as exc:
        raise _duplicate_response(exc)
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Could not read that image: {type(exc).__name__}: {exc}"
        )


@app.delete("/recipes")
def delete_recipe_endpoint(payload: RecipeUrlIn):
    removed = db.delete_recipe(payload.url)
    if not removed:
        raise HTTPException(status_code=404, detail=f"'{payload.url}' not found")
    return {"removed": payload.url}


class RecipeEditIn(BaseModel):
    url: str
    title: Optional[str] = None
    ingredients: Optional[List[str]] = None
    source: Optional[str] = None


@app.put("/recipes")
def edit_recipe_endpoint(payload: RecipeEditIn):
    try:
        return edit_recipe(
            payload.url, title=payload.title, ingredients=payload.ingredients, source=payload.source
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/recipes/preview")
def preview_recipe_endpoint(payload: RecipeUrlIn):
    try:
        return preview_recipe(payload.url)
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Could not read that recipe: {type(exc).__name__}: {exc}"
        )


@app.post("/recipes/photo/preview")
async def preview_photo_recipe_endpoint(
    file: UploadFile = File(...),
    title: Optional[str] = Form(None),
):
    image_bytes = await file.read()
    try:
        return preview_photo_recipe(image_bytes, title_override=title)
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Could not read that image: {type(exc).__name__}: {exc}"
        )


class RecipeConfirmIn(BaseModel):
    url: str
    title: str
    ingredients: List[str]
    source: Optional[str] = None
    method: Optional[str] = None
    force: bool = False


@app.post("/recipes/confirm")
def confirm_recipe_endpoint(payload: RecipeConfirmIn):
    if not payload.ingredients:
        raise HTTPException(status_code=422, detail="At least one ingredient is required")
    try:
        return save_recipe_result(
            payload.url,
            payload.title,
            payload.ingredients,
            source=payload.source,
            method=payload.method,
            force=payload.force,
        )
    except DuplicateRecipeError as exc:
        raise _duplicate_response(exc)


@app.get("/match")
def get_matches(top: Optional[int] = None):
    pantry_items = pantry.load_pantry()
    if not pantry_items:
        return {"results": []}

    recipes = db.list_recipes()
    results = match_recipes(pantry_items, recipes)
    results = [r for r in results if r["matched_count"] > 0]
    if top:
        results = results[:top]
    return {"results": results}


# Serves the frontend page itself. Mounted last (and at "/") so it acts
# as a fallback — the API routes above are matched first since they're
# registered earlier; anything else falls through to this static site,
# with html=True making "/" resolve to frontend/index.html. This means
# the same URL serves both the page and the API it talks to, locally
# and once deployed — no separate frontend hosting needed.
app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")