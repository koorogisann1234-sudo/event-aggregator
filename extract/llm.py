"""Claude call: page text -> EventExtraction."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date

import anthropic

from common.config import load_genres
from extract.page import Page
from extract.schema import EventExtraction

MODELS = {
    "opus": "claude-opus-5-5",
    "haiku": "claude-haiku-5-5",
}
# USD per 1M tokens (input, output). Haiku price is for prompts up to 100K tokens.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-haiku-5-5": (0.10, 0.50),
}

def _compact_genres() -> str:
    """Genre table as short lines (id=label, 2 examples) instead of full YAML: fewer tokens per call."""
    g = load_genres()
    lines = ["ジャンル表（category: subcategory=名前(例)）:"]
    for c in g["categories"]:
        subs = ", ".join(f"{s['id']}={s['label']}({'/'.join(s['examples'][:2])})" for s in c["subcategories"])
        lines.append(f"- {c['id']}（{c['label']}）: {subs}")
    lines.append("tags: " + ", ".join(t for group in g["tags"].values() for t in group))
    lines.append("area: " + ", ".join(g["areas"]))
    return "\n".join(lines)


SYSTEM = f"""あなたは首都圏（東京・神奈川・埼玉・千葉）のイベント情報サイトの編集者です。
読者は、週末や仕事帰りの趣味・遊びを探している20〜30代です。
渡されたページ本文から、イベントの事実情報を抜き出し、ジャンルを分類します。

ルール:
- 書かれていない情報は推測せず null にする。日付は YYYY-MM-DD に直す（年が省略されていれば、今日の日付から最も近い未来の年）。
- verdict は次のどれか:
  - publish: 首都圏で開かれる、一般の人が参加・見学できる対面のイベントで、まだ終わっていない
  - not_event: イベントではない（商品発表、お知らせ、広報誌、募集など）
  - out_of_area: 会場が首都圏の外
  - online_only: オンラインだけの開催
  - past: すでに終わっている
  - not_leisure: 業界関係者向けの商談会、行政の相談会・講座、資格講座、営業目的のセミナーなど、余暇の楽しみとは言えないもの
  - off_target: 主な対象が子ども・親子・子育て世代・シニア・介護・福祉の利用者のもの、悩み相談の当事者会、婚活・恋活・出会い目的のもの（20〜30代の趣味探しの読者に合わない）
  - insufficient_info: 日付か会場が分からない
- プレスリリースや二次情報の場合、主催者の公式ページへのリンクがあれば official_url に入れる。
- summary は本文をコピーせず、自分の言葉で80字以内にまとめる。
- area / category / subcategory / tags は、下のジャンル表の id だけを使う。subcategory は category の中から選ぶ。

{_compact_genres()}"""


@dataclass
class Result:
    data: dict | None
    model: str
    input_tokens: int        # uncached
    cache_read_tokens: int   # billed at ~0.1x
    cache_write_tokens: int  # billed at ~1.25x
    output_tokens: int
    stop_reason: str | None

    @property
    def cost_usd(self) -> float:
        pin, pout = PRICES[self.model]
        billed_in = self.input_tokens + 0.1 * self.cache_read_tokens + 1.25 * self.cache_write_tokens
        return (billed_in * pin + self.output_tokens * pout) / 1_000_000


_client: anthropic.Anthropic | None = None


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic()
    return _client


def build_user_message(candidate: dict, page: Page | None, today: date) -> str:
    raw = json.loads(candidate.get("raw_json") or "{}")
    parts = [
        f"今日の日付: {today.isoformat()}",
        f"情報源: {candidate['source_id']}",
        f"候補のURL: {candidate['url']}",
        f"候補のタイトル: {candidate.get('title') or ''}",
        f"情報源が持っていた項目: {json.dumps(raw, ensure_ascii=False)}",
    ]
    if page:
        parts.append(f"ページのタイトル: {page.title}")
        parts.append(f"ページ本文:\n{page.text}")
        # Press releases: offer only outbound links (organiser candidates), capped to save tokens.
        outbound = [(u, t) for u, t in page.links if "prtimes.jp" not in u and "prcdn" not in u][:15]
        if candidate["source_id"] == "prtimes" and outbound:
            parts.append("本文中の外部リンク:\n" + "\n".join(f"- {t} {u}" for u, t in outbound))
    else:
        parts.append("（公式ページなし。上の項目だけで判断する）")
    return "\n\n".join(parts)


def extract(candidate: dict, page: Page | None, model_key: str, today: date) -> Result:
    model = MODELS[model_key]
    kwargs = dict(
        model=model,
        max_tokens=8000,
        system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": build_user_message(candidate, page, today)}],
        output_format=EventExtraction,
        output_config={"effort": "low"},
    )
    if model_key == "opus":
        # On a policy decline, the API re-runs the request on a fallback model in the same call.
        kwargs.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    resp = _get_client().beta.messages.parse(**kwargs)

    data = None
    if resp.stop_reason != "refusal" and resp.parsed_output is not None:
        data = resp.parsed_output.model_dump()
    return Result(
        data=data,
        model=model,
        input_tokens=resp.usage.input_tokens,
        cache_read_tokens=resp.usage.cache_read_input_tokens or 0,
        cache_write_tokens=resp.usage.cache_creation_input_tokens or 0,
        output_tokens=resp.usage.output_tokens,
        stop_reason=resp.stop_reason,
    )
