"""
config.py

Single place all scripts pull configuration and secrets from. Add new
settings here rather than reading os.environ directly in individual
scripts — that way there's exactly one file to check when you're
wondering "where do secrets come from" or "where does data get saved".

Recipe and pantry data now live in a Supabase Postgres database rather
than local JSON files (local files don't survive free-tier hosting —
see db.py), so DATABASE_URL is a required secret, read from .env via
python-dotenv. .env is gitignored and never committed — .env.example
documents the variable without a real value.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # reads .env in the project root, if present; no-op otherwise

BASE_DIR = Path(__file__).resolve().parent

DATABASE_URL = os.environ.get("DATABASE_URL", "")


def require(name: str, value: str) -> str:
    """Fail loudly and clearly if a required secret wasn't set, instead
    of letting a blank value cause a confusing error three calls later."""
    if not value:
        raise RuntimeError(
            f"{name} is not set. Copy .env.example to .env and fill it in."
        )
    return value

