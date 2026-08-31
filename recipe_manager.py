"""
recipe_manager.py

Manually add recipe URLs, extract their ingredients (via
extract_ingredients.py), and store everything in the Supabase
database (see db.py) instead of local files — so data survives
Render's free tier spinning down.

USAGE:
    python recipe_manager.py add <url> [<url2> ...]
    python recipe_manager.py add <url> --force   # re-extract even if already cached
    python recipe_manager.py add-manual --title "..." -i "2 cups flour" -i "1 egg" --source "Grandma's cookbook, p.42"
    python recipe_manager.py add-photo path\to\screenshot.png --source "Instagram screenshot"
    python recipe_manager.py export                 # local JSON snapshot of everything, at data/recipes_export.json
    python recipe_manager.py edit <url> --title "New name"
    python recipe_manager.py edit <url> -i "2 cups flour" -i "1 egg"   # replaces ALL ingredients
    python recipe_manager.py list
    python recipe_manager.py show <url>
    python recipe_manager.py remove <url>

    python recipe_manager.py pantry add <item> [<item2> ...]
    python recipe_manager.py pantry remove <item>
    python recipe_manager.py pantry list

    python recipe_manager.py match                  # rank all recipes by pantry overlap
    python recipe_manager.py match --top 5           # just the top 5
    python recipe_manager.py match --show-missing     # also list what's missing per recipe
"""

import argparse
import json
import sys
import uuid
from datetime import datetime, timezone

import db
import pantry
from matching import match_recipes
from extract_ingredients import extract_ingredients


def add_recipe(url: str, force: bool = False) -> None:
    existing = db.get_recipe(url)
    if not force and existing and existing.get("status") == "ok":
        print(f"Already have this one — skipping ({url})")
        return

    added_at = existing["added_at"] if existing else datetime.now(timezone.utc).isoformat()

    print(f"Extracting: {url}")
    try:
        result = extract_ingredients(url)
        entry = {
            "url": url,
            "title": result.get("title") or url,
            "method": result["method"],
            "ingredients": result["ingredients"],
            "status": "ok" if result["ingredients"] else "no_ingredients_found",
            "added_at": added_at,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
        }
        print(f"  -> {entry['title']}: {len(entry['ingredients'])} ingredients ({entry['method']})")
    except Exception as exc:
        entry = {
            "url": url,
            "status": "error",
            "error": str(exc),
            "added_at": added_at,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
        }
        print(f"  failed: {exc}", file=sys.stderr)

    db.save_recipe(entry)


class DuplicateRecipeError(Exception):
    """Raised when a manual or photo recipe's title matches an existing
    one (case-insensitive) and force wasn't set. Carries the existing
    entry so callers can show what it collided with."""

    def __init__(self, existing_entry: dict):
        self.existing_entry = existing_entry
        super().__init__(f"A recipe called '{existing_entry.get('title')}' already exists")


def find_duplicate_recipe(title: str):
    """Case-insensitive exact-title match against existing recipes.
    Only meaningful for manual/photo entries — scraped recipes already
    have a natural dedup key (the URL itself)."""
    normalized = (title or "").strip().lower()
    if not normalized:
        return None
    for entry in db.list_recipes().values():
        if (entry.get("title") or "").strip().lower() == normalized:
            return entry
    return None


def add_manual_recipe(title: str, ingredients: list, source: str = None, force: bool = False) -> dict:
    """Save a recipe you type in yourself — no URL, no scraping. Used for
    anything that isn't a link: a book, something copied by hand, or a
    photo. Storage-wise this is identical to a scraped recipe, just with
    a generated placeholder id instead of a real URL."""
    if not force:
        duplicate = find_duplicate_recipe(title)
        if duplicate:
            raise DuplicateRecipeError(duplicate)

    manual_id = f"manual:{uuid.uuid4()}"
    now = datetime.now(timezone.utc).isoformat()
    entry = {
        "url": manual_id,
        "title": title,
        "method": "manual",
        "status": "ok",
        "ingredients": [i.strip() for i in ingredients if i.strip()],
        "source": source,
        "added_at": now,
        "fetched_at": now,
    }
    db.save_recipe(entry)
    return entry


