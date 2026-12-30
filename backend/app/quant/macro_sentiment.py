"""Macroeconomic analysis and lexicon-based news sentiment engine.

Explicitly separates:
- OBSERVED values (raw indicator values, headline texts, source URLs, timestamps)
- INFERRED interpretations (rule-based tone score, macro regime tags)
Never treats sentiment as proof of price impact, and always distinguishes correlation from causation.
"""

from __future__ import annotations

from typing import Any

POSITIVE_WORDS = {
    "beat", "beats", "surge", "rally", "growth", "profit", "expansion", "upgrade",
    "bullish", "strong", "record", "gain", "gains", "cut", "easing", "approval",
    "dividend", "outperform", "recovery", "optimism",
}
NEGATIVE_WORDS = {
    "miss", "misses", "drop", "plunge", "fall", "loss", "recession", "downgrade",
    "bearish", "weak", "crash", "default", "penalty", "ban", "inflation", "war",
    "sanction", "layoff", "crisis", "warning", "slump", "deficit",
}


def analyze_headline_sentiment(articles: list[dict[str, Any]]) -> dict[str, Any]:
    """Transparent deterministic lexicon sentiment baseline (INFERRED, not factual proof)."""
    if not articles:
        return {
            "status": "INSUFFICIENT_DATA",
            "data_kind": "INFERRED",
            "article_count": 0,
            "message": "INSUFFICIENT DATA — no stored news articles matched this query.",
        }

    scored = []
    pos_count = 0
    neg_count = 0
    neu_count = 0

    for art in articles:
        title = (art.get("title") or "").lower()
        tokens = [t.strip(".,!?:;()[]{}\"'") for t in title.split()]
        pos_hits = sum(1 for t in tokens if t in POSITIVE_WORDS)
        neg_hits = sum(1 for t in tokens if t in NEGATIVE_WORDS)
        raw_score = 0.0
        if pos_hits + neg_hits > 0:
            raw_score = (pos_hits - neg_hits) / (pos_hits + neg_hits)
        if raw_score > 0.15:
            label = "POSITIVE_TONE"
            pos_count += 1
        elif raw_score < -0.15:
            label = "NEGATIVE_TONE"
            neg_count += 1
        else:
            label = "NEUTRAL_TONE"
            neu_count += 1
        scored.append({
            "title": art.get("title"),
            "source_url": art.get("source_url"),
            "published_at": art.get("published_at"),
            "inferred_score": round(raw_score, 3),
            "inferred_label": label,
            "verification_status": art.get("verification_status", "UNVERIFIED"),
        })

    avg_score = sum(s["inferred_score"] for s in scored) / len(scored)
    return {
        "status": "READY",
        "data_kind": "INFERRED",
        "method": "deterministic_financial_lexicon_v1",
        "article_count": len(scored),
        "average_tone_score": round(avg_score, 3),
        "distribution": {
            "positive_tone": pos_count,
            "neutral_tone": neu_count,
            "negative_tone": neg_count,
        },
        "items": scored[:25],
        "disclaimer": (
            "Sentiment scores are INFERRED text heuristics from headlines, NOT verified facts "
            "and NOT proof of causal financial impact."
        ),
    }


def summarize_macro_snapshot(indicators: list[dict[str, Any]]) -> dict[str, Any]:
    """Group latest observed economic indicators by series without conflating correlation & causation."""
    if not indicators:
        return {
            "status": "INSUFFICIENT_DATA",
            "data_kind": "OBSERVED",
            "series_count": 0,
            "message": "INSUFFICIENT DATA — connect World Bank, IMF, or FRED in Data Centre to ingest macroeconomic series.",
            "series": [],
        }

    latest_by_series: dict[str, dict[str, Any]] = {}
    for row in indicators:
        key = f"{row['provider']}:{row['series_id']}"
        cur = latest_by_series.get(key)
        if cur is None or str(row["observation_date"]) > str(cur["observation_date"]):
            latest_by_series[key] = row

    return {
        "status": "READY",
        "data_kind": "OBSERVED",
        "series_count": len(latest_by_series),
        "series": sorted(latest_by_series.values(), key=lambda x: (x.get("country", ""), x.get("category", ""), x.get("title", ""))),
        "disclosure": "Macro indicators update on official publication schedules (monthly/quarterly/annual), not per second. Macroeconomic correlation does not imply direct equity causation.",
    }
