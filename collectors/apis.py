"""API sources: Doorkeeper, connpass (v2)."""
from __future__ import annotations

import os
import re
from html import unescape
from typing import Iterable

from collectors.base import Candidate, SkipSource, register
from common import filters, http

PREFECTURES = ["tokyo", "kanagawa", "saitama", "chiba"]


def _plain(html: str, limit: int = 500) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html or ""))).strip()[:limit]


@register("doorkeeper")
def doorkeeper(source: dict) -> Iterable[Candidate]:
    # Public data works without a token; send it when configured.
    token = os.getenv(source.get("env", ""), "")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    for pref in PREFECTURES:
        for page in range(1, 9):  # 25 per page -> up to 200 per prefecture
            items = http.get(
                source["url"],
                params={"prefecture": pref, "sort": "starts_at", "page": page},
                headers=headers,
                delay=1.0,
            ).json()
            if not items:
                break
            for it in items:
                ev = it["event"]
                title = ev.get("title", "")
                if filters.excluded_title(title):
                    continue
                yield Candidate(
                    source_id=source["id"],
                    url=ev["public_url"],
                    title=title,
                    published_at=ev.get("published_at"),
                    raw={
                        "start": ev.get("starts_at"),
                        "end": ev.get("ends_at"),
                        "venue": ev.get("venue_name"),
                        "address": ev.get("address"),
                        "lat": ev.get("lat"),
                        "lng": ev.get("long"),
                        "prefecture": pref,
                        "description": _plain(ev.get("description", "")),
                        # how full it is (popularity score in scripts/trend_report.py)
                        "participants": ev.get("participants"),
                        "ticket_limit": ev.get("ticket_limit"),
                        "waitlisted": ev.get("waitlisted"),
                    },
                )


@register("connpass")
def connpass(source: dict) -> Iterable[Candidate]:
    # NOTE: written against the v2 docs' parameter names; not yet run with a real key.
    key = os.getenv(source.get("env", ""), "")
    if not key:
        raise SkipSource(f"{source['env']} が .env にない（connpass API v2 の利用申請が必要）")
    for pref in PREFECTURES:
        start = 1
        while start <= 500:
            data = http.get(
                source["url"],
                params={"prefecture": pref, "order": 2, "count": 100, "start": start},
                headers={"X-API-Key": key},
                delay=1.0,
            ).json()
            events = data.get("events", [])
            for ev in events:
                title = ev.get("title", "")
                if filters.excluded_title(title):
                    continue
                yield Candidate(
                    source_id=source["id"],
                    url=ev["url"],
                    title=title,
                    published_at=ev.get("updated_at"),
                    raw={
                        "start": ev.get("started_at"),
                        "end": ev.get("ended_at"),
                        "venue": ev.get("place"),
                        "address": ev.get("address"),
                        "lat": ev.get("lat"),
                        "lng": ev.get("lon"),
                        "prefecture": pref,
                        "description": _plain(ev.get("catch") or ev.get("description", "")),
                    },
                )
            if len(events) < 100:
                break
            start += 100