def add_photo_recipe(
    image, source: str = None, title_override: str = None, force: bool = False
) -> dict:
    """Add a recipe from a photo (e.g. an Instagram screenshot) via OCR.
    `image` can be a file path (CLI usage) or raw bytes (API usage) —
    extract_ingredients_from_image handles either. Reuses the same
    manual-style storage as add_manual_recipe — there's no real URL
    here either, just a generated placeholder id — so the frontend and
    matching logic need no changes to handle this."""
    from extract_ingredients import extract_ingredients_from_image

    result = extract_ingredients_from_image(image)
    title = title_override or result.get("title") or "Recipe from photo"

    if not force:
        duplicate = find_duplicate_recipe(title)
        if duplicate:
            raise DuplicateRecipeError(duplicate)

    manual_id = f"manual:{uuid.uuid4()}"
    now = datetime.now(timezone.utc).isoformat()
    entry = {
        "url": manual_id,
        "title": title,
        "method": result["method"],
        "status": "ok" if result["ingredients"] else "no_ingredients_found",
        "ingredients": result["ingredients"],
        "source": source or "Photo",
        "added_at": now,
        "fetched_at": now,
    }
    db.save_recipe(entry)
    return entry


def edit_recipe(url: str, title: str = None, ingredients: list = None, source: str = None) -> dict:
    """Update an existing recipe's title/ingredients/source. Any
    argument left as None keeps its current value — this is a partial
    edit, not a full replace. Works for any recipe (scraped, manual, or
    photo) since it's just db.save_recipe() again on the same url."""
    existing = db.get_recipe(url)
    if existing is None:
        raise ValueError(f"No recipe found for {url}")

    entry = dict(existing)
    if title is not None:
        entry["title"] = title
    if ingredients is not None:
        entry["ingredients"] = [i.strip() for i in ingredients if i.strip()]
        entry.pop("error", None)  # fixing ingredients clears any prior error state
    if source is not None:
        entry["source"] = source

    entry["status"] = "ok" if entry.get("ingredients") else "no_ingredients_found"
    entry["fetched_at"] = datetime.now(timezone.utc).isoformat()

    db.save_recipe(entry)
    return entry


def preview_recipe(url: str) -> dict:
    """Extract a recipe's ingredients WITHOUT saving — lets the caller
    (the frontend's preview step) show it for review/editing first."""
    return extract_ingredients(url)


def preview_photo_recipe(image, title_override: str = None) -> dict:
    """Same idea as preview_recipe, but from a photo. Since there's no
    real URL for a photo-based recipe, a placeholder id is generated
    now and carried through to save_recipe_result() once confirmed —
    the frontend just passes it back unchanged, no need to invent one
    client-side."""
    from extract_ingredients import extract_ingredients_from_image

    result = extract_ingredients_from_image(image)
    if title_override:
        result["title"] = title_override
    result["url"] = f"manual:{uuid.uuid4()}"
    return result


