"""Tell search engines that take IndexNow (Bing and others; not Google) which pages changed. Standard library only.

    python3 scripts/indexnow.py prepare   # before publishing: compare sitegen/dist with the live site, add the key file
    python3 scripts/indexnow.py submit    # after publishing: send the addresses of the changed pages

The key is only in the INDEXNOW_KEY secret (never in the repository). Without it both steps do nothing.
A page counts as changed when its HTML differs apart from the build time, so an unchanged page is not sent every day.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

DIST = Path(__file__).resolve().parent.parent / "sitegen" / "dist"
LIST = Path(os.environ.get("RUNNER_TEMP") or "/tmp") / "indexnow-urls.json"
ENDPOINT = "https://api.indexnow.org/indexnow"
USER_AGENT = "event-aggregator-bot/0.1 (personal project)"


def _get(url: str) -> str | None:
    """Page text, or None when it does not exist (404)."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def _content(html: str) -> str:
    """HTML without the parts that change on every build (updated time, cache-busting build id)."""
    html = re.sub(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2} 更新", "", html)
    return re.sub(r"\?v=\d{12}", "", html)


def _locs(xml: str) -> list[str]:
    return re.findall(r"<loc>([^<]+)</loc>", xml)


def prepare(key: str) -> None:
    new = _locs((DIST / "sitemap.xml").read_text(encoding="utf-8"))
    site = new[0]  # the first address is the top page
    first_time = (_get(f"{site}{key}.txt") or "").strip() != key  # nothing has been sent with this key yet
    changed = []
    for url in new:
        page = (DIST / url[len(site):] / "index.html").read_text(encoding="utf-8")
        live = None if first_time else _get(url)
        if live is None or _content(live) != _content(page):
            changed.append(url)
    gone = [] if first_time else [u for u in _locs(_get(f"{site}sitemap.xml") or "") if u.startswith(site) and u not in new]
    (DIST / f"{key}.txt").write_text(key, encoding="utf-8")
    LIST.write_text(json.dumps({"site": site, "urls": changed + gone}), encoding="utf-8")
    print(f"IndexNow: {len(new)}ページのうち、変わったのは{len(changed)}ページ、なくなったのは{len(gone)}ページ"
          + ("（初回なので全ページ）" if first_time else ""))


def submit(key: str) -> None:
    data = json.loads(LIST.read_text(encoding="utf-8"))
    site, urls = data["site"], data["urls"]
    if not urls:
        print("IndexNow: 変わったページがないので、送りません")
        return
    for _ in range(12):  # the new deployment can take a moment to be served
        if (_get(f"{site}{key}.txt") or "").strip() == key:
            break
        time.sleep(5)
    else:
        sys.exit("IndexNow: 確認用のファイルが公開サイトで開けないので、送りません")
    body = json.dumps({"host": urlparse(site).netloc, "key": key, "keyLocation": f"{site}{key}.txt", "urlList": urls})
    req = urllib.request.Request(ENDPOINT, data=body.encode(), method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            # 200: received, 202: received and the key is still to be checked
            print(f"IndexNow: {len(urls)}ページを送りました（HTTP {r.status}）")
    except urllib.error.HTTPError as e:
        sys.exit(f"IndexNow: 受け付けられませんでした（HTTP {e.code}）: {e.read().decode('utf-8', 'replace')[:300]}")


if __name__ == "__main__":
    steps = {"prepare": prepare, "submit": submit}
    if len(sys.argv) != 2 or sys.argv[1] not in steps:
        sys.exit(__doc__)
    secret = os.environ.get("INDEXNOW_KEY", "").strip()
    if not secret:
        print("IndexNow: INDEXNOW_KEY がないので、何もしません")
    elif not re.fullmatch(r"[0-9A-Za-z-]{8,128}", secret):
        sys.exit("IndexNow: INDEXNOW_KEY の形が正しくありません")
    else:
        steps[sys.argv[1]](secret)
