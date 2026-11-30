"""Output schema for extraction. Allowed genre / tag / area values come from config/genres.yaml."""
from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field, create_model

from common.config import load_genres

G = load_genres()
CATEGORY_IDS = tuple(c["id"] for c in G["categories"])
SUBCATEGORY_IDS = tuple(s["id"] for c in G["categories"] for s in c["subcategories"])
TAG_IDS = tuple(t for group in G["tags"].values() for t in group)
AREA_IDS = tuple(G["areas"])

Verdict = Literal[
    "publish", "not_event", "out_of_area", "online_only", "past", "not_leisure", "off_target", "insufficient_info"
]


class _Base(BaseModel):
    verdict: Verdict = Field(description="publish only for an in-person leisure event in the Tokyo area that has not ended")
    reason: str = Field(description="one short sentence explaining the verdict (Japanese)")
    title: str = Field(description="event name as written by the organiser, without dates or decoration")
    start_date: Optional[str] = Field(description="YYYY-MM-DD, null if not stated")
    end_date: Optional[str] = Field(description="YYYY-MM-DD; same as start_date for one-day events; null if not stated")
    time_text: Optional[str] = Field(description="opening hours as written, e.g. '10:00-17:00'")
    venue: Optional[str]
    address: Optional[str]
    price_text: Optional[str] = Field(description="price as written, e.g. '無料', '一般 1,800円'")
    deadline: Optional[str] = Field(description="application deadline YYYY-MM-DD, null if none")
    official_url: Optional[str] = Field(
        description="organiser's own page for this event if the text links to one (needed for press releases); otherwise null"
    )
    summary: str = Field(description="what happens at the event in your own words, Japanese, max 80 characters, no copying")


def build_model():
    """Pydantic model with the genre/tag/area enums baked in (so structured outputs enforces them)."""
    return create_model(
        "EventExtraction",
        __base__=_Base,
        area=(Optional[Literal[AREA_IDS]], Field(description="null if outside the Tokyo area or unknown")),
        category=(Optional[Literal[CATEGORY_IDS]], ...),
        subcategory=(Optional[Literal[SUBCATEGORY_IDS]], ...),
        tags=(List[Literal[TAG_IDS]], Field(description="all tags that clearly apply")),
    )


EventExtraction = build_model()
