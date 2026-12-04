"""Free checks that run before any AI call (token saving)."""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import date

from extract.store import _norm

# Sources whose feed already carries date / venue fields: no need to read the page.
STRUCTURED_SOURCES = {"tokyo_opendata", "doorkeeper", "connpass", "sportsentry", "peatix", "jleague", "bleague"}

_JP_DATE = re.compile(r"(\d{4})年(\d{1,2})月(\d{1,2})日")
_ISO_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def _last_date(text: str) -> date | None:
    """Latest date written in the text (e.g. こくちーず titles end with '2026年12月2日(水) …〜2026年12月25日')."""
    found = []
    for m in list(_JP_DATE.finditer(text)) + list(_ISO_DATE.finditer(text)):
        try:
            found.append(date(int(m[1]), int(m[2]), int(m[3])))
        except ValueError:
            pass
    return max(found) if found else None


def skip_reason(conn: sqlite3.Connection, cand: sqlite3.Row, today: date) -> str | None:
    raw = json.loads(cand["raw_json"] or "{}")
    end = _last_date(f"{cand['title']} {raw.get('end') or ''} {raw.get('start') or ''}")
    if end and end < today:
        return f"past: 終了日 {end} が過去（AI 不使用）"

    # Same title already published from another source -> skip.
    title = _norm(cand["title"])
    if title and len(title) >= 8:
        for row in conn.execute("SELECT title FROM events"):
            if _norm(row["title"]) and (_norm(row["title"]) in title or title in _norm(row["title"])):
                return "duplicate: 同名のイベントが登録済み（AI 不使用）"
    return None


_PREF_IN_TITLE = re.compile(r"[（(](北海道|東京都|京都府|大阪府|\S{2,3}県)[）)]")
_KANTO = {"東京都", "神奈川県", "埼玉県", "千葉県"}


def prefecture_outside(page_title: str) -> str | None:
    """'…2027年1月30日（愛知県） - こくちーずプロ' -> '愛知県' (outside the Tokyo area)."""
    m = _PREF_IN_TITLE.search(page_title or "")
    return m[1] if m and m[1] not in _KANTO else None


def online_in_title(page_title: str) -> bool:
    """こくちーず: '…2026年12月10日（オンライン・Google Meet） - こくちーずプロ'."""
    return bool(re.search(r"[（(]オンライン", page_title or ""))


def needs_page(cand: sqlite3.Row) -> bool:
    """Structured sources with a start date and a venue are classified from their fields alone."""
    if cand["source_id"] not in STRUCTURED_SOURCES:
        return True
    raw = json.loads(cand["raw_json"] or "{}")
    return not ((raw.get("start") or raw.get("date_text")) and (raw.get("venue") or raw.get("address")))
