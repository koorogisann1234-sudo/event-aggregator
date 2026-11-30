"""Collector interface and registry."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Callable, Iterable

from common.db import connect


@dataclass
class Candidate:
    source_id: str
    url: str
    title: str = ""
    published_at: str | None = None
    raw: dict = field(default_factory=dict)


class SkipSource(Exception):
    """Raised when a source cannot run (e.g. missing API key); reported as a skip, not an error."""


CollectFn = Callable[[dict], Iterable[Candidate]]
REGISTRY: dict[str, CollectFn] = {}


def register(source_id: str) -> Callable[[CollectFn], CollectFn]:
    def deco(fn: CollectFn) -> CollectFn:
        REGISTRY[source_id] = fn
        return fn
    return deco


def save_candidates(candidates: Iterable[Candidate]) -> int:
    """Insert new candidates; already-known URLs are skipped. Returns the number inserted."""
    inserted = 0
    with connect() as conn:
        for c in candidates:
            cur = conn.execute(
                "INSERT OR IGNORE INTO candidates (source_id, url, title, published_at, raw_json)"
                " VALUES (?, ?, ?, ?, ?)",
                (c.source_id, c.url, c.title, c.published_at, json.dumps(c.raw, ensure_ascii=False)),
            )
            inserted += cur.rowcount
    return inserted
