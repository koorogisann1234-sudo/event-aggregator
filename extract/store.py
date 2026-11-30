"""Write extraction results: events table + candidate status."""
from __future__ import annotations

import json
import re
import sqlite3

from common.config import load_sources

DISCOVERY_SOURCES = {s["id"] for s in load_sources(enabled_only=False) if s.get("role") == "discovery"}


def _norm(s: str | None) -> str:
    return re.sub(r"[\s　「」『』【】()（）・,，、。!！?？]", "", (s or "").lower())


def mark(conn: sqlite3.Connection, candidate_id: int, status: str, note: str) -> None:
    conn.execute("UPDATE candidates SET status = ?, note = ? WHERE id = ?", (status, note, candidate_id))


def save_event(conn: sqlite3.Connection, cand: sqlite3.Row, data: dict) -> str:
    """Insert one extracted event. Returns 'saved' or 'duplicate'."""
    official = data.get("official_url") or cand["url"]
    # Second-hand sources count as verified only when the organiser's page was identified.
    verified = 0 if cand["source_id"] in DISCOVERY_SOURCES and not data.get("official_url") else 1

    if conn.execute("SELECT 1 FROM events WHERE official_url = ?", (official,)).fetchone():
        return "duplicate"
    key = (_norm(data["title"]), data.get("start_date"), _norm(data.get("venue")))
    for row in conn.execute(
        "SELECT title, venue FROM events WHERE start_date IS ?", (data.get("start_date"),)
    ):
        if (_norm(row["title"]), key[1], _norm(row["venue"])) == key:
            return "duplicate"

    conn.execute(
        """INSERT INTO events (candidate_id, title, start_date, end_date, time_text, venue, address,
               area, price, entry, deadline, category, subcategory, tags, official_url, source_id,
               summary, verified)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            cand["id"], data["title"], data.get("start_date"), data.get("end_date"),
            data.get("time_text"), data.get("venue"), data.get("address"), data.get("area"),
            data.get("price_text"),
            next((t for t in data["tags"] if t in ("no_reservation", "reservation", "lottery")), None),
            data.get("deadline"), data.get("category"), data.get("subcategory"),
            json.dumps(data["tags"], ensure_ascii=False), official, cand["source_id"],
            data.get("summary"), verified,
        ),
    )
    return "saved"
