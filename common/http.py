"""Polite HTTP client: fixed User-Agent and a minimum delay between requests to the same host."""
from __future__ import annotations

import time
from functools import lru_cache
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

USER_AGENT = "event-aggregator-bot/0.1 (personal project)"
DEFAULT_DELAY = 2.0  # seconds between requests to one host (robots.txt Crawl-delay may raise this)

_client = httpx.Client(
    headers={"User-Agent": USER_AGENT},
    timeout=30,
    follow_redirects=True,
)
_last_request: dict[str, float] = {}


def get(url: str, *, delay: float = DEFAULT_DELAY, **kwargs) -> httpx.Response:
    host = urlparse(url).netloc
    wait = _last_request.get(host, 0) + delay - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    try:
        resp = _client.get(url, **kwargs)
    finally:
        _last_request[host] = time.monotonic()
    resp.raise_for_status()
    return resp


@lru_cache(maxsize=256)
def _robots(origin: str) -> RobotFileParser | None:
    rp = RobotFileParser()
    try:
        resp = _client.get(f"{origin}/robots.txt")
    except httpx.HTTPError:
        return None
    if resp.status_code >= 400:
        return None  # no robots.txt -> no restrictions declared
    rp.parse(resp.text.splitlines())
    return rp


def allowed(url: str) -> bool:
    """True when robots.txt permits our User-Agent to fetch the URL."""
    p = urlparse(url)
    rp = _robots(f"{p.scheme}://{p.netloc}")
    return rp is None or rp.can_fetch(USER_AGENT, url)


def crawl_delay(url: str) -> float:
    p = urlparse(url)
    rp = _robots(f"{p.scheme}://{p.netloc}")
    d = rp.crawl_delay(USER_AGENT) if rp else None
    return max(DEFAULT_DELAY, float(d)) if d else DEFAULT_DELAY


def decode(content: bytes) -> str:
    """Japanese open data comes as UTF-8 (with/without BOM) or Shift_JIS."""
    for enc in ("utf-8-sig", "cp932"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")
