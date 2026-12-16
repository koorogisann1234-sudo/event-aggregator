"""話題のイベントを集めて点数を付けるレポート（試作。サイトにはまだ出さない）。無料の範囲で動く。

    .venv/bin/python scripts/trend_report.py              # 見出しを集めてため、直近30日分を数える
    .venv/bin/python scripts/trend_report.py --collect    # 見出しをためるだけ（AI を使わない。毎日回すとよい）
    -> data/trend/headlines.jsonl（ためた見出し）、data/trend/<日付>.md と .json（レポート）

1. config/trend_queries.yaml の RSS から見出しを集め、headlines.jsonl にためる（RSS は直近の分しか出ないため）
2. 直近 window_days 日の見出しを言葉で絞り込み、Gemini（検索なし・無料枠）にまとめて渡して
   「首都圏で開かれる、一般の人が行けるイベント」の話をしている見出しと、そのイベント名を答えさせる
3. 話題度 = 記事を出した会社・媒体の数 + 0.5 ×（記事の本数 − 1）
   大きなイベントほど「開催決定」「チケット発売」「出店者発表」と何度も発表され、複数の会社が告知する
4. 掲載済みかどうかを data/events.db と照らし合わせる（未掲載で話題度の高いものが、足す候補）
5. おまけ：Doorkeeper / connpass の参加率（定員の少ない会は割り引く）
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import feedparser

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import http  # noqa: E402
from common.config import DATA_DIR, load_yaml  # noqa: E402
from common.gemini import GeminiError, generate, parse_json  # noqa: E402

JST = timezone(timedelta(hours=9))
OUT = DATA_DIR / "trend"
STORE = OUT / "headlines.jsonl"
STATE = OUT / "state.json"  # when each feed was last fetched
SMALL_LIMIT = 20  # participation rate: events with fewer seats than this are discounted (5/5 is not "popular")

PROMPT = """次は、ニュースサイトとプレスリリースの見出しの一覧です（行頭の数字は番号）。
この中から、首都圏（東京・神奈川・埼玉・千葉）で開かれる、一般の人が行けるイベントについての見出しを選び、
イベントごとにまとめてください。今日は {today} です。
- 対象：フェス、展覧会、ポップアップ、マーケット、イルミネーション、体験、ライブ、スポーツ観戦・大会など
- 除く：子ども向け、ビジネス・商談向け、オンラインのみ、すでに終わったもの、首都圏以外、新商品の発売だけ、店舗の通常営業
- 同じイベントの見出しが複数あれば1つにまとめる
- 見出しに書かれている事実だけを使う。わからない項目は null
出力は JSON の配列だけ（説明文は書かない）。各要素：
{{"name": イベント名, "ids": [見出しの番号], "venue": 会場, "prefecture": 都県名, "start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}}

{lines}"""


def norm(name: str) -> str:
    t = unicodedata.normalize("NFKC", name or "").lower()
    t = re.sub(r"[「」『』【】\[\]()（）\"'“”]", "", t)
    t = re.sub(r"(19|20)\d\d", "", t)
    t = re.sub(r"第\d+回", "", t)
    return re.sub(r"[\s・|｜/:：、,.!！?？~〜\-–—]+", "", t)


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


def collect(conf: dict) -> int:
    """Add new headlines from the feeds that are due (interval_hours). Keeps title, a short summary, link, date, outlet."""
    OUT.mkdir(parents=True, exist_ok=True)
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    now = datetime.now(JST)
    seen = set()
    if STORE.exists():
        seen = {json.loads(l)["link"] for l in STORE.read_text(encoding="utf-8").splitlines() if l.strip()}
    added = 0
    with STORE.open("a", encoding="utf-8") as f:
        for feed in conf["feeds"]:
            last = state.get(feed["url"])
            # 10 minutes of slack: a 12-hour schedule must not skip a 12-hour feed because the run started early
            if last and now - datetime.fromisoformat(last) < timedelta(hours=feed.get("interval_hours", 0), minutes=-10):
                print(f"  {feed['name']}: 前回 {last[:16]}、まだ取得しない")
                continue
            if not http.allowed(feed["url"]):
                print(f"  ! robots.txt で許可されていません: {feed['url']}", file=sys.stderr)
                continue
            try:
                d = feedparser.parse(http.get(feed["url"]).content)
            except Exception as e:  # one broken feed must not stop the others
                print(f"  ! {feed['name']}: {e!r}", file=sys.stderr)
                continue
            state[feed["url"]] = now.isoformat()
            n_before = added
            for e in d.entries:
                link = e.get("link")
                if not link or link in seen:
                    continue
                summary = _clean(e.get("summary", ""))
                # PR TIMES summaries start with "[会社名]": that company is the announcer
                company = re.match(r"\[([^\]]+)\]", summary)
                when = e.get("published_parsed") or e.get("updated_parsed")
                f.write(json.dumps({
                    "outlet": feed["name"], "company": company[1] if company else "",
                    "title": _clean(e.get("title", "")), "summary": summary[:120], "link": link,
                    "date": time.strftime("%Y-%m-%d", when) if when else datetime.now(JST).date().isoformat(),
                }, ensure_ascii=False) + "\n")
                seen.add(link)
                added += 1
            print(f"  {feed['name']}: {added - n_before}本")
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1))
    return added


def recent(conf: dict) -> list[dict]:
    since = (datetime.now(JST).date() - timedelta(days=conf.get("window_days", 30))).isoformat()
    must, area = conf["must_words"], conf["area_words"]
    out = []
    for l in STORE.read_text(encoding="utf-8").splitlines():
        h = json.loads(l)
        text = f"{h['title']} {h['summary']}"
        if h["date"] >= since and any(w in text for w in must) and any(w in text for w in area):
            out.append(h)
    return out


def extract(heads: list[dict], conf: dict) -> tuple[list[dict], int]:
    """Ask Gemini which headlines are about which event, batch by batch; merge the same event across batches.

    A batch whose answer cannot be read is asked once more. Also returns how many headlines were still left out.
    """
    today = datetime.now(JST).date().isoformat()
    size, wait = conf.get("batch_size", 150), conf.get("seconds_between_calls", 6)
    merged: dict[str, dict] = {}
    missed = 0
    for b in range(0, len(heads), size):
        batch = heads[b:b + size]
        lines = "\n".join(f"{i}. {h['title']}｜{h['summary'][:60]}" for i, h in enumerate(batch))
        if b:
            time.sleep(wait)
        events = None
        for attempt in range(2):
            if attempt:
                time.sleep(wait)
            try:
                res = generate(PROMPT.format(today=today, lines=lines), conf["model"])
                events = parse_json(res["text"])
                break
            except (GeminiError, json.JSONDecodeError) as e:
                print(f"  ! {b + 1}〜（{attempt + 1}回目）: {e}", file=sys.stderr)
                if "GEMINI_API_KEY" in str(e) or ("HTTP 4" in str(e) and "429" not in str(e)):
                    raise  # no key / bad request: stop instead of writing an empty report
        if events is None:
            missed += len(batch)
            continue
        print(f"  見出し {b + 1}〜{b + len(batch)}: イベント {len(events)}件", flush=True)
        for ev in events if isinstance(events, list) else []:
            k = norm(ev.get("name"))
            ids = [i for i in ev.get("ids") or [] if isinstance(i, int) and 0 <= i < len(batch)]
            if len(k) < 3 or not ids:
                continue
            m = merged.setdefault(k, {"name": ev.get("name"), "venue": None, "prefecture": None,
                                      "start": None, "end": None, "articles": []})
            for x in ("venue", "prefecture", "start", "end"):
                m[x] = m[x] or ev.get(x)
            m["articles"] += [batch[i] for i in ids]
    return list(merged.values()), missed


def listed_titles() -> list[str]:
    with sqlite3.connect(DATA_DIR / "events.db") as c:
        return [norm(t) for (t,) in c.execute(
            "SELECT title FROM events WHERE coalesce(end_date, start_date) >= date('now')")]


def participation() -> list[dict]:
    """Doorkeeper / connpass: how full each event is (only candidates collected after 2026-12-04 have the counts)."""
    rows = []
    with sqlite3.connect(DATA_DIR / "events.db") as c:
        c.row_factory = sqlite3.Row
        for r in c.execute("""SELECT e.title, e.start_date, c.raw_json FROM events e
                              JOIN candidates c ON c.id = e.candidate_id
                              WHERE c.source_id IN ('doorkeeper', 'connpass')
                                AND coalesce(e.end_date, e.start_date) >= date('now')"""):
            raw = json.loads(r["raw_json"] or "{}")
            p, lim = raw.get("participants"), raw.get("ticket_limit")
            if not p or not lim:
                continue
            rate = min(p / lim, 1.0)
            rows.append({"title": r["title"], "start": r["start_date"], "participants": p, "limit": lim,
                         "waitlisted": raw.get("waitlisted") or 0, "rate": round(rate, 2),
                         "score": round(rate * min(lim / SMALL_LIMIT, 1.0), 2)})  # 10 seats full -> 0.5
    return sorted(rows, key=lambda x: -x["score"])


def report(events: list[dict], n_heads: int, conf: dict, missed: int = 0) -> Path:
    listed = listed_titles()
    for m in events:
        senders = {(a["outlet"], a["company"] or a["outlet"]) for a in m["articles"]}
        m["senders"] = len(senders)
        m["n_articles"] = len({a["link"] for a in m["articles"]})
        m["score"] = m["senders"] + 0.5 * (m["n_articles"] - 1)
        k = norm(m["name"])
        m["listed"] = any(k in t or t in k for t in listed if len(t) >= 4)
    events.sort(key=lambda r: (-r["score"], r["name"] or ""))
    part = participation()
    stamp = datetime.now(JST).date().isoformat()
    (OUT / f"{stamp}.json").write_text(json.dumps({"model": conf["model"], "headlines": n_heads, "missed": missed, "events": events,
                                                   "participation": part}, ensure_ascii=False, indent=2))
    lines = [f"# 話題のイベント {stamp}", "",
             f"直近{conf.get('window_days', 30)}日の見出し {n_heads}本（絞り込み後）を Gemini（{conf['model']}・検索なし）で分類。",
             "話題度 = 記事を出した会社・媒体の数 + 0.5 ×（記事の本数 − 1）", "",
             *([f"**注意：Gemini の答えを読み取れず、見出し {missed}本分が抜けています。**", ""] if missed else []),
             "| 話題度 | イベント | 会場 | 期間 | 会社・媒体 | 記事 | 掲載済み | 記事の例 |",
             "|---|---|---|---|---|---|---|---|"]
    for r in events:
        a = r["articles"][0]
        lines.append(f"| {r['score']:.1f} | {r['name']} | {r['venue'] or ''} | {r['start'] or '?'}〜{r['end'] or ''} | "
                     f"{r['senders']} | {r['n_articles']} | {'済' if r['listed'] else '—'} | [{a['outlet']}]({a['link']}) |")
    lines += ["", "## 参加率（Doorkeeper / connpass）", "",
              f"点数 = 参加率 × min(定員÷{SMALL_LIMIT}, 1)。参加人数は 2026-12-04 以降に集めた分だけにある。", ""]
    if part:
        lines += ["| 点数 | イベント | 参加 / 定員 | 補欠 |", "|---|---|---|---|"]
        lines += [f"| {p['score']} | {p['title']} | {p['participants']} / {p['limit']} | {p['waitlisted']} |"
                  for p in part[:30]]
    else:
        lines.append("（まだデータがありません）")
    path = OUT / f"{stamp}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--collect", action="store_true", help="見出しをためるだけ（AI を使わない）")
    a = ap.parse_args()
    conf = load_yaml("trend_queries.yaml")
    print(f"見出しを追加: {collect(conf)}本")
    if a.collect:
        return 0
    heads = recent(conf)
    print(f"数える見出し（直近{conf.get('window_days', 30)}日・絞り込み後）: {len(heads)}本")
    if not heads:
        return 0
    try:
        events, missed = extract(heads, conf)
    except GeminiError as e:
        print(f"! {e}", file=sys.stderr)
        return 1
    from extract.rules import off_target  # the site's own rules (kids, courses, ...) also apply here
    events = [m for m in events if not off_target(m["name"] or "")]
    path = report(events, len(heads), conf, missed)
    print(f"\n{len(events)}件（未掲載 {sum(not e['listed'] for e in events)}件）: {path}")
    if missed:
        print(f"! 見出し {missed}本分は読み取れず、抜けています")
    return 0


if __name__ == "__main__":
    sys.exit(main())