def save_recipe_result(
    url: str,
    title: str,
    ingredients: list,
    source: str = None,
    method: str = None,
    force: bool = False,
) -> dict:
    """Persist a recipe from an already-extracted (and possibly
    user-edited) preview result. `url` is the real URL for link-based
    recipes, or the manual:<uuid> placeholder preview_photo_recipe
    generated for photo-based ones."""
    if not force:
        duplicate = find_duplicate_recipe(title)
        # Only a real conflict if it's a DIFFERENT recipe under the same
        # title — re-confirming the same url (e.g. after editing the
        # preview) isn't a duplicate, it's just saving that recipe.
        if duplicate and duplicate.get("url") != url:
            raise DuplicateRecipeError(duplicate)

    existing = db.get_recipe(url)
    now = datetime.now(timezone.utc).isoformat()
    entry = {
        "url": url,
        "title": title,
        "method": method,
        "status": "ok" if ingredients else "no_ingredients_found",
        "ingredients": [i.strip() for i in ingredients if i.strip()],
        "source": source,
        "added_at": existing["added_at"] if existing else now,
        "fetched_at": now,
    }
    db.save_recipe(entry)
    return entry


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)

    add_p = sub.add_parser("add", help="Add one or more recipe URLs")
    add_p.add_argument("urls", nargs="+")
    add_p.add_argument("--force", action="store_true", help="Re-extract even if already cached")

    add_manual_p = sub.add_parser("add-manual", help="Manually add a recipe (no URL)")
    add_manual_p.add_argument("--title", required=True)
    add_manual_p.add_argument(
        "--ingredient", "-i", action="append", required=True,
        help="Add one ingredient; repeat -i for each one",
    )
    add_manual_p.add_argument("--source", default=None, help="Book, page number, or website (optional)")
    add_manual_p.add_argument(
        "--force", action="store_true", help="Add even if a recipe with this title already exists"
    )

    add_photo_p = sub.add_parser("add-photo", help="Add a recipe from a photo/screenshot")
    add_photo_p.add_argument("image_path", help="Path to the image file")
    add_photo_p.add_argument("--source", default=None, help="Where the photo is from (optional)")
    add_photo_p.add_argument("--title", default=None, help="Override the auto-detected title (optional)")
    add_photo_p.add_argument(
        "--force", action="store_true", help="Add even if a recipe with this title already exists"
    )

    edit_p = sub.add_parser("edit", help="Edit an existing recipe's title, ingredients, or source")
    edit_p.add_argument("url")
    edit_p.add_argument("--title", default=None, help="New title (leave out to keep current)")
    edit_p.add_argument(
        "--ingredient", "-i", action="append", default=None,
        help="Replace ALL ingredients; repeat -i for each one (leave out to keep current)",
    )
    edit_p.add_argument("--source", default=None, help="New source (leave out to keep current)")

    export_p = sub.add_parser("export", help="Save a local JSON snapshot of everything in the database")
    export_p.add_argument(
        "--path", default="data/recipes_export.json",
        help="Where to save the export (default: data/recipes_export.json, gitignored)",
    )

    sub.add_parser("list", help="List all saved recipes")

    show_p = sub.add_parser("show", help="Show full details for one recipe")
    show_p.add_argument("url")

    remove_p = sub.add_parser("remove", help="Remove a recipe from the db")
    remove_p.add_argument("url")

    pantry_p = sub.add_parser("pantry", help="Manage the ingredients you currently have")
    pantry_sub = pantry_p.add_subparsers(dest="pantry_command", required=True)
    pantry_add_p = pantry_sub.add_parser("add", help="Add one or more ingredients")
    pantry_add_p.add_argument("items", nargs="+")
    pantry_remove_p = pantry_sub.add_parser("remove", help="Remove one ingredient")
    pantry_remove_p.add_argument("item")
    pantry_sub.add_parser("list", help="List everything in the pantry")
    pantry_sub.add_parser("clear", help="Remove everything from the pantry")

    match_p = sub.add_parser(
        "match", help="Rank saved recipes by how many pantry ingredients they use"
    )
    match_p.add_argument("--top", type=int, default=None, help="Only show the top N recipes")
    match_p.add_argument(
        "--show-missing", action="store_true", help="List each recipe's missing ingredients"
    )

    args = parser.parse_args()

    if args.command == "add":
        for url in args.urls:
            add_recipe(url, force=args.force)

    elif args.command == "add-manual":
        try:
            entry = add_manual_recipe(args.title, args.ingredient, args.source, force=args.force)
        except DuplicateRecipeError as exc:
            existing = exc.existing_entry
            answer = input(
                f"A recipe called '{existing['title']}' already exists "
                f"({len(existing.get('ingredients', []))} ingredients). "
                f"Add this as a separate copy anyway? [y/N]: "
            )
            if answer.strip().lower() != "y":
                print("Cancelled.")
                sys.exit(0)
            entry = add_manual_recipe(args.title, args.ingredient, args.source, force=True)
        print(f"Added: {entry['title']} ({len(entry['ingredients'])} ingredients)")

    elif args.command == "add-photo":
        try:
            entry = add_photo_recipe(
                args.image_path, source=args.source, title_override=args.title, force=args.force
            )
        except DuplicateRecipeError as exc:
            existing = exc.existing_entry
            answer = input(
                f"A recipe called '{existing['title']}' already exists "
                f"({len(existing.get('ingredients', []))} ingredients). "
                f"Add this as a separate copy anyway? [y/N]: "
            )
            if answer.strip().lower() != "y":
                print("Cancelled.")
                sys.exit(0)
            entry = add_photo_recipe(
                args.image_path, source=args.source, title_override=args.title, force=True
            )
        print(
            f"Added: {entry['title']} — {len(entry['ingredients'])} ingredients "
            f"({entry['method']}, status={entry['status']})"
        )

    elif args.command == "edit":
        try:
            entry = edit_recipe(args.url, title=args.title, ingredients=args.ingredient, source=args.source)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            sys.exit(1)
        print(f"Updated: {entry['title']} ({len(entry['ingredients'])} ingredients)")

    elif args.command == "export":
        import os

        recipes = db.list_recipes()
        os.makedirs(os.path.dirname(args.path) or ".", exist_ok=True)
        with open(args.path, "w", encoding="utf-8") as f:
            json.dump(recipes, f, indent=2, ensure_ascii=False)
        print(f"Exported {len(recipes)} recipe(s) to {args.path}")

    elif args.command == "list":
        recipes = db.list_recipes()
        if not recipes:
            print("No recipes saved yet.")
        for url, entry in recipes.items():
            title = entry.get("title", url)
            status = entry.get("status", "?")
            n_ing = len(entry.get("ingredients", []))
            print(f"[{status}] {title} — {n_ing} ingredients — {url}")

    elif args.command == "show":
        entry = db.get_recipe(args.url)
        if not entry:
            print("Not found.")
            sys.exit(1)
        print(json.dumps(entry, indent=2, ensure_ascii=False))

    elif args.command == "remove":
        if db.delete_recipe(args.url):
            print("Removed.")
        else:
            print("Not found.")

    elif args.command == "pantry":
        if args.pantry_command == "add":
            items = pantry.add_items(args.items)
            print("Pantry now has:")
            for i in items:
                print(f"  - {i}")

        elif args.pantry_command == "remove":
            if pantry.remove_item(args.item):
                print(f"Removed '{args.item}' from pantry.")
            else:
                print(f"'{args.item}' not found in pantry.")

        elif args.pantry_command == "list":
            items = pantry.load_pantry()
            if not items:
                print("Pantry is empty. Add items with: python recipe_manager.py pantry add <item>")
            for i in items:
                print(f"  - {i}")

        elif args.pantry_command == "clear":
            count = pantry.clear()
            print(f"Cleared {count} item(s) from the pantry.")

    elif args.command == "match":
        pantry_items = pantry.load_pantry()
        if not pantry_items:
            print("Pantry is empty — add ingredients first, e.g.:")
            print("  python recipe_manager.py pantry add flour eggs butter")
            sys.exit(0)

        recipes = db.list_recipes()
        results = match_recipes(pantry_items, recipes)
        results = [r for r in results if r["matched_count"] > 0]
        if not results:
            print("No recipes match anything in your pantry yet.")
            sys.exit(0)

        if args.top:
            results = results[: args.top]

        for r in results:
            print(f"{r['matched_count']}/{r['total_count']}  {r['title']}  — {r['url']}")
            if args.show_missing and r["missing"]:
                print("    missing:")
                for m in r["missing"]:
                    print(f"      - {m}")