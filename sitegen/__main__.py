"""Stage 3: build the static site from the events table.

    python -m sitegen            # -> sitegen/dist/index.html (+ static files)
"""
from __future__ import annotations

import hashlib
import json
from html import escape as html_escape
import os
import re
import shutil
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from common.config import load_genres, load_sources, load_yaml
from sitegen.holidays import HOLIDAYS, is_day_off
from common.db import connect, init_db

JST = timezone(timedelta(hours=9))
HERE = Path(__file__).resolve().parent
DIST = HERE / "dist"
MOVED = HERE / "dist-moved"  # the old address (GitHub Pages): one forwarding page per page of the new site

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


def _event_key(url: str) -> str:
    """Short name of an event in links back to this site (/?pick=a1b2c3). Made from the official URL: row ids change when an event is read again."""
    return hashlib.sha1(url.encode()).hexdigest()[:6]


# Distances of a running race, from the race page's kinds (スポーツエントリー's own labels) or its entry names
RACE_DISTANCES = [  # (label on the site, kinds on スポーツエントリー, words in an entry name)
    ("5km以下", ("5Km未満", "5Km"), r"(?<![\d.])[1-5](\.\d+)?\s*(km|ｋｍ|キロ)"),
    ("10km", ("10Km",), r"(?<![\d.])(10|10\.\d+|[6-9](\.\d+)?)\s*(km|ｋｍ|キロ)|(?<!スリー)クォーター"),
    ("ハーフ", ("ハーフマラソン・20km",), r"ハーフ|21\.0975|(?<![\d.])(1[5-9]|2[01])(\.\d+)?\s*(km|ｋｍ|キロ)"),
    ("30km", ("30Km",), r"(?<![\d.])(2[2-9]|3\d)(\.\d+)?\s*(km|ｋｍ|キロ)|スリークォーター"),
    ("フル", ("フルマラソン",), r"フル(マラソン)?|42\.195"),
    ("ウルトラ", ("ウルトラマラソン",), r"ウルトラ|(?<![\d.])([5-9]\d|1\d\d)\s*(km|ｋｍ|キロ)"),
    ("リレー・駅伝", ("駅伝・リレーマラソン",), r"リレー|駅伝"),
    ("親子", ("親子（ファミリー）",), r"親子|ファミリー"),
]
_RACE_CHILD = re.compile(r"キッズ|小学|中学|高校|中高生|親子|子ども|子供|こども|ジュニア|未就学|幼児|障が|障害|伴走")


def _race_details(today: date) -> dict[str, dict]:
    """スポーツエントリー race pages read on the Mac (race_details): distances, lowest adult fee, start, entry status."""
    out = {}
    with connect() as conn:
        try:
            rows = conn.execute("SELECT * FROM race_details").fetchall()
        except Exception:  # noqa: BLE001 - table not made yet
            return out
    for r in rows:
        items = json.loads(r["items_json"] or "[]")
        kinds = [k.lower() for k in json.loads(r["kinds"] or "[]")]
        names = " ".join(x["name"] for x in items)
        dist = [label for label, ks, words in RACE_DISTANCES
                if any(k.lower() in kinds for k in ks) or re.search(words, names, re.I)]
        # the pages are read only now and then: once the deadline has passed, entry is closed whatever the page said then
        over = bool(r["deadline"]) and r["deadline"] < today.isoformat()
        open_items = [] if over else [x for x in items if not x["closed"]]
        # fee: the cheapest adult entry that is still open (children's, family and support entries left out)
        pool = [x for x in (open_items or items) if x["fee"] is not None]
        adult = [x for x in pool if not _RACE_CHILD.search(x["name"])] or pool
        fee = min((x["fee"] for x in adult), default=None)
        starts = sorted(x["start"] for x in (open_items or items) if re.fullmatch(r"\d{1,2}:\d{2}", x["start"] or ""))
        status = "none" if not items else "closed" if not open_items else "soon" if any(x["soon"] for x in open_items) else "open"
        out[r["url"]] = {
            "dist": dist, "fee": fee,
            "fee_label": "" if fee is None else "無料" if fee == 0 else f"{fee:,}円" + ("〜" if len({x['fee'] for x in adult}) > 1 else ""),
            "start": starts[0] if starts else "", "status": status, "deadline": r["deadline"] or "",
            "items": len(items), "fetched": r["fetched_at"][:10],
        }
    return out


def load_events(today: date) -> list[dict]:
    genres = load_genres()
    cat_label = {c["id"]: c["label"] for c in genres["categories"]}
    sub_label = {s["id"]: s["label"] for c in genres["categories"] for s in c["subcategories"]}
    src_name = {s["id"]: s["name"] for s in load_sources(enabled_only=False)}

    races = _race_details(today)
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
                "key": _event_key(r["official_url"]),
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
                "subcategory": r["subcategory"] or "",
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
            race = races.get(r["official_url"])
            if race:
                e = events[-1]
                e["race"] = race
                if not e["price"] and race["fee"] is not None:
                    e["price"] = race["fee_label"]
                if not e["time"] and race["start"]:
                    e["time"] = f"{race['start']} スタート"
    # Nearest first (ongoing ones count as today); on the same day, short events before long-running ones.
    def key(e: dict):
        start, end = date.fromisoformat(e["start"]), date.fromisoformat(e["end"])
        return (max(start, today), (end - start).days > 14, e["start"], e["title"])

    events.sort(key=key)
    return _group_series(events)


_SERIES_NOISE = [
    r"【[^】]*】", r"\[[^\]]*\]", r"[（(][^）)]*[）)]",      # bracketed labels: 【日本酒会】, (12/20), （第3回）
    r"第\s*\d+\s*回", r"#\s*\d+", r"\bvol\.?\s*\d+",       # run numbers
    r"\d{4}\s*年(度)?", r"\d{1,2}\s*月\s*\d{1,2}\s*日", r"\d{1,2}/\d{1,2}", r"\d{1,2}\s*月",  # dates
    r"spring|summer|autumn|winter|春|夏|秋|冬", r"\d+",       # seasons, any other number
]


