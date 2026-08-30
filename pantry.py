"""
pantry.py

Tracks which ingredients you currently have on hand. Stored in the
Supabase "pantry" table (see db.py) rather than a local file, so it
survives Render's free tier spinning down between uses.

This is a thin wrapper around db.py — kept as its own module so the
rest of the code (recipe_manager.py, matching.py) doesn't need to
know or care that pantry data happens to live in the same database
as recipes.
"""

import db


def load_pantry() -> list:
    return db.load_pantry()


def add_items(new_items: list) -> list:
    return db.add_items(new_items)


def remove_item(item: str) -> bool:
    return db.remove_item(item)


def clear() -> int:
    return db.clear_pantry()
