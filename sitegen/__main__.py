"""Stage 3: build the static site from the events table.

    python -m sitegen            # -> sitegen/dist/index.html (+ static files)
"""
from __future__ import annotations

import json
import shutil
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from common.config import load_genres, load_sources
from common.db import connect, init_db

JST = timezone(timedelta(hours=9))
HERE = Path(__file__).resolve().parent
DIST = HERE / "dist"

TAG_LABELS = {
    "free": "無料", "under_3000": "3,000円以下", "over_3000": "3,000円超",
    "watch": "見る", "join": "参加する", "compete": "競う",
    "solo_ok": "ひとりでOK", "friends": "友だちと", "couple": "カップル", "kids": "子連れOK",
    "beginner": "初心者歓迎", "experienced": "経験者向け",
    "weekday_night": "平日夜", "weekend": "週末", "early_morning": "早朝",
    "indoor": "屋内", "outdoor": "屋外",
    "no_reservation": "予約不要", "reservation": "要予約", "lottery": "抽選",
}
AREA_LABELS = {"tokyo_23": "東京23区", "tokyo_tama": "東京多摩", "kanagawa": "神奈川", "saitama": "埼玉", "chiba": "千葉"}
WEEKDAYS = "月火水木金土日"


def _d(s: str | None) -> date | None:
    try:
        return date.fromisoformat(s[:10]) if s else None
    except ValueError:
        return None


def _fmt(d: date) -> str:
    return f"{d.month}/{d.day}({WEEKDAYS[d.weekday()]})"


def _date_label(start: date, end: date, today: date) -> str:
    if start <= today <= end and start != end:
        return f"開催中〜{_fmt(end)}"
    if start == end:
        return _fmt(start)
    return f"{_fmt(start)}〜{_fmt(end)}"


def load_events(today: date) -> list[dict]:
    genres = load_genres()
    cat_label = {c["id"]: c["label"] for c in genres["categories"]}
    sub_label = {s["id"]: s["label"] for c in genres["categories"] for s in c["subcategories"]}
    src_name = {s["id"]: s["name"] for s in load_sources(enabled_only=False)}

    events = []
    with connect() as conn:
        for r in conn.execute("SELECT * FROM events"):
            start = _d(r["start_date"])
            if not start:
                continue
            end = _d(r["end_date"]) or start
            if end < today:
                continue
            tags = json.loads(r["tags"] or "[]")
            # weekend flag from the dates themselves (covers multi-day events)
            span = [start + timedelta(days=i) for i in range(min((end - start).days, 6) + 1)]
            has_weekend = any(d.weekday() >= 5 for d in span)
            events.append({
                "title": r["title"],
                "start": start.isoformat(),
                "end": end.isoformat(),
                "date_label": _date_label(start, end, today),
                "ongoing": start <= today <= end,
                "time": r["time_text"] or "",
                "venue": r["venue"] or "",
                "area": r["area"] or "",
                "area_label": AREA_LABELS.get(r["area"] or "", ""),
                "price": r["price"] or "",
                "category": r["category"] or "other",
                "category_label": cat_label.get(r["category"] or "", "その他"),
                "subcategory_label": sub_label.get(r["subcategory"] or "", ""),
                "tags": [t for t in tags if t in TAG_LABELS],
                "tag_labels": [TAG_LABELS[t] for t in tags if t in TAG_LABELS],
                "weekend": has_weekend,
                "free": "free" in tags or (r["price"] or "").strip() in ("0", "無料"),
                "url": r["official_url"].split("#", 1)[0],  # open-data rows: link the dataset page
                "verified": bool(r["verified"]),
                "summary": r["summary"] or "",
                "source": src_name.get(r["source_id"], r["source_id"]),
                "fetched": (r["fetched_at"] or "")[:10],
            })
    # Nearest first (ongoing ones count as today); on the same day, short events before long-running ones.
    def key(e: dict):
        start, end = date.fromisoformat(e["start"]), date.fromisoformat(e["end"])
        return (max(start, today), (end - start).days > 14, e["start"], e["title"])

    events.sort(key=key)
    return _group_series(events)


def _group_series(events: list[dict]) -> list[dict]:
    """Same title at the same venue on several dates (weekly meetups etc.) -> one card listing the dates."""
    groups: dict[tuple, dict] = {}
    out = []
    for e in events:  # already sorted: the first one is the next date
        k = (e["title"], e["venue"])
        if k in groups:
            g = groups[k]
            g["ranges"].append(f"{e['start']}~{e['end']}")
            g["more_dates"] += 1
            continue
        e["ranges"] = [f"{e['start']}~{e['end']}"]
        e["more_dates"] = 0
        groups[k] = e
        out.append(e)
    for e in out:
        if e["more_dates"]:
            e["date_label"] += f" ほか{e['more_dates']}日程"
    return out


ICONS = HERE / "static" / "icons"  # Lucide (ISC license, see static/icons/LICENSE)
CATEGORY_ICONS = {"sports": "dumbbell", "gourmet": "utensils", "art": "palette",
                  "experience": "scissors", "unique": "telescope", "other": "circle-dot"}


def _icon_sprite() -> str:
    """Inline every icon once as <symbol id="i-name">; cards reference them with <use>."""
    import re
    symbols = []
    for f in sorted(ICONS.glob("*.svg")):
        body = re.search(r"<svg[^>]*>(.*)</svg>", f.read_text(encoding="utf-8"), re.S)[1]
        body = re.sub(r">\s+<", "><", body.strip())
        symbols.append(f'<symbol id="i-{f.stem}" viewBox="0 0 24 24">{body}</symbol>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" style="display:none" fill="none" stroke="currentColor" '
            'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' + "".join(symbols) + "</svg>")


def build() -> Path:
    init_db()
    today = datetime.now(JST).date()
    events = load_events(today)
    genres = load_genres()
    categories = [{"id": c["id"], "label": c["label"],
                   "count": sum(e["category"] == c["id"] for e in events)} for c in genres["categories"]]
    other = sum(e["category"] == "other" for e in events)
    if other:
        categories.append({"id": "other", "label": "その他", "count": other})

    env = Environment(loader=FileSystemLoader(HERE / "templates"), autoescape=select_autoescape(["html"]))
    html = env.get_template("index.html.j2").render(
        events=events,
        categories=categories,
        areas=[{"id": k, "label": v, "count": sum(e["area"] == k for e in events)} for k, v in AREA_LABELS.items()],
        today=today,
        today_label=_fmt(today),
        built_at=datetime.now(JST).strftime("%Y-%m-%d %H:%M"),
        sources=sorted({e["source"] for e in events}),
        icon_sprite=_icon_sprite(),
        cat_icons=CATEGORY_ICONS,
    )
    if DIST.exists():
        shutil.rmtree(DIST)
    shutil.copytree(HERE / "static", DIST / "static")
    (DIST / "index.html").write_text(html, encoding="utf-8")
    print(f"{len(events)}件のイベントで生成しました: {DIST / 'index.html'}")
    return DIST


if __name__ == "__main__":
    build()
    sys.exit(0)
