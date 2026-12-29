"""スポーツエントリー (search result pages) and Peatix (sitemap + schema.org microdata).

Both yield structured fields (date / venue / address), so stage 2 can classify them with rules (no AI).
"""
from __future__ import annotations

import gzip
import json
import re
from datetime import datetime, timedelta, timezone
from html import unescape
from typing import Iterable

from collectors.base import Candidate, register
from common import filters, http
from common.db import connect

JST = timezone(timedelta(hours=9))


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", s))).strip()


# ---------------------------------------------------------------- スポーツエントリー
SE_LIST = "https://www.sportsentry.ne.jp/events/{slug}"  # prefecture listing, ?page=N works here
SE_AREAS = {"tokyo": "東京都", "kanagawa": "神奈川県", "saitama": "埼玉県", "chiba": "千葉県"}
SE_MAX_PAGES = 30  # 10 results per page (Tokyo alone has ~600)
_SE_DATE = re.compile(r"\d{4}年\d{1,2}月\d{1,2}日")


def _se_venue(block: str, category: str) -> str:
    """Venue = the line after the date in the event's text area: <p>date</p><p>venue</p><p>[エントリー]…</p>.

    Taking "the token after the date" from the whole block used to pick up the category
    ("サイクルイベント") or the entry period when a race lists no venue. Those now give "".
    """
    area = re.search(r'class="detailSingle__Info".*?<div class="textArea">(.*?)</div>', block, re.S)
    lines = [_clean(p) for p in re.findall(r"<p(?: [^>]*)?>(.*?)</p>", area[1], re.S)] if area else []
    lines = [t for t in lines if t]
    i = next((i for i, t in enumerate(lines) if _SE_DATE.search(t)), None)
    if i is None or i + 1 >= len(lines):
        return ""
    v = lines[i + 1]
    if v.startswith("[エントリー]") or v == category or _SE_DATE.fullmatch(v.split("（")[0]):
        return ""
    return v


def _parse_se_block(block: str) -> dict | None:
    # closed events have <span class="end">受付終了</span> before the link
    m = re.search(r'<h3>(?:(?!</h3>).)*?<a href="(/event/t/\d+)"[^>]*>(.*?)</a>', block, re.S)
    if not m:
        return None
    closed = '<span class="end">' in block[: m.end()]
    tokens = [t.strip() for t in _clean(re.sub(r"<[^>]+>", " | ", block)).split("|")]
    tokens = [t for t in tokens if t and t != "★"]
    pref = _clean(re.search(r'detailSingle__Title--Place[^>]*>(.*?)</p>', block, re.S).group(1)) \
        if "detailSingle__Title--Place" in block else ""
    cat = re.search(r'class="mainCategory"><p>(.*?)</p>', block, re.S)
    entry_i = next((i for i, t in enumerate(tokens) if t.startswith("[エントリー]")), len(tokens))
    # only before the entry period: some events write the date in words or in English, and the period is not the date
    date_i = next((i for i, t in enumerate(tokens[:entry_i]) if _SE_DATE.search(t)), None)
    entry = next((t for t in tokens if t.startswith("[エントリー]")), "")
    return {
        "path": m[1],
        "title": _clean(m[2]),
        "prefecture_name": pref,
        "category": _clean(cat[1]) if cat else "",
        "date_text": tokens[date_i] if date_i is not None else "",
        "venue": _se_venue(block, _clean(cat[1]) if cat else ""),
        "entry_period": entry.replace("[エントリー]", ""),
        "entry_closed": closed,
    }


def _jp_to_iso(s: str) -> str | None:
    m = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", s or "")
    return f"{int(m[1]):04d}-{int(m[2]):02d}-{int(m[3]):02d}" if m else None


