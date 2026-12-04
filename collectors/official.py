"""Official venues (museum exhibition lists) and professional league home games (J.League, B.League).

Museums: each venue's exhibition list page gives links to the exhibition pages; those become candidates and are
read by Claude Code (engine B) like the other page-based sources. Which pages and which links is set per venue in
config/sources.yaml (kind: venue), so adding a museum is a config change.

Leagues: the schedule pages give date, teams and stadium as plain facts. Only home games at stadiums in the Tokyo
area are kept. Every home game of one club gets the same title, so the site shows one card per club
("次の試合 ほか◯日程") instead of filling the list with single matches.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from html import unescape
from typing import Iterable
from urllib.parse import urljoin

from collectors.base import Candidate, register
from common import http
from common.config import load_sources

JST = timezone(timedelta(hours=9))


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def _nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", s).strip()


# ---------------------------------------------------------------- museums
def _venue_collector(source: dict) -> Iterable[Candidate]:
    """Links on the list page whose URL matches `link` and whose text matches `title_must`."""
    html = http.get(source["list_url"]).text
    link_re = re.compile(source["link"])
    must = re.compile(source["title_must"]) if source.get("title_must") else None
    skip = re.compile(source["title_skip"]) if source.get("title_skip") else None
    seen = set()
    for href, inner in re.findall(r'<a[^>]+href="([^"#]+)"[^>]*>(.*?)</a>', html, re.S):
        url = urljoin(source["list_url"], unescape(href))
        if not link_re.search(url) or url in seen:
            continue
        text = _clean(inner)
        if not text or (must and not must.search(text)) or (skip and skip.search(text)):
            continue
        seen.add(url)
        # The link text may carry the status and the period ("開催中 企画展 ○○展 2026年10月28日 ～ 2027年2月 8日").
        # Keep only the name: a half-read date range here made the prefilter think the show had ended.
        name = re.sub(r"\d{4}年\s*\d{1,2}月.*$", "", text)
        name = re.sub(r"^(?:(?:開催中|開催予定|会期終了|企画展|共催展|予告)\s*)+", "", name).strip() or text
        yield Candidate(source_id=source["id"], url=url, title=name[:200])


for _s in load_sources(enabled_only=False):
    if _s.get("kind") == "venue":
        register(_s["id"])(_venue_collector)


# ---------------------------------------------------------------- J.League
# Stadiums in the Tokyo area (keyword in the stadium name -> area, address). A home game elsewhere is skipped.
J_STADIUMS = [
    ("MUFG", "tokyo_23", "東京都新宿区霞ヶ丘町10-1"),
    ("国立", "tokyo_23", "東京都新宿区霞ヶ丘町10-1"),
    ("味の素スタジアム", "tokyo_tama", "東京都調布市西町376-3"),
    ("町田", "tokyo_tama", "東京都町田市野津田町2035"),
    ("とどろき", "kanagawa", "神奈川県川崎市中原区等々力1-1"),
    ("日産スタジアム", "kanagawa", "神奈川県横浜市港北区小机町3300"),
    ("三ツ沢", "kanagawa", "神奈川県横浜市神奈川区三ツ沢西町3-1"),
    ("平塚", "kanagawa", "神奈川県平塚市大原1-1"),
    ("埼玉スタジアム", "saitama", "埼玉県さいたま市緑区美園2-1"),
    ("NACK5", "saitama", "埼玉県さいたま市大宮区高鼻町4"),
    ("フクダ電子アリーナ", "chiba", "千葉県千葉市中央区川崎町1-20"),
    ("柏", "chiba", "千葉県柏市日立台1-2-50"),
]
J_SCHEDULE = "https://www.jleague.jp/match/"  # the current week; the site runs every 3 days, so weeks are covered


def _j_stadium(name: str) -> tuple[str, str] | None:
    n = _nfkc(name)
    return next(((area, addr) for key, area, addr in J_STADIUMS if _nfkc(key) in n), None)


@register("jleague")
def jleague(source: dict) -> Iterable[Candidate]:
    html = http.get(J_SCHEDULE).text
    # one block per match: <div class="m-schedule ... m-schedule--j1 ..." id="2026120401"> ... </div>
    starts = [m.start() for m in re.finditer(r'<div class="m-schedule m-schedule--', html)]
    for i, s in enumerate(starts):
        block = html[s: starts[i + 1] if i + 1 < len(starts) else s + 20000]
        head = re.match(r'<div class="m-schedule ([^"]+)"[^>]*id="(\d{10})"', block)
        if not head or "m-schedule--j1" not in head[1]:
            continue  # J1 only: the league most people go to see
        home = re.search(r'm-schedule__team-home.*?data-media="pc">([^<]+)<', block, re.S)
        away = re.search(r'm-schedule__team-away.*?data-media="pc">([^<]+)<', block, re.S)
        kickoff = re.search(r">(\d{1,2}:\d{2})<", block)
        if not (home and away):
            continue
        text = _clean(block)
        stadium = next((st for key, _, _ in J_STADIUMS for st in [key] if _nfkc(key) in _nfkc(text)), None)
        if not stadium:
            continue
        area, address = _j_stadium(stadium)
        venue = next((v for v in re.findall(r'data-media="pc">([^<]*(?:スタジアム|アリーナ|競技場|球技場|フクアリ)[^<]*)<', block)), "") or stadium
        d = head[2][:8]
        day = f"{d[:4]}-{d[4:6]}-{d[6:8]}"
        if day < datetime.now(JST).date().isoformat():
            continue
        home_name, away_name = _nfkc(home[1]), _nfkc(away[1])
        yield Candidate(
            source_id=source["id"],
            url=f"https://www.jleague.jp/match/j1/{head[2][:4]}/{head[2][4:]}/",  # from the match id
            title=f"{home_name} ホームゲーム（J1リーグ）",
            raw={
                "start": day, "end": day,
                "date_text": f"{kickoff[1]} キックオフ（vs {away_name}）" if kickoff else f"vs {away_name}",
                "venue": _nfkc(venue), "address": address,
                "description": f"Jリーグ観戦 {home_name} 対 {away_name}",
            },
        )


# ---------------------------------------------------------------- B.League
B_SCHEDULE = "https://www.bleague.jp/schedule/?tab=1&year={y}&mon={m:02d}&day={d:02d}&event=&club=&ha=&fb="
B_PREF = {"東京都": "tokyo", "神奈川県": "kanagawa", "埼玉県": "saitama", "千葉県": "chiba"}
# short names on the schedule -> club names people search for
# (2026-27: SR渋谷 became 東京サンロッカーズ, home TOYOTA ARENA TOKYO). Unknown short names are shown as they are.
B_CLUBS = {"A東京": "アルバルク東京", "東京SR": "東京サンロッカーズ", "千葉J": "千葉ジェッツ", "川崎": "川崎ブレイブサンダース",
           "横浜BC": "横浜ビー・コルセアーズ", "越谷": "越谷アルファーズ", "A千葉": "アルティーリ千葉"}
B_ARENAS = {"トヨタA": "TOYOTA ARENA TOKYO", "横浜BT": "横浜BUNTAI", "とどろき": "川崎市とどろきアリーナ",
            "ららアリ": "LaLa arena TOKYO-BAY", "ちばアリ": "千葉ポートアリーナ", "船アリ": "船橋アリーナ"}
B_MONTHS_AHEAD = 1  # this month and next


@register("bleague")
def bleague(source: dict) -> Iterable[Candidate]:
    today = datetime.now(JST).date()
    first = today.replace(day=1)
    months = [first]
    for _ in range(B_MONTHS_AHEAD):
        months.append((months[-1] + timedelta(days=32)).replace(day=1))
    for mon in months:
        # the month page lists the game days; each day page lists that day's games
        page = http.get(B_SCHEDULE.format(y=mon.year, m=mon.month, d=1)).text
        days = sorted({int(d) for d in re.findall(r'data-day="(\d{1,2})"', page)})
        for d in days:
            day = date(mon.year, mon.month, d)
            if day < today:
                continue
            html = page if d == 1 else http.get(B_SCHEDULE.format(y=mon.year, m=mon.month, d=d)).text
            for chunk in html.split('<li class="list-item')[1:]:
                m = re.match(r'[^"]*" id="(\d+)"[^>]*>', chunk)
                if not m:
                    continue
                key, body = m[1], chunk[m.end():m.end() + 6000]
                # home, away, prefecture, arena, tip-off time ... (prefecture and arena share one line: "神奈川県 | 横浜BT")
                parts = [q.strip() for p in (_clean(x) for x in re.split(r"<[^>]+>", body)) for q in p.split("|") if q.strip()]
                if len(parts) < 4 or parts[2] not in B_PREF:
                    continue
                home, away, pref, arena = parts[0], parts[1], parts[2], parts[3]
                tip = next((p for p in parts[4:] if re.fullmatch(r"\d{1,2}:\d{2}", p)), None)
                club = B_CLUBS.get(home, home)
                yield Candidate(
                    source_id=source["id"],
                    url=f"https://www.bleague.jp/game_detail/?ScheduleKey={key}",
                    title=f"{club} ホームゲーム（Bリーグ）",
                    raw={
                        "start": day.isoformat(), "end": day.isoformat(),
                        "date_text": f"{tip} ティップオフ（vs {B_CLUBS.get(away, away)}）" if tip else f"vs {away}",
                        "venue": B_ARENAS.get(arena, arena), "address": pref, "prefecture": B_PREF[pref],
                        "description": f"Bリーグ観戦 {club} 対 {away}",
                    },
                )
