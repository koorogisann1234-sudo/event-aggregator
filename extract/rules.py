"""Engine C: classify structured candidates with keyword rules (no AI, no cost).

Produces the same dict shape as extract.schema.EventExtraction so store.save_event can be reused.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone

from common import filters
from common.config import load_genres, load_yaml

JST = timezone(timedelta(hours=9))
RULES = load_yaml("rules.yaml")
SUB_TO_CAT = {s["id"]: c["id"] for c in load_genres()["categories"] for s in c["subcategories"]}

_PREF_AREA = {"神奈川": "kanagawa", "埼玉": "saitama", "千葉": "chiba"}
_ORG_AREA = {"東京ビッグサイト": "tokyo_23"}
_TAMA = re.compile(r"(市|町|村)")


def _to_jst_date(s: str | None) -> tuple[str | None, str | None]:
    """'2026-12-13T04:30:00.000Z' -> ('2026-12-13', '13:30'); '2026-12-05' -> ('2026-12-05', None)."""
    if not s:
        return None, None
    if "T" in s:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        dt = dt.replace(tzinfo=JST) if dt.tzinfo is None else dt.astimezone(JST)  # Peatix gives local time
        return dt.date().isoformat(), dt.strftime("%H:%M")
    return s[:10], None


def _area(raw: dict) -> str | None:
    addr = raw.get("address") or ""
    for pref, area in _PREF_AREA.items():
        if pref in addr or raw.get("prefecture") == area:
            return area
    m = re.search(r"東京都(\S+?[区市町村])", addr)
    if m:
        return "tokyo_23" if m[1].endswith("区") else "tokyo_tama"
    if raw.get("prefecture") == "tokyo":
        venue = raw.get("venue") or ""
        if re.search(r"東京都\S+区", addr) or "区" in venue:
            return "tokyo_23"
        return "tokyo_tama" if re.search(r"[市町村]", venue) else "tokyo_23"
    org = raw.get("org") or ""
    if org in _ORG_AREA:
        return _ORG_AREA[org]
    if org.endswith("区"):
        return "tokyo_23"
    if _TAMA.search(org[-1:] if org else ""):
        return "tokyo_tama"
    return None


def off_target(title: str) -> str | None:
    """Keyword in the title that puts the event outside the 20s-30s hobby audience, if any."""
    title = title or ""
    word = next((w for w in RULES["off_target_title_keywords"] if w in title), None)
    if word is None:
        return None
    hard = next((w for w in RULES.get("hard_off_target_title_keywords", []) if w in title), None)
    if hard:
        return hard
    # AI / robots stay even in a course or seminar ("AI" as a word, not inside an English word like "Taiwan")
    for k in RULES.get("keep_title_keywords", []):
        if (re.search(r"(?<![A-Za-z])AI(?![a-z])", title) if k == "AI" else k in title):
            return None
    return word


def _has_word(word: str, text: str) -> bool:
    """Latin words must stand alone: "SUP" is not in "Super" or "supported"."""
    if re.fullmatch(r"[A-Za-z][A-Za-z ]*", word):
        return bool(re.search(rf"(?<![A-Za-z]){re.escape(word)}(?![A-Za-z])", text, re.I))
    return word.lower() in text.lower()


def _subcategory(text: str) -> str | None:
    for sub, words in RULES["subcategories"].items():
        if any(_has_word(w, text) for w in words):
            return sub
    return None


def sportsentry_subcategory(title: str, sport_category: str) -> str | None:
    """Kind of a スポーツエントリー event: its title first, then the site's own category. None = just "sports"."""
    sub = _subcategory(title)
    if sub is None or SUB_TO_CAT.get(sub) != "sports":
        sub = RULES["sportsentry_categories"].get(sport_category)
    return sub


def entry_period_as_date(source_id: str, raw: dict) -> bool:
    """スポーツエントリー rows whose dates are the entry period, read by mistake when the listing shows no event date.

    They are recognisable by the venue, which holds the category name (the venue was read from the wrong line too).
    """
    return source_id == "sportsentry" and bool(raw.get("venue")) and raw["venue"] == raw.get("sport_category")


def classify(cand: dict, today: date) -> dict:
    raw = json.loads(cand.get("raw_json") or "{}")
    title = cand.get("title") or ""
    desc = raw.get("description") or ""
    text = f"{title} {desc}"

    start, start_time = _to_jst_date(raw.get("start"))
    end, end_time = _to_jst_date(raw.get("end"))
    end = end or start
    area = _area(raw)
    sub = _subcategory(title) or _subcategory(desc)  # the title says what the event is; descriptions wander
    if cand["source_id"] == "sportsentry":
        sub = sportsentry_subcategory(title, raw.get("sport_category") or "")
    if cand["source_id"] in ("jleague", "bleague"):
        sub = "watching"  # league home games
    price = (raw.get("price") or "").strip()

    tags: list[str] = []
    if price in ("0", "無料") or "無料" in text:
        tags.append("free")
    if start_time and start and date.fromisoformat(start).weekday() < 5 and start_time >= "17:00":
        tags.append("weekday_night")
    if start and date.fromisoformat(start).weekday() >= 5:
        tags.append("weekend")
    if "初心者" in text or "はじめて" in text or "入門" in text:
        tags.append("beginner")
    if cand["source_id"] in ("jleague", "bleague"):
        tags.append("watch")

    if not start or entry_period_as_date(cand["source_id"], raw):
        verdict, reason = "insufficient_info", "開催日が項目にない"
    elif end and date.fromisoformat(end) < today:
        verdict, reason = "past", f"終了日 {end} が過去"
    elif filters.online_only(f"{text} {raw.get('venue') or ''}") and not raw.get("address"):
        verdict, reason = "online_only", "会場がオンラインのみ"
    elif area is None:
        verdict, reason = "out_of_area", "首都圏の住所を確認できない"
    elif any(w in text for w in RULES["not_leisure_keywords"]):
        verdict, reason = "not_leisure", "ビジネス・行政系のキーワードを含む"
    elif off_target(title):
        verdict, reason = "off_target", f"対象層（20〜30代の趣味）の外: {off_target(title)}"
    else:
        verdict, reason = "publish", "ルールで判定"

    summary = ""
    if cand["source_id"] in RULES["summary_from_description_sources"]:
        summary = desc[:80]

    time_text = f"{start_time}-{end_time}" if start_time and end_time else (raw.get("date_text") or None)
    return {
        "verdict": verdict,
        "reason": f"[rules] {reason}",
        "title": title,
        "start_date": start,
        "end_date": end,
        "time_text": time_text,
        "venue": raw.get("venue") or None,
        "address": raw.get("address") or None,
        "price_text": price or None,
        "deadline": None,
        "official_url": None,
        "summary": summary,
        "area": area,
        "category": SUB_TO_CAT.get(sub) if sub else ("sports" if cand["source_id"] == "sportsentry" else None),
        "subcategory": sub,
        "tags": tags,
    }
