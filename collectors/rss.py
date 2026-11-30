"""RSS sources: こくちーずプロ, 東京都美術館, PR TIMES."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from time import struct_time
from typing import Iterable

import feedparser

from collectors.base import Candidate, register
from common import filters, http

TOBIKAN_LOOKBACK_DAYS = 90  # the feed holds ~600 items of history


def _fetch(url: str) -> list:
    return feedparser.parse(http.get(url).content).entries


def _iso(t: struct_time | None) -> str | None:
    return datetime(*t[:6], tzinfo=timezone.utc).isoformat() if t else None


def _text(e) -> str:
    return f"{e.get('title', '')} {e.get('summary', '')}"


@register("kokuchpro")
def kokuchpro(source: dict) -> Iterable[Candidate]:
    for e in _fetch(source["url"]):
        title, text = e.get("title", ""), _text(e)
        if filters.excluded_title(title) or filters.online_only(text):
            continue
        yield Candidate(
            source_id=source["id"],
            url=e.link,
            title=title,
            published_at=_iso(e.get("published_parsed")),
            raw={"summary": e.get("summary", "")},
        )


@register("tobikan")
def tobikan(source: dict) -> Iterable[Candidate]:
    since = datetime.now(timezone.utc) - timedelta(days=TOBIKAN_LOOKBACK_DAYS)
    for e in _fetch(source["url"]):
        if not e.get("link"):  # some notices have no page
            continue
        published = _iso(e.get("published_parsed"))
        if published and datetime.fromisoformat(published) < since:
            continue
        title = e.get("title", "")
        if filters.excluded_title(title):
            continue
        yield Candidate(
            source_id=source["id"],
            url=e.link,
            title=title,
            published_at=published,
            raw={"tags": [t.get("term") for t in e.get("tags", [])]},
        )


@register("prtimes")
def prtimes(source: dict) -> Iterable[Candidate]:
    # Discovery only: the release is second-hand; stage 2 must confirm on the official page.
    for e in _fetch(source["url"]):
        title, text = e.get("title", ""), _text(e)
        if not (filters.looks_like_event(text) and filters.in_area(text)):
            continue
        if filters.excluded_title(title) or filters.online_only(text):
            continue
        yield Candidate(
            source_id=source["id"],
            url=e.link,
            title=title,
            published_at=_iso(e.get("updated_parsed")),
            raw={"summary": e.get("summary", "")[:500], "company": e.get("dc_corp", "")},
        )