@register("sportsentry")
def sportsentry(source: dict) -> Iterable[Candidate]:
    seen: set[str] = set()
    upcoming: list[str] = []  # listed running races that are not over
    for slug, pref in SE_AREAS.items():
        for page in range(1, SE_MAX_PAGES + 1):
            html = http.get(SE_LIST.format(slug=slug), params={"page": page}).text
            blocks = html.split('<div class="detailSingle">')[1:]
            new_on_page = 0
            for b in blocks:
                ev = _parse_se_block(b)
                # "群馬県他" etc. = mostly outside the area; skip anything not exactly one of the four
                if not ev or ev["path"] in seen or ev["prefecture_name"] not in SE_AREAS.values():
                    continue
                new_on_page += 1
                seen.add(ev["path"])
                dates = _SE_DATE.findall(ev["date_text"])
                end = _jp_to_iso(dates[-1]) if dates else None
                if end and end < datetime.now(JST).date().isoformat():
                    continue  # listing also shows finished races
                if re.search(r"マラソン|ランニング", ev["category"]):
                    upcoming.append(f"https://www.sportsentry.ne.jp{ev['path']}")
                yield Candidate(
                    source_id=source["id"],
                    url=f"https://www.sportsentry.ne.jp{ev['path']}",
                    title=ev["title"],
                    published_at=None,
                    raw={
                        "start": _jp_to_iso(dates[0]) if dates else None,
                        "end": _jp_to_iso(dates[-1]) if dates else None,
                        "venue": ev["venue"],
                        "address": ev["prefecture_name"],
                        "prefecture": {"東京都": "tokyo", "神奈川県": "kanagawa", "埼玉県": "saitama", "千葉県": "chiba"}[ev["prefecture_name"]],
                        "description": f"{ev['category']} エントリー期間: {ev['entry_period']}",
                        "sport_category": ev["category"],
                        "entry_closed": ev["entry_closed"],
                    },
                )
            if not blocks or new_on_page == 0 and page > 1:
                break  # past the last page (the site repeats the last page)
    # Race pages (fee, start time, entry status per item) for the races the site shows and the new ones.
    # Old rejected candidates are left alone. A failure here must not lose the candidates found above.
    with connect() as conn:
        known = {r[0] for r in conn.execute("SELECT url FROM candidates WHERE source_id = 'sportsentry'")}
    try:
        n = update_race_details(set(upcoming_race_urls()) | {u for u in upcoming if u not in known})
        print(f"  スポーツエントリー: 大会ページ {n} 件を読みました", flush=True)
    except Exception as e:  # noqa: BLE001 - report and keep the listing results
        print(f"  スポーツエントリー: 大会ページの読み取りを途中で止めました: {e!r}", flush=True)


# ---------------------------------------------------------------- スポーツエントリー: race pages
SE_DETAIL_DELAY = 3.0          # seconds between race pages (robots.txt sets no Crawl-delay for us; be gentle)
SE_DETAIL_REFRESH_DAYS = 6     # read a race page again after this many days (the Mac task runs weekly)
SE_DETAIL_MAX = 400            # race pages per run at most
_SE_ITEM = re.compile(r'<h4 class="titleTypeA">(.*?)</h4>\s*<div class="blockTypeA">(.*?)</div>', re.S)
_SE_DL = re.compile(r"<dt>\s*［(.*?)］\s*</dt>\s*<dd>(.*?)</dd>", re.S)


def parse_race_page(html: str) -> dict:
    """Entry items of a race page: [{name, fee, fee_text, start, closed, soon}], the site's kinds and the deadline.

    Each item is <h4 class="titleTypeA">[<span class="iconGray">受付終了</span>|<span class="iconPink">締切間近</span>]
    <span class="text">name</span></h4><div class="blockTypeA"><dl><dt>［参加費］</dt><dd>3,690円</dd></dl>…</div>.
    """
    items = []
    for head, body in _SE_ITEM.findall(html):
        name = re.search(r'<span class="text">(.*?)</span>', head, re.S)
        if not name:
            continue  # group headings like "▼30km"
        fields = {k.strip(): _clean(v) for k, v in _SE_DL.findall(body)}
        fee_text = fields.get("参加費", "")
        fee = re.search(r"([\d,]+)\s*円", fee_text)
        items.append({
            "name": _clean(name[1]),
            "fee": int(fee[1].replace(",", "")) if fee else (0 if "無料" in fee_text else None),
            "fee_text": fee_text,
            "start": fields.get("スタート", ""),
            "closed": "受付終了" in head,
            "soon": "締切間近" in head,
        })
    period = re.search(r"<dt><span>申込期間</span></dt>\s*<dd>(.*?)</dd>", html, re.S)
    dates = _SE_DATE.findall(_clean(period[1])) if period else []
    # The site's own kinds of the race: <ul class="category"><li class="mainCategory"><p>マラソン・ランニング</p></li>
    # <li><p> 10Km</p></li><li><p> 5Km未満</p></li>…</ul>
    cat = re.search(r'<ul class="category">(.*?)</ul>', html, re.S)
    kinds = [k for k in (_clean(x) for x in re.findall(r"<p>(.*?)</p>", cat[1], re.S)) if k] if cat else []
    return {"items": items, "kinds": kinds, "deadline": _jp_to_iso(dates[-1]) if dates else None}


def upcoming_race_urls() -> list[str]:
    """スポーツエントリー running races on the site that are not over yet (the ones the /running/ table compares)."""
    today = datetime.now(JST).date().isoformat()
    with connect() as conn:
        return [r[0] for r in conn.execute(
            "SELECT official_url FROM events WHERE source_id = 'sportsentry' AND subcategory = 'running'"
            " AND coalesce(end_date, start_date) >= ?", (today,))]


