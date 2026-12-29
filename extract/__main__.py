"""Stage 2: candidates -> verified events.

    python -m extract --dry-run --limit 5        # fetch pages, show prompt sizes, no API calls
    python -m extract --model haiku --limit 50   # extract new candidates and save events
    python -m extract --compare 50               # run haiku and opus on the same 50; write a report only
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import anthropic

from common.config import DATA_DIR
from common.db import connect, init_db
from pathlib import Path

from extract import llm, prefilter, queue, rules, store
from extract.page import Page, fetch

JST = timezone(timedelta(hours=9))
COMPARE_FIELDS = ["verdict", "start_date", "end_date", "venue", "area", "category", "subcategory"]


def _has_page(url: str) -> bool:
    # open-data rows without their own page carry a synthetic "<csv url>#<hash>" key
    return not ("#" in url and url.split("#", 1)[0].lower().endswith(".csv"))


def _load_page(cand) -> tuple[Page | None, str | None]:
    if not _has_page(cand["url"]) or not prefilter.needs_page(cand):
        return None, None  # classify from the source's own fields (far fewer tokens)
    try:
        return fetch(cand["url"]), None
    except Exception as e:
        return None, f"{type(e).__name__}: {str(e)[:120]}"


def _new_candidates(conn, limit: int | None, sample: bool = False) -> list:
    rows = conn.execute("SELECT * FROM candidates WHERE status = 'new' ORDER BY id").fetchall()
    if not sample:
        return rows[:limit] if limit else rows
    # spread the sample across sources so every source gets checked
    by_src = defaultdict(list)
    for r in rows:
        by_src[r["source_id"]].append(r)
    rnd = random.Random(42)
    for lst in by_src.values():
        rnd.shuffle(lst)
    picked = []
    while len(picked) < limit and any(by_src.values()):
        for src in sorted(by_src):
            if by_src[src] and len(picked) < limit:
                picked.append(by_src[src].pop())
    return picked


def run(model_key: str, limit: int | None, max_cost: float) -> None:
    today = datetime.now(JST).date()
    total_cost, counts = 0.0, defaultdict(int)
    with connect() as conn:
        cands = _new_candidates(conn, limit)
    for i, cand in enumerate(cands, 1):
        if total_cost >= max_cost:
            print(f"予算の上限 ${max_cost} に達したので止めます（残り {len(cands) - i + 1}件は次回）")
            break
        with connect() as conn:
            reason = prefilter.skip_reason(conn, cand, today)
            if reason:
                store.mark(conn, cand["id"], "rejected", reason)
                counts["skipped_free"] += 1
                continue
        page, err = _load_page(cand)
        with connect() as conn:
            if err:
                store.mark(conn, cand["id"], "error", err)
                counts["fetch_error"] += 1
                print(f"[{i}/{len(cands)}] fetch error: {cand['title'][:40]} ({err})")
                continue
            try:
                res = llm.extract(dict(cand), page, model_key, today)
            except anthropic.APIError as e:
                store.mark(conn, cand["id"], "error", f"api: {e}")
                counts["api_error"] += 1
                print(f"[{i}/{len(cands)}] API error: {e}", file=sys.stderr)
                if isinstance(e, anthropic.AuthenticationError):
                    raise SystemExit("ANTHROPIC_API_KEY が無効です。.env を確認してください。")
                continue
            total_cost += res.cost_usd
            if res.data is None:
                store.mark(conn, cand["id"], "error", f"no output (stop_reason={res.stop_reason})")
                counts["no_output"] += 1
                continue
            d = res.data
            if d["verdict"] == "publish":
                outcome = store.save_event(conn, cand, d)
                store.mark(conn, cand["id"], "extracted", f"{outcome}: {d['reason']}")
                counts[outcome] += 1
            else:
                store.mark(conn, cand["id"], "rejected", f"{d['verdict']}: {d['reason']}")
                counts[d["verdict"]] += 1
            print(f"[{i}/{len(cands)}] {d['verdict']:<17} {d['title'][:40]}")
    print("\n結果:", dict(counts))
    print(f"費用: ${total_cost:.4f}（{len(cands)}件, 1件あたり ${total_cost / max(len(cands), 1):.5f}）")


def run_rules(limit: int | None) -> None:
    """Engine C: structured sources only, keyword rules, no AI."""
    today = datetime.now(JST).date()
    counts = defaultdict(int)
    with connect() as conn:
        cands = [c for c in _new_candidates(conn, None) if c["source_id"] in prefilter.STRUCTURED_SOURCES]
        for cand in cands[:limit] if limit else cands:
            d = rules.classify(dict(cand), today)
            if d["verdict"] == "publish":
                outcome = store.save_event(conn, cand, d)
                store.mark(conn, cand["id"], "extracted", f"{outcome}: {d['reason']}")
                counts[outcome] += 1
            else:
                store.mark(conn, cand["id"], "rejected", f"{d['verdict']}: {d['reason']}")
                counts[d["verdict"]] += 1
    print("結果:", dict(counts))


def recheck() -> None:
    """Re-apply the rules (included open-data orgs, off-target titles, kinds of sport) to everything already stored."""
    from common.config import load_sources

    src = {s["id"]: s for s in load_sources(enabled_only=False)}
    include = set(src["tokyo_opendata"].get("include_orgs") or [])
    counts = defaultdict(int)
    kinds = 0
    with connect() as conn:
        for cand in conn.execute("SELECT * FROM candidates WHERE status IN ('new', 'extracted')").fetchall():
            reason = None
            raw = json.loads(cand["raw_json"] or "{}")
            if rules.entry_period_as_date(cand["source_id"], raw):
                reason = "insufficient_info: 開催日が一覧になく、申込期間を開催日と読み違えていた"
            elif cand["source_id"] == "sportsentry":
                changed = conn.execute(
                    "UPDATE events SET category = 'sports', subcategory = ?1 WHERE candidate_id = ?2 AND subcategory IS NOT ?1",
                    (rules.sportsentry_subcategory(cand["title"] or "", raw.get("sport_category") or ""), cand["id"])).rowcount
                kinds += changed
            if cand["source_id"] == "tokyo_opendata" and include:
                org = json.loads(cand["raw_json"] or "{}").get("org", "")
                if org not in include:
                    reason = f"not_leisure: 区市町村の行政イベント（{org}）"
            if not reason:
                ev = conn.execute("SELECT title FROM events WHERE candidate_id = ?", (cand["id"],)).fetchone()
                # check both: the stored title may have been shortened during extraction
                word = rules.off_target(cand["title"]) or (rules.off_target(ev["title"]) if ev else None)
                if word:
                    reason = f"off_target: 対象層（20〜30代の趣味）の外: {word}"
            if reason:
                conn.execute("DELETE FROM events WHERE candidate_id = ?", (cand["id"],))
                store.mark(conn, cand["id"], "rejected", f"{reason} [recheck]")
                counts[reason.split(":")[0]] += 1
    print("除外:", dict(counts), f"種類の付け直し: {kinds}件")


SCRUB_KEYS = ("description", "summary")


def scrub() -> None:
    """Drop organiser-written text kept from the feeds, so the DB can live in a public repository.

    Only facts (title, dates, venue, address, price, URL) stay. Text was needed only for
    classification, which has already run for every candidate this touches.
    """
    n = 0
    with connect() as conn:
        for cand in conn.execute("SELECT id, raw_json FROM candidates WHERE raw_json IS NOT NULL").fetchall():
            raw = json.loads(cand["raw_json"])
            if any(k in raw for k in SCRUB_KEYS):
                for k in SCRUB_KEYS:
                    raw.pop(k, None)
                conn.execute("UPDATE candidates SET raw_json = ? WHERE id = ?",
                             (json.dumps(raw, ensure_ascii=False), cand["id"]))
                n += 1
    print(f"説明文を消した候補: {n}件")


def compare(n: int, max_cost: float) -> None:
    today = datetime.now(JST).date()
    with connect() as conn:
        cands = [c for c in _new_candidates(conn, n * 2, sample=True)
                 if not prefilter.skip_reason(conn, c, today)][:n]
    rows, cost = [], {"haiku": 0.0, "opus": 0.0}
    for i, cand in enumerate(cands, 1):
        if sum(cost.values()) >= max_cost:
            print(f"予算の上限 ${max_cost} に達したので、{i - 1}件で止めます")
            break
        page, err = _load_page(cand)
        row = {"source": cand["source_id"], "url": cand["url"], "title": cand["title"], "fetch_error": err}
        if not err:
            for key in ("haiku", "opus"):
                res = llm.extract(dict(cand), page, key, today)
                cost[key] += res.cost_usd
                row[key] = res.data
        rows.append(row)
        print(f"[{i}/{len(cands)}] {cand['title'][:50]}")

    out = DATA_DIR / "compare"
    out.mkdir(exist_ok=True)
    stamp = datetime.now(JST).strftime("%Y%m%d-%H%M")
    (out / f"{stamp}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")

    both = [r for r in rows if r.get("haiku") and r.get("opus")]
    agree = {f: sum(r["haiku"][f] == r["opus"][f] for r in both) for f in COMPARE_FIELDS}
    lines = [
        f"# Haiku 5.5 と Opus 5.5 の比較（{stamp}、{len(cands)}件）",
        "",
        f"- 費用: Haiku ${cost['haiku']:.4f} / Opus ${cost['opus']:.4f}",
        f"- 両方の結果がそろった件数: {len(both)}（ページ取得エラー {sum(1 for r in rows if r['fetch_error'])}件）",
        "",
        "| 項目 | 一致した件数 |",
        "|---|---|",
        *[f"| {f} | {agree[f]}/{len(both)} |" for f in COMPARE_FIELDS],
        "",
        "## 結果が食い違った候補",
        "",
        "| 情報源 | 候補 | 項目 | Haiku | Opus |",
        "|---|---|---|---|---|",
    ]
    for r in both:
        for f in COMPARE_FIELDS:
            if r["haiku"][f] != r["opus"][f]:
                lines.append(f"| {r['source']} | [{r['title'][:30]}]({r['url']}) | {f} | {r['haiku'][f]} | {r['opus'][f]} |")
    report = out / f"{stamp}.md"
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nレポート: {report}")
    print(f"費用: Haiku ${cost['haiku']:.4f} / Opus ${cost['opus']:.4f}")


def dry_run(limit: int) -> None:
    today = datetime.now(JST).date()
    with connect() as conn:
        cands = _new_candidates(conn, limit, sample=True)
    for cand in cands:
        page, err = _load_page(cand)
        msg = llm.build_user_message(dict(cand), page, today)
        state = err or ("page ok" if page else "fields only (no page fetch)")
        print(f"- [{cand['source_id']}] {cand['title'][:45]} | {state} | prompt {len(msg)} chars")
    print(f"\nsystem prompt: {len(llm.SYSTEM)} chars")


def main() -> int:
    p = argparse.ArgumentParser(prog="python -m extract")
    p.add_argument("--engine", choices=["api", "rules"], default="api",
                   help="api: Claude API (needs key) / rules: keyword rules for structured sources, free")
    p.add_argument("--model", choices=sorted(llm.MODELS), default="opus")
    p.add_argument("--limit", type=int)
    p.add_argument("--compare", type=int, metavar="N")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--recheck", action="store_true", help="re-apply scope rules to stored events")
    p.add_argument("--scrub", action="store_true", help="remove organiser-written text from stored feed data")
    p.add_argument("--export", type=int, metavar="N", help="write N page-based candidates for Claude Code (engine B)")
    p.add_argument("--import", dest="import_path", metavar="FILE", help="import Claude Code results (engine B)")
    p.add_argument("--max-cost", type=float, default=1.0, help="stop when this many USD have been spent (default 1.0)")
    a = p.parse_args()
    init_db()
    if a.dry_run:
        dry_run(a.limit or 5)
    elif a.recheck:
        recheck()
    elif a.scrub:
        scrub()
    elif a.export:
        queue.export(a.export, _new_candidates)
    elif a.import_path:
        queue.import_results(Path(a.import_path))
    elif a.engine == "rules":
        run_rules(a.limit)
    elif a.compare:
        compare(a.compare, a.max_cost)
    else:
        run(a.model, a.limit, a.max_cost)
    return 0


if __name__ == "__main__":
    sys.exit(main())
