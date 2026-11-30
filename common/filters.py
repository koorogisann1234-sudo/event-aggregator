"""Keyword prefilters loaded from config/filters.yaml."""
from __future__ import annotations

from functools import lru_cache

from common.config import load_yaml


@lru_cache(maxsize=1)
def _cfg() -> dict:
    return load_yaml("filters.yaml")


def _has_any(text: str, words: list[str]) -> bool:
    return any(w in text for w in words)


def in_area(text: str) -> bool:
    return _has_any(text, _cfg()["area_keywords"])


def looks_like_event(text: str) -> bool:
    return _has_any(text, _cfg()["event_keywords"])


def excluded_title(title: str) -> bool:
    return _has_any(title, _cfg()["exclude_title_keywords"])


def online_only(text: str) -> bool:
    """Online wording and no area wording -> treat as online-only."""
    return _has_any(text, _cfg()["online_keywords"]) and not in_area(text)
