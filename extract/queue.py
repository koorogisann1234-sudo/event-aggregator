"""Engine B: hand page-based candidates to Claude Code (subscription) via JSONL files.

    python -m extract --export 50            -> data/queue/<stamp>.in.jsonl  (focused page text, no API)
    (Claude Code reads it and writes data/queue/<stamp>.out.jsonl, one EventExtraction per line + "id")
    python -m extract --import data/queue/<stamp>.out.jsonl
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pydantic import ValidationError

from common.config import DATA_DIR
from common.db import connect
from extract import prefilter, store
from extract.page import fetch, focus
from extract.schema import EventExtraction

JST = timezone(timedelta(hours=9))
QUEUE_DIR = DATA_DIR / "queue"


def export(n: int, pick) -> Path:
    today = datetime.now(JST).date()
    QUEUE_DIR.mkdir(exist_ok=True)
    path = QUEUE_DIR / f"{datetime.now(JST).strftime('%Y%m%d-%H%M')}.in.jsonl"
    written = 0
    with connect() as conn:
        cands = [c for c in pick(conn, 100000, sample=True) if c["source_id"] not in prefilter.STRUCTURED_SOURCES]
        with path.open("w", encoding="utf-8") as f:
            for cand in cands:
                if written >= n:
                    break
                reason = prefilter.skip_reason(conn, cand, today)
                if reason:
                    store.mark(conn, cand["id"], "rejected", reason)
                    continue
                try:
                    page = fetch(cand["url"])
                except Exception as e:
                    store.mark(conn, cand["id"], "error", f"{type(e).__name__}: {str(e)[:120]}")
                    continue
                pref = prefilter.prefecture_outside(page.title)
                if pref:
                    store.mark(conn, cand["id"], "rejected", f"out_of_area: ページタイトルが{pref}（AI 不使用）")
                    continue
                if prefilter.online_in_title(page.title):
                    store.mark(conn, cand["id"], "rejected", "online_only: ページタイトルにオンライン開催（AI 不使用）")
                    continue
                raw = json.loads(cand["raw_json"] or "{}")
                item = {
                    "id": cand["id"],
                    "source": cand["source_id"],
                    "url": cand["url"],
                    "title": cand["title"],
                    "feed": {k: (v[:200] if isinstance(v, str) else v) for k, v in raw.items()},
                    "page_title": page.title,
                    "text": focus(page.text),
                }
                if cand["source_id"] == "prtimes":
                    item["links"] = [u for u, _ in page.links if "prtimes.jp" not in u and "prcdn" not in u][:8]
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
                written += 1
    print(f"{written}件を書き出しました: {path}")
    return path


def import_results(path: Path) -> None:
    counts = defaultdict(int)
    with connect() as conn:
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            obj = json.loads(line)
            cid = obj.pop("id")
            try:
                d = EventExtraction.model_validate(obj).model_dump()
            except ValidationError as e:
                counts["invalid"] += 1
                print(f"  line {line_no} (id {cid}): invalid -> {e.errors()[0]['msg']}")
                continue
            cand = conn.execute("SELECT * FROM candidates WHERE id = ?", (cid,)).fetchone()
            if cand is None:
                counts["unknown_id"] += 1
                continue
            d["reason"] = f"[claude-code] {d['reason']}"
            if d["verdict"] == "publish":
                outcome = store.save_event(conn, cand, d)
                store.mark(conn, cid, "extracted", f"{outcome}: {d['reason']}")
                counts[outcome] += 1
            else:
                store.mark(conn, cid, "rejected", f"{d['verdict']}: {d['reason']}")
                counts[d["verdict"]] += 1
    print("結果:", dict(counts))
