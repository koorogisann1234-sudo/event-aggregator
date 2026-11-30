"""東京都オープンデータカタログ: municipal "イベント一覧" CSV datasets (CKAN API).

Column names differ by municipality (自治体標準オープンデータセット, 東京都標準, or custom),
so each field is looked up through a list of aliases.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import sys
from datetime import date, datetime, timedelta, timezone
from typing import Iterable

from collectors.base import Candidate, register
from common import filters, http

CKAN_SEARCH = "https://catalog.data.metro.tokyo.lg.jp/api/3/action/package_search"
QUERIES = ["イベント一覧", "イベント情報"]
MAX_DATASET_AGE_DAYS = 365        # ignore datasets not updated for a year
UNDATED_ROW_MAX_AGE_DAYS = 60     # rows without a parseable date: keep only from fresh datasets
JST = timezone(timedelta(hours=9))

TITLE_MUST = re.compile(r"イベント.*(一覧|情報)")
TITLE_SKIP = re.compile(r"会場|白書|貸出|施設|ライフイベント")

ALIASES = {
    "name": ["イベント名", "展示会名", "ページタイトル"],
    "start": ["開始日", "会期(開始)"],
    "end": ["終了日", "会期(終了)"],
    "date_text": ["開催日時", "開催日詳細", "開始日時特記事項"],
    "venue": ["場所名称", "ところ", "利用施設"],
    "address": ["所在地_連結表記", "住所"],
    "url": ["URL", "コンテンツURL", "ページURL"],
    "description": ["概要", "説明", "内容"],
    "price": ["料金(基本)", "料金（基本）", "入場料について", "費用"],
    "lat": ["緯度"],
    "lng": ["経度"],
}


def _pick(row: dict, field: str) -> str:
    for key in ALIASES[field]:
        val = (row.get(key) or "").strip()
        if val:
            return val
    return ""


def _parse_date(s: str) -> date | None:
    m = re.search(r"(\d{4})[-/年.](\d{1,2})[-/月.](\d{1,2})", s)
    if not m:
        return None
    try:
        return date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None


def _datasets() -> list[dict]:
    """Fresh CSV resources of event-list datasets, deduplicated by URL."""
    cutoff = datetime.now(JST) - timedelta(days=MAX_DATASET_AGE_DAYS)
    found: dict[str, dict] = {}
    for q in QUERIES:
        res = http.get(CKAN_SEARCH, params={"q": q, "rows": 200}, delay=1.0).json()["result"]
        for pkg in res["results"]:
            title = pkg.get("title", "")
            if not TITLE_MUST.search(title) or TITLE_SKIP.search(title):
                continue
            modified = datetime.fromisoformat(pkg["metadata_modified"][:19]).replace(tzinfo=JST)
            if modified < cutoff:
                continue
            org = (pkg.get("organization") or {}).get("title", "")
            for r in pkg.get("resources", []):
                if (r.get("format") or "").upper() == "CSV" and r.get("url"):
                    found[r["url"]] = {"url": r["url"], "org": org, "title": title, "modified": modified}
    return list(found.values())


@register("tokyo_opendata")
def tokyo_opendata(source: dict) -> Iterable[Candidate]:
    today = datetime.now(JST).date()
    include = set(source.get("include_orgs") or [])
    for ds in _datasets():
        if include and ds["org"] not in include:
            continue  # municipal event lists = administrative events, out of scope
        try:
            text = http.decode(http.get(ds["url"]).content)
            rows = list(csv.DictReader(io.StringIO(text, newline="")))
        except Exception as e:  # one broken file must not stop the rest
            print(f"  ! {ds['org']} {ds['url']}: {type(e).__name__}: {str(e)[:80]}", file=sys.stderr)
            continue
        dataset_fresh = (datetime.now(JST) - ds["modified"]).days <= UNDATED_ROW_MAX_AGE_DAYS

        for row in rows:
            name = _pick(row, "name")
            if not name or filters.excluded_title(name):
                continue
            # Big Sight lists trade shows too; keep only those open to the public (一般).
            audience = (row.get("来場対象者") or "").strip()
            if audience and "一般" not in audience:
                continue
            start = _parse_date(_pick(row, "start")) or _parse_date(_pick(row, "date_text"))
            end = _parse_date(_pick(row, "end")) or start
            if end is None:
                if not dataset_fresh:
                    continue
            elif end < today:
                continue

            url = _pick(row, "url")
            if not url.startswith("http"):
                key = hashlib.sha1(f"{name}|{start}".encode()).hexdigest()[:12]
                url = f"{ds['url']}#{key}"

            venue = _pick(row, "venue")
            if ds["org"] == "東京ビッグサイト" and venue:
                venue = f"東京ビッグサイト {venue}"

            yield Candidate(
                source_id=source["id"],
                url=url,
                title=name,
                published_at=start.isoformat() if start else None,
                raw={
                    "org": ds["org"],
                    "dataset": ds["url"],
                    "start": start.isoformat() if start else None,
                    "end": end.isoformat() if end else None,
                    "date_text": _pick(row, "date_text"),
                    "venue": venue,
                    "address": _pick(row, "address"),
                    "price": _pick(row, "price"),
                    "lat": _pick(row, "lat"),
                    "lng": _pick(row, "lng"),
                    "description": _pick(row, "description")[:500],
                },
            )