def _series_key(title: str) -> str:
    """Title with run numbers, dates and labels removed: '第59回 豊洲マンスリーマラソン' and '第60回 …' share a key.

    Falls back to the whole title when too little is left, so short names are not merged by accident.
    """
    import unicodedata
    t = unicodedata.normalize("NFKC", title).lower()
    full = re.sub(r"\s+", "", t)
    for pat in _SERIES_NOISE:
        t = re.sub(pat, "", t)
    t = re.sub(r"[\s・|｜/:：、,.!！?？~〜\-–—]+", "", t)
    return t if len(t) >= 6 else full


def _series_id(title: str, category: str, organizers: list) -> tuple[str, str | None]:
    """(series key, organiser when one of config/series.yaml)."""
    org = next((name for name, words in organizers if category == "sports" and words.search(title)), None)
    return (f"org:{org}" if org else _series_key(title)), org


def _ended_events(today: date, events: list[dict], days: int = 90) -> dict[str, list]:
    """Events that ended lately: key -> [title, genre, kind, key of the same series' next date or ""].

    Read by app.js only when someone opens an old /?pick= link, to say it is over and show the next date or similar events.
    """
    try:
        conf = load_yaml("series.yaml") or {}
    except FileNotFoundError:
        conf = {}
    organizers = [(o["name"], re.compile(o["words"], re.I)) for o in conf.get("organizers", [])]
    live = {e["series"]: e["key"] for e in events}
    out = {}
    with connect() as conn:
        for r in conn.execute("SELECT title, start_date, end_date, category, subcategory, official_url FROM events"):
            end = _d(r["end_date"]) or _d(r["start_date"])
            if end and today - timedelta(days) <= end < today:
                series = _series_id(r["title"], r["category"] or "other", organizers)[0]
                out[_event_key(r["official_url"])] = [r["title"], r["category"] or "other", r["subcategory"] or "", live.get(series, "")]
    return out


def _group_series(events: list[dict]) -> list[dict]:
    """A series (same event on several dates, or the same organiser's party with a different menu) -> one card.

    Keyed on the title with run numbers, dates and bracketed labels removed (see _series_key), so a monthly race
    or "【日本酒会】/【ワイン会】…食べ飲み放題" shows as one card with "ほか◯日程" instead of filling the list.
    """
    try:
        conf = load_yaml("series.yaml") or {}
    except FileNotFoundError:
        conf = {}
    organizers = [(o["name"], re.compile(o["words"], re.I)) for o in conf.get("organizers", [])]
    record_orgs = {o["name"] for o in conf.get("organizers", []) if o.get("record")}
    record_words = re.compile(conf["record_words"]) if conf.get("record_words") else None
    record_label = next((s["label"] for c in load_genres()["categories"] for s in c["subcategories"] if s["id"] == "record_race"), "記録会")
    groups: dict[str, dict] = {}
    out = []
    for e in events:  # already sorted: the first one is the next date
        # the same organiser's weekly races at different venues (config/series.yaml) share one card
        k, org = _series_id(e["title"], e["category"], organizers)
        if org and k not in groups:
            e["organizer_series"] = org
        # time-trial races (small, timed, held every week) are a kind of their own, apart from festival-style races
        if k not in groups and e["subcategory"] == "running" and (
                org in record_orgs or (record_words and record_words.search(e["title"]))):
            e["subcategory"], e["subcategory_label"] = "record_race", record_label
        if k in groups:
            g = groups[k]
            # a race series whose next date has closed entry: compare with the first date still taking entries
            r = e.get("race")
            if r and r["status"] in ("open", "soon") and (g.get("race") or {}).get("status") not in ("open", "soon"):
                g["race"] = {**r, "next_date": e["date_label"], "next_url": e["url"]}
            g["ranges"].append(f"{e['start']}~{e['end']}")
            g["more_dates"] += 1
            g["keys"].append(e["key"])
            continue
        e["ranges"] = [f"{e['start']}~{e['end']}"]
        e["more_dates"] = 0
        e["series"], e["keys"] = k, [e["key"]]
        groups[k] = e
        out.append(e)
    for e in out:
        if e["more_dates"]:
            e["date_label"] += f" ほか{e['more_dates']}日程"
            if e.get("organizer_series"):
                e["title"] = f"{e['organizer_series']}（次回：{e['title']}）"
    return out


def _take_turns(items: list[dict], field: str) -> list[dict]:
    """One from each group in turn (groups by first appearance), keeping the order inside a group."""
    groups: dict[str, list] = {}
    for e in items:
        groups.setdefault(e[field], []).append(e)
    out, queues = [], list(groups.values())
    while queues:
        for q in queues:
            out.append(q.pop(0))
        queues = [q for q in queues if q]
    return out


