"""Run collectors.

    python -m collectors            # run all enabled sources
    python -m collectors --list     # show sources and whether a collector exists
    python -m collectors -s prtimes # run one source
    python -m collectors --race-details  # only refresh スポーツエントリー race pages (Mac only)
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import pkgutil
import sys
from datetime import datetime, timezone

import collectors
from collectors.base import REGISTRY, Candidate, SkipSource, save_candidates
from common.config import DATA_DIR, load_sources
from common.db import init_db

# Import every collector module so its @register decorators run.
for _m in pkgutil.iter_modules(collectors.__path__):
    if _m.name not in ("base", "__main__"):
        importlib.import_module(f"collectors.{_m.name}")


RUN_REPORT = DATA_DIR / "last_run.json"  # read by scripts/check_run.py to flag broken sources


def run_source(source: dict) -> dict:
    """Run one collector; keep whatever was collected before an error."""
    fn = REGISTRY.get(source["id"])
    if fn is None:
        return {"status": "skip", "message": "collector not implemented yet (skip)"}
    if source.get("local_only") and os.getenv("GITHUB_ACTIONS") == "true":
        # The site refuses cloud IPs; we respect that instead of working around it.
        return {"status": "skip", "message": "skip: クラウドからのアクセスを拒否されるため、Mac からの実行のみ"}
    found, error = [], None
    try:
        for c in fn(source):
            found.append(c)
    except SkipSource as e:
        return {"status": "skip", "message": f"skip: {e}"}
    except Exception as e:
        error = e
    n = save_candidates(found)
    msg = f"{len(found)} found, {n} new"
    if error:
        return {"status": "error", "found": len(found), "new": n,
                "message": f"{msg}, ERROR after partial results: {error!r}"}
    return {"status": "empty" if not found else "ok", "found": len(found), "new": n, "message": msg}


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m collectors")
    parser.add_argument("--list", action="store_true", help="list sources")
    parser.add_argument("-s", "--source", help="run only this source id")
    parser.add_argument("--add-urls", metavar="FILE",
                        help="add candidates found by web search: one 'url<TAB>title<TAB>query' per line")
    parser.add_argument("--race-details", action="store_true",
                        help="read the スポーツエントリー race pages (fee, start, entry status) of the races on the site")
    args = parser.parse_args()

    init_db()
    if args.race_details:
        from collectors.sports_peatix import update_race_details, upcoming_race_urls
        print(f"- race pages read: {update_race_details(set(upcoming_race_urls()))}")
        return 0
    if args.add_urls:
        found = []
        for line in open(args.add_urls, encoding="utf-8"):
            parts = line.rstrip("\n").split("\t")
            if parts and parts[0].startswith("http"):
                found.append(Candidate(source_id="web_search", url=parts[0],
                                       title=parts[1] if len(parts) > 1 else "",
                                       raw={"query": parts[2] if len(parts) > 2 else ""}))
        print(f"- web_search: {len(found)} found, {save_candidates(found)} new")
        return 0
    sources = load_sources(enabled_only=not args.list)

    if args.list:
        for s in sources:
            impl = "implemented" if s["id"] in REGISTRY else "todo"
            flag = "on " if s.get("enabled") else "off"
            print(f"[{flag}] {s['rating']} {s['id']:<16} {s['kind']:<10} {impl:<12} {s['name']}")
        return 0

    if args.source:
        sources = [s for s in sources if s["id"] == args.source]
        if not sources:
            print(f"unknown or disabled source: {args.source}", file=sys.stderr)
            return 1

    report = {"run_at": datetime.now(timezone.utc).isoformat(), "sources": {}}
    for s in sources:
        r = run_source(s)
        report["sources"][s["id"]] = r
        print(f"- {s['id']}: {r['message']}", flush=True)
    if not args.source:
        RUN_REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
