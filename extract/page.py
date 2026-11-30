"""Fetch a candidate's page and reduce it to plain text for the model."""
from __future__ import annotations

import re
from dataclasses import dataclass
from html import unescape

from common import http

MAX_CHARS = 4000  # event facts (date, venue, price) are near the top of most pages; halves input tokens

_DROP_BLOCKS = re.compile(
    r"<(script|style|noscript|svg|nav|header|footer|form|iframe)\b.*?</\1>", re.S | re.I
)
_META = re.compile(r'<meta[^>]+(?:name|property)="(description|og:title|og:description)"[^>]+content="([^"]*)"', re.I)
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)
_LINK = re.compile(r'<a[^>]+href="(https?://[^"]+)"[^>]*>(.*?)</a>', re.S | re.I)
_ANCHOR = re.compile(r"<a\b[^>]*>.*?</a>", re.S | re.I)


@dataclass
class Page:
    url: str
    title: str
    text: str
    links: list[tuple[str, str]]  # (url, anchor text) - lets the model point at the organiser's page


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", s))).strip()


_FACT = re.compile(
    r"(\d{1,2}月\d{1,2}日|\d{4}[./年-]\d{1,2}[./月-]\d{1,2}|会期|日時|開催日|期間|会場|場所|住所|料金|入場|参加費|観覧料|無料|申込|予約|定員|開館時間|\d{1,2}:\d{2})"
)


def focus(text: str, limit: int = 1500, window: int = 90) -> str:
    """Keep the opening lines plus short windows around date/venue/price words (token saving)."""
    head = text[:400]
    spans: list[tuple[int, int]] = []
    for m in _FACT.finditer(text, 400):
        s, e = max(400, m.start() - window), min(len(text), m.end() + window)
        if spans and s <= spans[-1][1]:
            spans[-1] = (spans[-1][0], e)
        else:
            spans.append((s, e))
    out = head
    for s, e in spans:
        piece = " … " + text[s:e]
        if len(out) + len(piece) > limit:
            break
        out += piece
    return out


def fetch(url: str) -> Page:
    if not http.allowed(url):
        raise PermissionError(f"robots.txt disallows {url}")
    html = http.decode(http.get(url, delay=http.crawl_delay(url)).content)

    title = _clean(_TITLE.search(html).group(1)) if _TITLE.search(html) else ""
    meta = " / ".join(f"{k}: {unescape(v)}" for k, v in _META.findall(html))
    body = _DROP_BLOCKS.sub(" ", html)
    links = [(u, _clean(t)[:60]) for u, t in _LINK.findall(body)]
    # Menus and footers are mostly links; event facts rarely are. Dropping anchor text cuts noise a lot.
    text = _clean(_ANCHOR.sub(" ", body))
    if meta:
        text = f"[meta] {meta}\n{text}"
    return Page(url=url, title=title, text=text[:MAX_CHARS], links=links[:80])
