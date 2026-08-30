"""
db.py

Handles the Postgres (Supabase) connection. Recipe and pantry data
live here instead of local JSON files — this module is what
recipe_manager.py and pantry.py go through instead of reading/writing
files directly.

For now this just tests the connection; the actual read/write
functions for recipes and pantry items come next.
"""

import json

import psycopg

import config


def get_connection():
    db_url = config.require("DATABASE_URL", config.DATABASE_URL)
    return psycopg.connect(db_url)


# ---------------------------------------------------------------------
# Recipes
# ---------------------------------------------------------------------

_RECIPE_COLUMNS = "url, title, method, status, ingredients, error, added_at, fetched_at, source"


def _row_to_recipe_dict(row) -> dict:
    url, title, method, status, ingredients, error, added_at, fetched_at, source = row
    entry = {
        "url": url,
        "title": title,
        "status": status,
        "ingredients": ingredients or [],
        "added_at": added_at.isoformat() if added_at else None,
        "fetched_at": fetched_at.isoformat() if fetched_at else None,
    }
    if method is not None:
        entry["method"] = method
    if error is not None:
        entry["error"] = error
    if source is not None:
        entry["source"] = source
    return entry


def get_recipe(url: str):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {_RECIPE_COLUMNS} FROM recipes WHERE url = %s", (url,))
            row = cur.fetchone()
    return _row_to_recipe_dict(row) if row else None


def list_recipes() -> dict:
    """Returns a dict keyed by url, same shape the old JSON file used —
    so matching.py and the rest of recipe_manager.py don't need to change."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {_RECIPE_COLUMNS} FROM recipes ORDER BY added_at")
            rows = cur.fetchall()
    return {row[0]: _row_to_recipe_dict(row) for row in rows}


def save_recipe(entry: dict) -> None:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO recipes (url, title, method, status, ingredients, error, added_at, fetched_at, source)
                VALUES (%s, %s, %s, %s, %s, %s, COALESCE(%s::timestamptz, now()), %s::timestamptz, %s)
                ON CONFLICT (url) DO UPDATE SET
                    title = EXCLUDED.title,
                    method = EXCLUDED.method,
                    status = EXCLUDED.status,
                    ingredients = EXCLUDED.ingredients,
                    error = EXCLUDED.error,
                    fetched_at = EXCLUDED.fetched_at,
                    source = EXCLUDED.source
                """,
                (
                    entry["url"],
                    entry.get("title"),
                    entry.get("method"),
                    entry["status"],
                    json.dumps(entry.get("ingredients", [])),
                    entry.get("error"),
                    entry.get("added_at"),
                    entry.get("fetched_at"),
                    entry.get("source"),
                ),
            )
        conn.commit()


def delete_recipe(url: str) -> bool:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM recipes WHERE url = %s", (url,))
            deleted = cur.rowcount > 0
        conn.commit()
    return deleted


# ---------------------------------------------------------------------
# Pantry
# ---------------------------------------------------------------------


def load_pantry() -> list:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT item FROM pantry ORDER BY item")
            return [row[0] for row in cur.fetchall()]


def add_items(new_items: list) -> list:
    with get_connection() as conn:
        with conn.cursor() as cur:
            for item in new_items:
                item = item.strip()
                if not item:
                    continue
                cur.execute(
                    "INSERT INTO pantry (item) VALUES (%s) ON CONFLICT (item) DO NOTHING",
                    (item,),
                )
        conn.commit()
    return load_pantry()


def remove_item(item: str) -> bool:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM pantry WHERE lower(item) = lower(%s)", (item.strip(),))
            deleted = cur.rowcount > 0
        conn.commit()
    return deleted


def clear_pantry() -> int:
    """Delete everything from the pantry. Returns how many items were removed."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM pantry")
            count = cur.rowcount
        conn.commit()
    return count


if __name__ == "__main__":
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
            print(f"Connected successfully. Test query returned: {cur.fetchone()}")

            cur.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
            )
            tables = [row[0] for row in cur.fetchall()]
            print(f"Tables found in public schema: {tables}")