def update_race_details(urls: set[str]) -> int:
    """Read the race pages not read in the last SE_DETAIL_REFRESH_DAYS days; returns how many were read."""
    since = (datetime.now(JST) - timedelta(days=SE_DETAIL_REFRESH_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        fresh = {r[0] for r in conn.execute("SELECT url FROM race_details WHERE fetched_at >= ?", (since,))}
    todo = sorted(u for u in urls if u not in fresh)[:SE_DETAIL_MAX]
    done = 0
    for url in todo:
        if not http.allowed(url):
            continue
        try:
            d = parse_race_page(http.get(url, delay=SE_DETAIL_DELAY).text)
        except Exception as e:  # noqa: BLE001 - one bad page should not stop the rest
            status = getattr(getattr(e, "response", None), "status_code", None)
            if status in (403, 429):
                raise  # refused or told to slow down: stop instead of pushing on
            continue
        with connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO race_details (url, items_json, kinds, deadline, fetched_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (url, json.dumps(d["items"], ensure_ascii=False), json.dumps(d["kinds"], ensure_ascii=False), d["deadline"],
                 datetime.now(JST).strftime("%Y-%m-%d %H:%M:%S")))
        done += 1
    return done


# ---------------------------------------------------------------- Peatix
PEATIX_SITEMAP = "https://peatix.com/sitemap.xml"
PEATIX_LOOKBACK_DAYS = 3
PEATIX_MAX_PAGES = 200   # event pages fetched per run (robots.txt Crawl-delay: 1s; we wait 2s)
# Rough bounding box of Tokyo / Kanagawa / Saitama / Chiba
BBOX = {"lat": (34.85, 36.30), "lng": (138.90, 140.90)}

_ITEMPROP = re.compile(r'itemprop="(\w+)"\s+content="([^"]*)"')
_TW_DESC = re.compile(r'name="twitter:description"\s+content="([^"]*)"')


def _sitemap_entries() -> list[tuple[int, str]]:
    """(event id, url) updated within the lookback window, newest ids first."""
    index = http.get(PEATIX_SITEMAP, delay=1.0).text
    since = (datetime.now(timezone.utc) - timedelta(days=PEATIX_LOOKBACK_DAYS)).strftime("%Y-%m-%d")
    out = []
    for sm in re.findall(r"<loc>([^<]+events-\d+\.xml\.gz)</loc>", index):
        xml = gzip.decompress(http.get(sm, delay=1.0).content).decode("utf-8", "replace")
        for loc, event_id, lastmod in re.findall(
            r"<loc>(https://peatix.com/event/(\d+))</loc>\s*<lastmod>([^<]+)", xml
        ):
            if lastmod[:10] >= since:
                out.append((int(event_id), loc))
    return sorted(set(out), reverse=True)


def _parse_peatix(html: str) -> dict:
    props: dict[str, list[str]] = {}
    for k, v in _ITEMPROP.findall(html):
        props.setdefault(k, []).append(unescape(v))
    names = props.get("name", [])
    desc = _TW_DESC.search(html)
    return {
        "title": names[0] if names else "",
        "venue": names[1] if len(names) > 1 else "",
        "start": (props.get("startDate") or [None])[0],
        "end": (props.get("endDate") or [None])[0],
        "address": (props.get("address") or [""])[0],
        "lat": (props.get("latitude") or [None])[0],
        "lng": (props.get("longitude") or [None])[0],
        "description": unescape(desc[1]).replace(" powered by Peatix : More than a ticket.", "")[:300] if desc else "",
    }


def _in_bbox(lat, lng) -> bool:
    try:
        la, ln = float(lat), float(lng)
    except (TypeError, ValueError):
        return False
    return BBOX["lat"][0] <= la <= BBOX["lat"][1] and BBOX["lng"][0] <= ln <= BBOX["lng"][1]


@register("peatix")
def peatix(source: dict) -> Iterable[Candidate]:
    with connect() as conn:
        known = {r[0] for r in conn.execute("SELECT url FROM candidates WHERE source_id = 'peatix'")}
        known |= {r[0] for r in conn.execute("SELECT url FROM peatix_seen")}
    todo = [u for _, u in _sitemap_entries() if u not in known][:PEATIX_MAX_PAGES]
    failures: list[str] = []
    for url in todo:
        try:
            ev = _parse_peatix(http.get(url, delay=http.crawl_delay(url)).text)
        except Exception as e:
            failures.append(f"{type(e).__name__}: {str(e)[:80]}")
            if len(failures) >= 5 and len(failures) == todo.index(url) + 1:
                # the first pages all failed: we are being refused, stop instead of hammering the site
                raise RuntimeError(f"Peatix のページ取得が連続で失敗: {failures[0]}")
            continue
        with connect() as conn:  # remember out-of-area / online pages so they are not fetched again
            conn.execute("INSERT OR IGNORE INTO peatix_seen (url) VALUES (?)", (url,))
        if not ev["title"] or not _in_bbox(ev["lat"], ev["lng"]):
            continue  # online-only (no geo) or outside the Tokyo area
        if filters.excluded_title(ev["title"]):
            continue
        yield Candidate(source_id=source["id"], url=url, title=ev["title"], published_at=ev["start"], raw=ev)