def _mix_genres(events: list[dict], today: date) -> list[dict]:
    """Within each day, take genres in turn (running, food, running, art, ...) instead of all races first,
    and inside a genre take its kinds in turn (running, cycling, walking, ...).

    About 70% of events are running races, so without this the default list is wall-to-wall running.
    Long-running events (over 14 days) stay after the short ones of the same day, as before.
    """
    def day_key(e):
        start, end = date.fromisoformat(e["start"]), date.fromisoformat(e["end"])
        return (max(start, today), (end - start).days > 14)
    out, run = [], []
    def flush():
        out.extend(_take_turns(_take_turns(run, "subcategory"), "category"))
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
            "items": [{"title": e["title"], "url": e["url"], "category": e["category"], "photo": e.get("photo", ""), "photo_credit": e.get("photo_credit"),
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
    # real photos of famous venues (Wikimedia Commons), matched on the title; they carry a credit shown on the card
    places = [(re.compile(p["words"], re.I), p) for p in conf.get("places", [])]
    for e in events:
        place = next((p for words, p in places if words.search(e["title"])), None)
        if place:
            e["photo"], e["photo_credit"] = place["photo"], place
            continue
        text = " ".join([e["title"], e["subcategory_label"], e["category_label"], e["summary"], e["venue"]])
        photos = default
        for cats, words, ph in rules:
            if (not cats or e["category"] in cats) and (not words or words.search(text)):
                photos = ph
                break
        # the same event always gets the same photo; different events rotate through the set
        e["photo"] = photos[zlib.crc32(e["title"].encode()) % len(photos)] if photos else ""


def _load_experiences() -> list[dict]:
    """Bookable-any-time experiences (config/experiences.yaml), shown as their own shelf apart from the dated list."""
    try:
        return (load_yaml("experiences.yaml") or {}).get("experiences") or []
    except FileNotFoundError:
        return []


def _experiences_for(page: dict, all_exp: list[dict]) -> list[dict]:
    """Top page: all of them. A genre page: the ones in that genre. Other pages: none (they are about dates or areas)."""
    if page["kind"] == "top":
        return all_exp
    if page["kind"] == "genre":
        return [x for x in all_exp if x.get("category") == page.get("genre")]
    return []


GUIDE_MIN = 5  # a comparison with fewer places than this is not worth a page
GUIDE_STALE_DAYS = 183  # places not checked for this long are left out of the table
GUIDE_AREAS = [("tokyo", "東京"), ("kanagawa", "神奈川"), ("saitama", "埼玉"), ("chiba", "千葉"), ("near", "近郊（1都3県の外）")]


def _guide_pages(events: list[dict], today: date) -> list[dict]:
    """Comparison guides (config/guides.yaml): one page per guide at /guide/<id>/."""
    try:
        guides = (load_yaml("guides.yaml") or {}).get("guides") or []
    except FileNotFoundError:
        return []
    out = []
    for g in guides:
        items = [x for x in g["items"] if (today - x["checked"]).days <= GUIDE_STALE_DAYS]
        if len(items) < len(g["items"]):
            print(f"ガイド「{g['name']}」: 確認から{GUIDE_STALE_DAYS}日を過ぎた{len(g['items']) - len(items)}件を外しました")
        items = [x for x in items if not x.get("until") or x["until"] >= today]  # dated events leave the table when they are over
        if not g.get("voice"):
            print(f"ガイド「{g['name']}」: 運営者のひとこと（voice）がまだありません")
        if len(items) < GUIDE_MIN:
            print(f"ガイド「{g['name']}」: {GUIDE_MIN}件に足りないので、ページを作りません")
            continue
        ids = {x["id"] for x in items}
        words = re.compile(g["event_words"])
        subs = set(g.get("event_subs") or [])
        exact = [e for e in events if words.search(e["title"])]
        near = [e for e in events if e["subcategory"] in subs and e not in exact]
        path = f"guide/{g['id']}/"
        out.append({**g, "path": path, "kind": "guide", "events": (exact + near)[:6], "items": items,
                    "areas": [(label, [x for x in items if x["area"] == a]) for a, label in GUIDE_AREAS],
                    "picks": [p for p in g.get("picks") or [] if p["item"] in ids],
                    "has_ads": any(x.get("booking") for x in items),
                    "checked": min(x["checked"] for x in items),
                    "crumbs": [("トップ", ""), (g["name"] + "を比べる", path)]})
    return out


RACE_SUBS = ("running", "record_race")
RACE_STATUS = {"open": "受付中", "soon": "締切間近", "closed": "受付終了", "none": "公式で確認"}


def _running_page(events: list[dict], today: date) -> dict | None:
    """/running/: the running races side by side (date, place, distances, fee, start, entry status).

    Fees and entry status come from the race pages on スポーツエントリー, read weekly on the Mac (race_details),
    so the page says the date they were read. Races still taking entries come first.
    """
    races = [e for e in events if e["subcategory"] in RACE_SUBS]
    if len(races) < COMBO_MIN:
        return None
    rank = {"soon": 0, "open": 0, "none": 1, "closed": 2}
    rows = sorted(races, key=lambda e: (rank[(e.get("race") or {}).get("status", "none")], e["start"], e["title"]))
    read = [e["race"] for e in races if e.get("race")]
    dists = [label for label, _, _ in RACE_DISTANCES if any(label in r["dist"] for r in read)]
    taking = [e for e in races if (e.get("race") or {}).get("status") in ("open", "soon")]
    cheap = min((e for e in taking if e["race"]["fee"]), key=lambda e: e["race"]["fee"], default=None)
    sat = today + timedelta(days=(5 - today.weekday()) % 7)
    weekend = [e for e in taking if _overlaps(e, max(sat, today), sat + timedelta(days=1))]
    facts = [f"いま申し込める大会は{len(taking)}件です（全{len(races)}件のうち）。"]
    if weekend:
        facts.append(f"今週末（{_fmt(max(sat, today))}〜）に申し込める大会は{len(weekend)}件です。")
    if cheap:
        facts.append(f"申し込める大会でいちばん参加費が安いのは「{cheap['title']}」の{cheap['race']['fee_label']}です。")
    counts = [(d, sum(d in e["race"]["dist"] for e in taking)) for d in dists]
    if any(n for _, n in counts):
        facts.append("距離別の申し込める大会数：" + "、".join(f"{d} {n}件" for d, n in counts if n) + "。")
    path = "running/"
    return {
        "path": path, "kind": "running", "events": rows, "dists": dists, "facts": facts,
        "status": RACE_STATUS,
        "checked": min((r["fetched"] for r in read), default=""),
        "title": "ランニング大会を比べる｜参加費・距離・受付状況｜東京・神奈川・埼玉・千葉｜首都圏イベントまとめ",
        "h1": "首都圏のランニング大会を比べる",
        "lead": f"東京・神奈川・埼玉・千葉で開かれるランニング大会{len(races)}件を、距離・参加費・スタート時刻・受付状況で並べました。"
                "気になる大会だけ、申込ページを開いてください。",
        "description": f"首都圏のランニング大会{len(races)}件を、参加費・距離（5km〜フル）・スタート時刻・受付中かどうかで比較。"
                       f"いま申し込める大会は{len(taking)}件。",
        "crumbs": [("トップ", ""), ("スポーツ", "genre/sports/"), ("ランニング大会を比べる", path)],
    }


def _guide_json_ld(page: dict, site_url: str) -> str:
    """schema.org data for a guide: the places in the table, and the breadcrumbs."""
    graph = [{"@type": "ItemList", "name": page["h1"], "numberOfItems": len(page["items"]), "itemListElement": [
                 {"@type": "ListItem", "position": i, "name": x["name"], "url": f"{site_url}{page['path']}#{x['id']}"} for i, x in enumerate(page["items"], 1)]},
             {"@type": "BreadcrumbList", "itemListElement": [
                 {"@type": "ListItem", "position": i, "name": name, "item": site_url + path} for i, (name, path) in enumerate(page["crumbs"], 1)]}]
    return json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False).replace("</", "<\\/")


def _season_now(today: date, ahead: int = 0) -> list[dict]:
    """Seasons in config/seasons.yaml whose months include this month (two can overlap, e.g. autumn leaves and winter lights).

    ahead=2 also takes seasons starting within the next two months: their pages go up early, so search engines
    have found them by the time people search (the top page strip still waits for the season itself).
    """
    try:
        seasons = (load_yaml("seasons.yaml") or {}).get("seasons") or []
    except FileNotFoundError:
        return []
    soon = {(today.month - 1 + k) % 12 + 1 for k in range(ahead + 1)}
    return [s for s in seasons if soon & set(s.get("months", []))]


def _season_events(season: dict, events: list[dict]) -> list[dict]:
    """Events matching any theme of the season (title or kind), each tagged with the first theme it matches."""
    out = []
    themes = [(t["name"], re.compile(t["words"])) for t in season["themes"]]
    skip = set(season.get("exclude_categories") or [])  # e.g. spring: "さくらマラソン" is a race, not cherry blossoms
    for e in events:
        if e["category"] in skip:
            continue
        text = f"{e['title']} {e['subcategory_label']}"
        name = next((n for n, rx in themes if rx.search(text)), None)
        if name:
            out.append({**e, "theme": name})
    return out


def _season_year(season: dict, today: date) -> str:
    """'2026' for a season inside one year, '2026-2027' for winter (Nov-Feb) seen from Nov/Dec, '2025-2026' from Jan/Feb."""
    months = season.get("months", [])
    if months and months[0] > months[-1]:  # wraps over the new year
        y = today.year if today.month >= months[0] else today.year - 1
        return f"{y}-{y + 1}"
    if months and today.month > months[-1]:  # already over this year: the page is for next year's (built ahead)
        return str(today.year + 1)
    return str(today.year)


def _season_strip(page: dict, pages: list[dict], events: list[dict], today: date) -> dict | None:
    """Top page: this season's themed events as a sideways strip, with a link to the season page when there is one."""
    if page["kind"] != "top":
        return None
    for s in _season_now(today):
        sub = _season_events(s, events)
        if not sub:
            continue
        target = next((p["path"] for p in pages if p.get("season") == s["id"]), "")
        names = [t["name"] for t in s["themes"] if any(e["theme"] == t["name"] for e in sub)]
        return {"label": s["label"], "names": "・".join(names), "items": sub[:12], "count": len(sub), "path": target}
    return None


def _sub_buttons(events: list[dict], exps: list[dict], genres: dict) -> dict:
    """Per genre, the kinds (subcategories) that have something on this page: shown under the genre button when it is on."""
    out = {}
    for c in genres["categories"]:
        rows = []
        for s in c["subcategories"]:
            n = sum(e["subcategory"] == s["id"] for e in events) + sum(x.get("subcategory") == s["id"] for x in exps)
            if n:
                rows.append({"id": s["id"], "label": s["label"], "count": n})
        if len(rows) >= 2:  # one kind only: nothing to choose between
            out[c["id"]] = rows
    return out


def _load_ads() -> dict:
    """Ad codes from config/ads.yaml. An empty slot is not shown at all."""
    try:
        ads = load_yaml("ads.yaml") or {}
    except FileNotFoundError:
        ads = {}
    return {k: (ads.get(k) or "").strip() for k in ("side_top", "side_sticky", "inline")}


def _site_conf() -> dict:
    """config/site.yaml: site URL, Search Console verification code, GA4 id (all public values)."""
    try:
        conf = load_yaml("site.yaml") or {}
    except FileNotFoundError:
        conf = {}
    url = os.environ.get("SITE_URL") or conf.get("site_url") or "https://koorogisann1234-sudo.github.io/event-aggregator/"
    old = (conf.get("old_site_url") or "").strip()
    return {"site_url": url if url.endswith("/") else url + "/",
            "old_site_url": old if not old or old.endswith("/") else old + "/",
            "contact_url": (conf.get("contact_url") or "").strip(),
            "gsc": (conf.get("google_site_verification") or "").strip(),
            "ga4": (conf.get("ga4_measurement_id") or "").strip()}


# Search landing pages. URL slugs for areas (ids in the data use underscores).
AREA_SLUGS = {"tokyo_23": "tokyo-23ku", "tokyo_tama": "tokyo-tama", "kanagawa": "kanagawa", "saitama": "saitama", "chiba": "chiba"}
COMBO_MIN = 5  # a genre or area x genre page is made only when it has at least this many events


def _overlaps(e: dict, first: date, last: date) -> bool:
    return any(date.fromisoformat(r.split("~")[0]) <= last and date.fromisoformat(r.split("~")[1]) >= first
               for r in e["ranges"])


def _pages(events: list[dict], genres: dict, today: date, extra_counts: dict | None = None) -> list[dict]:
    """Every page to build: the top page, then one per genre, area, area x genre, and month.

    Each page lists a subset of the events with its own title, heading, description and breadcrumbs,
    so searches like "埼玉 マラソン" or "12月 東京 イベント" have a page that matches.
    """
    cat_label = {c["id"]: c["label"] for c in genres["categories"]}
    cat_label["other"] = "その他"
    top = {"path": "", "events": events, "kind": "top", "crumbs": [],
           "title": "首都圏イベントまとめ｜20代・30代の週末の趣味さがし",
           "h1": "", "lead": "",
           "description": f"20代・30代の週末や仕事帰りの趣味さがしに。東京・神奈川・埼玉・千葉のスポーツ、グルメ、体験、アートのイベントを各サイトから集めています。{len(events)}件掲載。"}
    pages = [top]
    home = ("トップ", "")
    for cid, label in cat_label.items():
        sub = [e for e in events if e["category"] == cid]
        # any-time experiences count too: the 体験 page lists them above its dated events
        if cid == "other" or len(sub) + (extra_counts or {}).get(cid, 0) < COMBO_MIN:  # thin pages and "その他" are not worth a search page
            continue
        kinds = [k for k, _ in __import__("collections").Counter(e["subcategory_label"] for e in sub if e["subcategory_label"]).most_common(3)]
        pages.append({"path": f"genre/{cid}/", "events": sub, "kind": "genre", "genre": cid,
                      "title": f"{label}のイベント一覧｜東京・神奈川・埼玉・千葉｜首都圏イベントまとめ",
                      "h1": f"首都圏の{label}イベント",
                      "lead": f"東京・神奈川・埼玉・千葉で開かれる{label}のイベントを{len(sub)}件、日付順にまとめています。" + (f"{'、'.join(kinds)}など。" if kinds else "")
                              + (f"予約していつでも行ける体験も{(extra_counts or {})[cid]}件あります。" if (extra_counts or {}).get(cid) else ""),
                      "description": f"首都圏（東京・神奈川・埼玉・千葉）の{label}イベント{len(sub)}件を日付順に掲載。" + (f"{'、'.join(kinds)}など。" if kinds else "") + "週末や仕事帰りの予定さがしに。",
                      "crumbs": [home, (label, f"genre/{cid}/")]})
    for s in _season_now(today, ahead=2):
        sub = _season_events(s, events)
        if len(sub) < COMBO_MIN:
            continue
        names = [t["name"] for t in s["themes"] if any(e["theme"] == t["name"] for e in sub)]
        year = _season_year(s, today)
        pages.append({"path": f"season/{s['id']}/", "events": sub, "kind": "season", "season": s["id"],
                      "title": f"{'・'.join(names)} {year}｜東京・神奈川・埼玉・千葉｜首都圏イベントまとめ",
                      "h1": f"{s['label']}のおでかけ特集 {year}",
                      "lead": f"首都圏の{'・'.join(names)}を{len(sub)}件、日付順にまとめています。期間や点灯時間は各公式ページで確認してください。",
                      "description": f"東京・神奈川・埼玉・千葉の{'・'.join(names)} {year}。{len(sub)}件を開催期間つきで掲載。",
                      "crumbs": [home, (f"{s['label']}の特集", f"season/{s['id']}/")]})
    wd = today.weekday()
    sat = today - timedelta(1) if wd == 6 else today + timedelta(5 - wd)  # Sunday: this weekend's Saturday
    sun = sat + timedelta(1)
    for cond in _cond_pages(events, today, sat, sun):
        if len(cond["events"]) >= COMBO_MIN:
            pages.append({**cond, "kind": "cond", "crumbs": [home, (cond["crumb"], cond["path"])]})
    for aid, slug in AREA_SLUGS.items():
        alabel = AREA_LABELS[aid]
        sub = [e for e in events if e["area"] == aid]
        if not sub:
            continue
        pages.append({"path": f"area/{slug}/", "events": sub, "kind": "area", "area": aid,
                      "title": f"{alabel}のイベント・週末の予定｜首都圏イベントまとめ",
                      "h1": f"{alabel}のイベント",
                      "lead": f"{alabel}で開かれるスポーツ、グルメ、アート、体験などのイベントを{len(sub)}件、日付順にまとめています。",
                      "description": f"{alabel}のイベント{len(sub)}件を日付順に掲載。スポーツ、グルメ、アート、体験など、週末や仕事帰りの予定さがしに。",
                      "crumbs": [home, (alabel, f"area/{slug}/")]})
        for cid, label in cat_label.items():
            both = [e for e in sub if e["category"] == cid]
            if cid == "other" or len(both) < COMBO_MIN:
                continue
            pages.append({"path": f"area/{slug}/{cid}/", "events": both, "kind": "combo", "area": aid, "genre": cid,
                          "title": f"{alabel}の{label}イベント一覧｜首都圏イベントまとめ",
                          "h1": f"{alabel}の{label}イベント",
                          "lead": f"{alabel}で開かれる{label}のイベントを{len(both)}件、日付順にまとめています。",
                          "description": f"{alabel}の{label}イベント{len(both)}件を日付順に掲載。週末や仕事帰りの予定さがしに。",
                          "crumbs": [home, (alabel, f"area/{slug}/"), (label, f"area/{slug}/{cid}/")]})
    y, m = today.year, today.month
    for _ in range(3):  # this month and the next two
        first = date(y, m, 1)
        last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
        sub = [e for e in events if _overlaps(e, max(first, today), last)]
        if sub:
            pages.append({"path": f"month/{y}-{m:02d}/", "events": sub, "kind": "month", "first": max(first, today), "last": last,
                          "title": f"{y}年{m}月のイベント｜東京・神奈川・埼玉・千葉｜首都圏イベントまとめ",
                          "h1": f"{y}年{m}月の首都圏イベント",
                          "lead": f"{y}年{m}月に東京・神奈川・埼玉・千葉で開かれるイベントを{len(sub)}件まとめています。",
                          "description": f"{y}年{m}月に首都圏（東京・神奈川・埼玉・千葉）で開かれるイベント{len(sub)}件。スポーツ、グルメ、アート、体験など。",
                          "crumbs": [home, (f"{y}年{m}月", f"month/{y}-{m:02d}/")]})
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    for p in pages[1:]:
        _page_text(p, today)
    return pages


def _cond_pages(events: list[dict], today: date, sat: date, sun: date) -> list[dict]:
    """Pages for what people search with a purpose: this weekend, free, indoors (rain), weekday evenings.

    The address stays the same and only the list changes, so the page keeps what it has earned in search.
    """
    wk = f"{_fmt(sat)}・{_fmt(sun)}" if sat >= today else _fmt(sun)
    rows = [
        ("weekend/", "今週末", [e for e in events if _overlaps(e, max(sat, today), sun)],
         "今週末のイベント｜東京・神奈川・埼玉・千葉｜首都圏イベントまとめ", f"今週末（{wk}）の首都圏イベント",
         f"今度の週末（{wk}）に東京・神奈川・埼玉・千葉で開かれるイベントを{{n}}件まとめています。",
         f"今週末（{wk}）に首都圏で開かれるイベント{{n}}件。スポーツ、グルメ、アート、体験など、土日の予定さがしに。"),
        ("free/", "無料", [e for e in events if e["free"]],
         "無料で参加できるイベント｜東京・神奈川・埼玉・千葉｜首都圏イベントまとめ", "無料で参加できる首都圏のイベント",
         "東京・神奈川・埼玉・千葉で開かれる、参加費が無料のイベントを{n}件、日付順にまとめています。",
         "参加費無料のイベント{n}件（東京・神奈川・埼玉・千葉）。お金をかけずに週末を楽しむ予定さがしに。"),
        ("indoor/", "雨の日・屋内", [e for e in events if "indoor" in e["tags"]],
         "雨の日でも行ける屋内イベント｜東京・神奈川・埼玉・千葉｜首都圏イベントまとめ", "雨の日でも行ける首都圏の屋内イベント",
         "東京・神奈川・埼玉・千葉で、屋内で開かれるイベントを{n}件、日付順にまとめています。天気を気にせず予定を立てられます。",
         "雨の日でも楽しめる屋内イベント{n}件（東京・神奈川・埼玉・千葉）。天気が悪い週末の予定さがしに。"),
        ("night/", "平日夜", [e for e in events if "weekday_night" in e["tags"]],
         "平日の夜に行けるイベント｜東京・神奈川・埼玉・千葉｜首都圏イベントまとめ", "仕事帰りに行ける平日夜の首都圏イベント",
         "東京・神奈川・埼玉・千葉で、平日の夜（17時以降）に始まるイベントを{n}件、日付順にまとめています。",
         "仕事帰りに行ける平日夜のイベント{n}件（東京・神奈川・埼玉・千葉）。夜のワークショップ、ラン、交流会など。"),
    ]
    return [{"path": path, "cond": path.strip("/"), "crumb": crumb, "events": sub, "title": title, "h1": h1,
             "lead": lead.format(n=len(sub)), "description": desc.format(n=len(sub))}
            for path, crumb, sub, title, h1, lead, desc in rows]


def _page_text(page: dict, today: date) -> None:
    """Facts written from this page's own events, so each landing page says something no other page says.

    Google treats template pages that only swap a place or genre name as low value ("scaled content").
    The breakdowns here (main kinds, areas or genres, this weekend, free, ongoing, next date) differ page by page
    and change with the data.
    """
    from collections import Counter
    sub = page["events"]
    n = len(sub)
    wd = today.weekday()
    sat = today - timedelta(1) if wd == 6 else today + timedelta(5 - wd)
    sun = sat + timedelta(1)
    weekend = sum(_overlaps(e, max(sat, today), sun) for e in sub)
    free = sum(bool(e["free"]) for e in sub)
    ongoing = sum(bool(e["ongoing"]) for e in sub)
    if page["kind"] == "month":  # a month page talks about its own month: first dates inside it, not "now"
        first, last = page["first"], page["last"]
        starts = [date.fromisoformat(r.split("~")[0]) for e in sub for r in e["ranges"]]
        upcoming = sorted(d for d in starts if first <= d <= last and d > today)
        ongoing = sum(any(date.fromisoformat(r.split("~")[0]) < first <= date.fromisoformat(r.split("~")[1]) for r in e["ranges"]) for e in sub)
    else:
        upcoming = sorted(date.fromisoformat(e["start"]) for e in sub if date.fromisoformat(e["start"]) > today)
    kinds = Counter(e["subcategory_label"] for e in sub if e["subcategory_label"]).most_common(3)
    if page["kind"] == "area":
        spread = Counter(e["category_label"] for e in sub).most_common(3)
        spread_txt = "ジャンル別では" + "、".join(f"{k}が{v}件" for k, v in spread)
    elif page["kind"] in ("genre", "month", "season", "cond"):
        spread = Counter(e["area_label"] for e in sub if e["area_label"]).most_common(3)
        spread_txt = "エリア別では" + "、".join(f"{k}が{v}件" for k, v in spread)
    else:
        spread_txt = ""
    place = {"genre": "首都圏", "month": "首都圏", "season": "首都圏", "cond": "首都圏"}.get(page["kind"], AREA_LABELS.get(page.get("area", ""), "首都圏"))
    parts = []
    if kinds:
        parts.append("多いのは" + "、".join(f"{k}（{v}件）" for k, v in kinds) + "です。")
    if spread_txt:
        parts.append(spread_txt + "です。")
    if page["kind"] != "month" and page.get("cond") != "weekend":  # the weekend page says it in its lead already
        parts.append(f"今度の週末（{_fmt(sat)}・{_fmt(sun)}）に{place}で開かれるのは{weekend}件" +
                     (f"、無料で参加できるのは{free}件です。" if free else "です。"))
    if ongoing and page["kind"] == "month":
        when = "いまの時点で" if page["first"].day != 1 else "月の初めの時点で"  # the current month starts today, not on the 1st
        parts.append(f"{when}すでに始まっていて、期間内ならいつでも行けるものが{ongoing}件あります。")
    elif ongoing:
        parts.append(f"いま開催中で、期間内ならいつでも行けるものが{ongoing}件あります。")
    if upcoming and page["kind"] == "month":
        parts.append(f"{'これから' if page['first'].day != 1 else 'この月で'}最初に始まるのは{_fmt(upcoming[0])}のイベントです。")
    elif upcoming:
        parts.append(f"次に始まるのは{_fmt(upcoming[0])}のイベントです。")
    page["text"] = "".join(parts)
    page["facts"] = [(label, v) for label, v in
                     [("今度の週末", weekend if page.get("cond") != "weekend" else 0), ("無料", free), ("開催中", ongoing)] if v] if page["kind"] != "month" else \
                    [(label, v) for label, v in [("無料", free), ("月初めから開催中", ongoing)] if v]


def _past_month_pages(today: date, months_back: int = 3) -> list[dict]:
    """Month pages for the last few months, kept after the month ends.

    Without them, /month/2026-11/ would vanish when November ends and anyone (or Google) following an old link
    would hit a 404. They say the month is over, point to the current months, and are noindex and left out of the sitemap.
    """
    out = []
    y, m = today.year, today.month
    for _ in range(months_back):
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
        out.append({"path": f"month/{y}-{m:02d}/", "events": [], "kind": "month_past", "y": y, "m": m,
                    "title": f"{y}年{m}月のイベント（終了）｜首都圏イベントまとめ",
                    "h1": f"{y}年{m}月の首都圏イベント", "lead": "", "text": "", "facts": [],
                    "description": f"{y}年{m}月のイベントは終了しました。今月と来月の首都圏のイベントをご覧ください。",
                    "crumbs": [("トップ", ""), (f"{y}年{m}月", f"month/{y}-{m:02d}/")]})
    return out


def _browse_links(pages: list[dict]) -> dict:
    """Links to every landing page, shown near the bottom of each page (internal links for people and crawlers)."""
    return {
        "genre": [(p["h1"].replace("首都圏の", ""), p["path"], len(p["events"])) for p in pages if p["kind"] == "genre"],
        "area": [(p["h1"], p["path"], len(p["events"])) for p in pages if p["kind"] == "area"],
        "combo": [(p["h1"], p["path"], len(p["events"])) for p in pages if p["kind"] == "combo"],
        "month": [(p["h1"].replace("の首都圏イベント", ""), p["path"], len(p["events"])) for p in pages if p["kind"] == "month"],
        "season": [(p["h1"], p["path"], len(p["events"])) for p in pages if p["kind"] == "season"],
        "cond": [(p["crumb"], p["path"], len(p["events"])) for p in pages if p["kind"] == "cond"],
    }


def _json_ld(page: dict, site_url: str) -> str:
    """schema.org data: the list of events on the page, and the breadcrumbs."""
    items = []
    for i, e in enumerate(page["events"][:100], 1):
        ev = {"@type": "Event", "name": e["title"], "startDate": e["start"], "endDate": e["end"], "url": e["url"],
              "eventStatus": "https://schema.org/EventScheduled", "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
              "location": {"@type": "Place", "name": e["venue"] or e["area_label"] or "首都圏",
                           "address": {"@type": "PostalAddress", "addressRegion": e["area_label"] or "首都圏", "addressCountry": "JP"}}}
        if e["summary"]:
            ev["description"] = e["summary"]
        items.append({"@type": "ListItem", "position": i, "item": ev})
    graph = [{"@type": "ItemList", "name": page["h1"] or "首都圏イベントまとめ", "numberOfItems": len(page["events"]), "itemListElement": items}]
    if page["crumbs"]:
        graph.append({"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i, "name": name, "item": site_url + path} for i, (name, path) in enumerate(page["crumbs"], 1)]})
    return json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False).replace("</", "<\\/")


def _sitemap(pages: list[dict], site_url: str, today: date) -> str:
    urls = "".join(f"<url><loc>{site_url}{p['path']}</loc><lastmod>{today.isoformat()}</lastmod>"
                   f"<changefreq>daily</changefreq><priority>{'1.0' if not p['path'] else '0.7'}</priority></url>" for p in pages)
    return f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n'


# About / privacy / ads: needed before joining ad networks (their reviews ask for them) and for the stealth-marketing rules
INFO_PAGES = [
    {"path": "about/", "info": "about", "title": "このサイトについて・お問い合わせ｜首都圏イベントまとめ", "h1": "このサイトについて",
     "description": "首都圏イベントまとめの目的、イベント情報の集め方、運営者とお問い合わせについて。", "crumbs": [("トップ", ""), ("このサイトについて", "about/")]},
    {"path": "privacy/", "info": "privacy", "title": "プライバシーポリシー｜首都圏イベントまとめ", "h1": "プライバシーポリシー",
     "description": "首都圏イベントまとめのアクセス解析（Google アナリティクス）、Cookie、広告、免責事項について。", "crumbs": [("トップ", ""), ("プライバシーポリシー", "privacy/")]},
    {"path": "ads/", "info": "ads", "title": "広告について｜首都圏イベントまとめ", "h1": "広告について",
     "description": "首都圏イベントまとめに掲載する広告・アフィリエイトと、その表示のしかたについて。", "crumbs": [("トップ", ""), ("広告について", "ads/")]},
]


def _robots(site_url: str) -> str:
    return f"User-agent: *\nAllow: /\n\nSitemap: {site_url}sitemap.xml\n"


def _moved_page(new_url: str) -> str:
    """A page for the old address. GitHub Pages cannot send a 301, so the page points search engines to
    the new address (canonical) and sends people there at once (meta refresh + script, keeping ?query and #hash)."""
    u = html_escape(new_url, quote=True)
    return f"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8">
<title>移転しました｜首都圏イベントまとめ</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="canonical" href="{u}">
<meta http-equiv="refresh" content="0; url={u}">
<script>location.replace({json.dumps(new_url)} + location.search + location.hash);</script>
</head><body style="font-family:sans-serif;padding:24px;line-height:1.7">
<p>首都圏イベントまとめは新しい住所に移りました。自動で移動しない場合は、こちらを開いてください。</p>
<p><a href="{u}">{u}</a></p>
</body></html>
"""


def _write_moved(paths: list[str], site_url: str) -> None:
    if MOVED.exists():
        shutil.rmtree(MOVED)
    for path in paths:
        out = MOVED / path / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(_moved_page(site_url + path), encoding="utf-8")
    (MOVED / "404.html").write_text(_moved_page(site_url), encoding="utf-8")


def build() -> Path:
    init_db()
    today = datetime.now(JST).date()
    events = _mix_genres(load_events(today), today)
    _add_day_parts(events, today)
    _assign_photos(events)
    genres = load_genres()
    site = _site_conf()
    experiences = _load_experiences()
    pages = _pages(events, genres, today, Counter(x.get("category") for x in experiences))
    guides = _guide_pages(events, today)
    running = _running_page(events, today)
    browse = _browse_links(pages)
    browse["guide"] = [(g["name"] + "を比べる", g["path"], len(g["items"])) for g in guides]
    browse["guide_sub"] = {g["path"]: g["link_sub"] for g in guides if g.get("link_sub")}
    if running:
        browse["guide"].insert(0, ("ランニング大会を比べる", running["path"], len(running["events"])))
        browse["running"] = (running["path"], len(running["events"]))
        browse["guide_sub"][running["path"]] = "参加費・距離・受付状況を並べて"
    past = _past_month_pages(today)
    common = dict(
        today=today,
        today_label=_fmt(today),
        built_at=datetime.now(JST).strftime("%Y-%m-%d %H:%M"),
        icon_sprite=_icon_sprite(),
        build_id=datetime.now(JST).strftime("%Y%m%d%H%M"),  # cache-busts style.css / app.js after each deploy
        cat_icons=CATEGORY_ICONS,
        holidays=sorted(d.isoformat() for d in HOLIDAYS),  # for the period calendar
        ads=_load_ads(),
        site_url=site["site_url"],
        gsc=site["gsc"],
        ga4=site["ga4"],
        browse=browse,
    )
    env = Environment(loader=FileSystemLoader(HERE / "templates"), autoescape=select_autoescape(["html"]))
    tpl = env.get_template("index.html.j2")
    if DIST.exists():
        shutil.rmtree(DIST)
    shutil.copytree(HERE / "static", DIST / "static")
    (DIST / "static" / "ended.json").write_text(json.dumps(_ended_events(today, events), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for page in pages:
        sub = page["events"]
        categories = [{"id": c["id"], "label": c["label"], "count": sum(e["category"] == c["id"] for e in sub)} for c in genres["categories"]]
        other = sum(e["category"] == "other" for e in sub)
        if other:
            categories.append({"id": "other", "label": "その他", "count": other})
        season = _season_strip(page, pages, events, today)
        # credits for the venue photos (Commons) that appear on this page, listed in the footer
        shown = sub + (season["items"] if season else [])
        credits = list({c["photo"]: c for c in (e.get("photo_credit") for e in shown) if c}.values())
        html = tpl.render(
            **common,
            page=page,
            base="../" * page["path"].count("/"),
            json_ld=_json_ld(page, site["site_url"]),
            events=sub,
            categories=categories,
            areas=[{"id": k, "label": v, "count": sum(e["area"] == k for e in sub)} for k, v in AREA_LABELS.items()],
            sources=sorted({e["source"] for e in sub}),
            picks=_weekend_picks(sub, today),
            experiences=_experiences_for(page, experiences),
            subs=_sub_buttons(sub, _experiences_for(page, experiences), genres),
            season=season,
            photo_credits=credits,
        )
        out = DIST / page["path"] / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(html, encoding="utf-8")
    past_tpl = env.get_template("month_past.html.j2")
    current_months = [(p["h1"], p["path"]) for p in pages if p["kind"] == "month"]
    for page in past:
        out = DIST / page["path"] / "index.html"
        if out.exists():
            continue  # never overwrite a live page
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(past_tpl.render(**common, page=page, base="../" * page["path"].count("/"),
                                       current_months=current_months, sources=sorted({e["source"] for e in events})),
                       encoding="utf-8")
    guide_tpl = env.get_template("guide.html.j2")
    for page in guides:
        out = DIST / page["path"] / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(guide_tpl.render(**common, page=page, base="../" * page["path"].count("/"),
                                        json_ld=_guide_json_ld(page, site["site_url"])), encoding="utf-8")
    if running:
        out = DIST / running["path"] / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(env.get_template("running.html.j2").render(
            **common, page=running, base="../", json_ld=_json_ld(running, site["site_url"])), encoding="utf-8")
    info_tpl = env.get_template("info.html.j2")
    for page in INFO_PAGES:
        out = DIST / page["path"] / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(info_tpl.render(**common, page=page, base="../" * page["path"].count("/"), contact_url=site["contact_url"],
                                       sources=sorted({e["source"] for e in events})), encoding="utf-8")
    # Without a 404.html, Cloudflare Pages answers every unknown address with the top page and status 200.
    # It can be shown at any depth, so its links start from the root.
    missing = {"path": "404.html", "info": "404", "title": "ページが見つかりません｜首都圏イベントまとめ", "h1": "ページが見つかりません",
               "description": "お探しのページは見つかりませんでした。", "crumbs": [("トップ", ""), ("ページが見つかりません", "")]}
    (DIST / "404.html").write_text(info_tpl.render(**common, page=missing, base="/", contact_url="", sources=[]), encoding="utf-8")
    (DIST / "sitemap.xml").write_text(_sitemap(pages + guides + ([running] if running else []) + INFO_PAGES, site["site_url"], today), encoding="utf-8")  # past months are not listed
    (DIST / "robots.txt").write_text(_robots(site["site_url"]), encoding="utf-8")
    if site["old_site_url"]:
        _write_moved([p["path"] for p in pages + past + guides + ([running] if running else []) + INFO_PAGES], site["site_url"])
    print(f"{len(events)}件のイベントで生成しました: {DIST / 'index.html'}（ほかに検索用のページ {len(pages) - 1} ページ）")
    return DIST


if __name__ == "__main__":
    build()
    sys.exit(0)
