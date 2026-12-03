"""Stage 3: build the static site from the events table.

    python -m sitegen            # -> sitegen/dist/index.html (+ static files)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from common.config import load_genres, load_sources, load_yaml
from sitegen.holidays import HOLIDAYS, is_day_off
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
            has_weekend = any(is_day_off(d) for d in span)  # 週末 = Sat, Sun and public holidays
            if has_weekend and "weekend" not in tags:
                tags.append("weekend")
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
                # Paid: a fee is written in the price or title ("3,500円", "2000"), or it is a race on
                # スポーツエントリー (entry fee). Prices are often missing, so this is a best guess.
                "paid": "free" not in tags and (
                    bool(re.search(r"[1-9][\d,]{2,}\s*円|^[1-9][\d,]{2,}", (r["price"] or "").strip() + " " + r["title"]))
                    or r["source_id"] == "sportsentry"),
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
    """Same title on several dates (weekly meetups, a race series) -> one card listing the dates.

    Keyed on the title alone (normalised): the same ride listed with slightly different venue wording
    used to show up as three cards.
    """
    import unicodedata
    groups: dict[str, dict] = {}
    out = []
    for e in events:  # already sorted: the first one is the next date
        k = re.sub(r"\s+", "", unicodedata.normalize("NFKC", e["title"])).lower()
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


def _mix_genres(events: list[dict], today: date) -> list[dict]:
    """Within each day, take genres in turn (running, food, running, art, ...) instead of all races first.

    About 70% of events are running races, so without this the default list is wall-to-wall running.
    Long-running events (over 14 days) stay after the short ones of the same day, as before.
    """
    def day_key(e):
        start, end = date.fromisoformat(e["start"]), date.fromisoformat(e["end"])
        return (max(start, today), (end - start).days > 14)
    out, run = [], []
    def flush():
        by_cat: dict[str, list] = {}
        for e in run:
            by_cat.setdefault(e["category"], []).append(e)
        queues = list(by_cat.values())
        while queues:
            for q in queues:
                out.append(q.pop(0))
            queues = [q for q in queues if q]
    for e in events:
        if run and day_key(e) != day_key(run[0]):
            flush(); run = []
        run.append(e)
    if run:
        flush()
    return out


def _add_day_parts(events: list[dict], today: date) -> None:
    """Fields for the timetable layout: big date (md / dow), a small line under it, and the day-group heading.

    Groups follow the sort order (by max(start, today)): 今日 / 明日 / each day of the coming week / then by month.
    """
    for e in events:
        start, end = date.fromisoformat(e["start"]), date.fromisoformat(e["end"])
        eff = max(start, today)
        # Already running: the useful date is when it ends ("〜3/27"), not today.
        shown = end if start < today else eff
        e["md"] = f"〜{end.month}/{end.day}" if start < today else f"{eff.month}/{eff.day}"
        e["dow"] = WEEKDAYS[shown.weekday()]
        hm = re.search(r"(\d{1,2})[:：](\d{2})", e["time"])  # start time, shown inside day groups
        e["hm"] = f"{int(hm[1])}:{hm[2]}" if hm and start >= today else ""
        if start < today:
            e["sub"] = "開催中"
        elif end > start:
            e["sub"] = f"〜{end.month}/{end.day}"
        else:
            e["sub"] = ""
        if e["more_dates"]:
            e["sub"] = (e["sub"] + " " if e["sub"] else "") + f"ほか{e['more_dates']}日程"
        days = (eff - today).days
        if days == 0:
            e["group"], e["group_label"] = "d0", f"今日 {_fmt(today)}"
        elif days == 1:
            e["group"], e["group_label"] = "d1", f"明日 {_fmt(eff)}"
        elif days < 7:
            weekend = "（週末）" if eff.weekday() >= 5 else (f"（{HOLIDAYS[eff]}）" if eff in HOLIDAYS else "")
            e["group"], e["group_label"] = f"d{days}", f"{_fmt(eff)}{weekend}"
        else:
            e["group"], e["group_label"] = f"m{eff.year}{eff.month:02d}", f"{eff.month}月"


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


def _weekend_picks(events: list[dict], today: date, limit: int = 5) -> dict:
    """「今週末のおすすめ」: events held on the coming Sat/Sun, picked by date (no popularity data yet).

    Short events first (not month-long exhibitions), at most 2 per genre so the list is varied.
    """
    wd = today.weekday()
    sat = today - timedelta(1) if wd == 6 else today + timedelta(5 - wd)  # Sunday: this weekend's Saturday
    sun = sat + timedelta(1)
    days = [d for d in (sat, sun) if d >= today]
    picks, per_genre = [], {}
    for long_ok in (False, True):
        for e in events:
            if len(picks) >= limit:
                break
            if e in picks or per_genre.get(e["category"], 0) >= 2:
                continue
            spans = [tuple(map(date.fromisoformat, r.split("~"))) for r in e["ranges"]]
            hit = next((d for d in days for s_, e_ in spans if s_ <= d <= e_), None)
            if not hit or (not long_ok and any((e_ - s_).days > 14 for s_, e_ in spans)):
                continue
            picks.append(e)
            per_genre[e["category"]] = per_genre.get(e["category"], 0) + 1
            e["_pick_day"] = _fmt(hit)
    return {"sat": _fmt(sat), "sun": _fmt(sun),
            "items": [{"title": e["title"], "url": e["url"], "category": e["category"], "photo": e.get("photo", ""),
                       "genre": e["subcategory_label"] or e["category_label"], "day": e.pop("_pick_day")} for e in picks]}


def _assign_photos(events: list[dict]) -> None:
    """Pick a free stock photo per card from config/photos.yaml (first matching rule wins)."""
    import zlib
    try:
        conf = load_yaml("photos.yaml") or {}
    except FileNotFoundError:
        return
    rules = [(set(r.get("categories") or []), re.compile(r["words"], re.I) if r.get("words") else None, r["photos"])
             for r in conf.get("rules", [])]
    default = conf.get("default") or []
    for e in events:
        text = " ".join([e["title"], e["subcategory_label"], e["category_label"], e["summary"], e["venue"]])
        photos = default
        for cats, words, ph in rules:
            if (not cats or e["category"] in cats) and (not words or words.search(text)):
                photos = ph
                break
        # the same event always gets the same photo; different events rotate through the set
        e["photo"] = photos[zlib.crc32(e["title"].encode()) % len(photos)] if photos else ""


def _load_ads() -> dict:
    """Ad codes from config/ads.yaml. An empty slot is not shown at all."""
    try:
        ads = load_yaml("ads.yaml") or {}
    except FileNotFoundError:
        ads = {}
    return {k: (ads.get(k) or "").strip() for k in ("side_top", "side_sticky", "inline")}


# Public address of the site (GitHub Pages). Used for the share card (OGP), which needs absolute URLs.
SITE_URL = os.environ.get("SITE_URL", "https://koorogisann1234-sudo.github.io/event-aggregator/")


def build() -> Path:
    init_db()
    today = datetime.now(JST).date()
    events = _mix_genres(load_events(today), today)
    _add_day_parts(events, today)
    _assign_photos(events)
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
        build_id=datetime.now(JST).strftime("%Y%m%d%H%M"),  # cache-busts style.css / app.js after each deploy
        cat_icons=CATEGORY_ICONS,
        holidays=sorted(d.isoformat() for d in HOLIDAYS),  # for the period calendar
        picks=_weekend_picks(events, today),
        ads=_load_ads(),
        site_url=SITE_URL,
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
