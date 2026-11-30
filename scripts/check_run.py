"""Fail (exit 1) when a source errored or returned nothing in the last collection run.

Run after the site is deployed, so a broken source never blocks the update but still
turns the GitHub Actions run red (GitHub then emails the repository owner).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPORT = Path(__file__).resolve().parent.parent / "data" / "last_run.json"


def main() -> int:
    if not REPORT.exists():
        print("last_run.json がありません（収集が動いていない可能性）")
        return 1
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    bad = {k: v for k, v in report["sources"].items() if v["status"] in ("error", "empty")}
    for k, v in report["sources"].items():
        mark = "NG" if k in bad else "ok"
        print(f"[{mark}] {k}: {v['message']}")
    if bad:
        print(f"\n要確認: {', '.join(bad)}（サイトの構造変更や一時的な障害の可能性）")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
