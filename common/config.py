"""Paths and config loading."""
from __future__ import annotations

from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "events.db"

load_dotenv(ROOT / ".env")


def load_yaml(name: str) -> dict:
    with open(CONFIG_DIR / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_sources(enabled_only: bool = True) -> list[dict]:
    sources = load_yaml("sources.yaml")["sources"]
    return [s for s in sources if s.get("enabled")] if enabled_only else sources


def load_genres() -> dict:
    return load_yaml("genres.yaml")
