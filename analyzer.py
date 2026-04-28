import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed

import anthropic
from dotenv import load_dotenv

load_dotenv()

_client = None


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is not None:
        return _client
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        try:
            import streamlit as st
            api_key = st.secrets.get("ANTHROPIC_API_KEY")
        except Exception:
            pass
    _client = anthropic.Anthropic(api_key=api_key)
    return _client

_SYSTEM = (
    "You are a senior product analyst specializing in mobile app review intelligence. "
    "You extract structured, accurate insights from user reviews to help product and CX teams."
)

_TOPICS = [
    "UI/UX", "App Performance", "App Stability/Crashes", "Loading Speed",
    "Customer Support", "Delivery Speed", "Food Quality", "Pricing & Offers",
    "Payment & Checkout", "Search & Discovery", "Notifications", "Account & Login",
    "New Features", "Missing Features", "Other",
]


def classify_sentiments(reviews: list, on_progress=None) -> dict:
    """Returns {review_id: {sentiment, score}} for all reviews. Batches run in parallel."""
    results = {}
    batch_size = 100  # larger batches = fewer round-trips
    batches = [reviews[i:i + batch_size] for i in range(0, len(reviews), batch_size)]
    completed = 0

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(_classify_batch, b): i for i, b in enumerate(batches)}
        for future in as_completed(futures):
            completed += 1
            if on_progress:
                on_progress(completed, len(batches))
            results.update(future.result())

    return results


def _classify_batch(batch: list) -> dict:
    lines = "\n\n".join(
        f"ID:{r['review_id']} | Stars:{r['rating']} | {(r.get('content') or '')[:300]}"
        for r in batch
    )
    prompt = (
        "For each review below return a JSON array of objects with keys:\n"
        '- "id": the review ID after "ID:"\n'
        '- "sentiment": one of "positive", "neutral", "negative"\n'
        '- "score": float 0.0–10.0\n\n'
        f"Reviews:\n{lines}\n\n"
        "Return ONLY a valid JSON array. No explanation."
    )

    msg = _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=2048,
        system=[{"type": "text", "text": _SYSTEM, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": prompt}],
    )

    try:
        raw = msg.content[0].text.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        items = json.loads(raw)
        return {item["id"]: {"sentiment": item["sentiment"], "score": float(item["score"])} for item in items}
    except Exception:
        return {
            r["review_id"]: {
                "sentiment": (
                    "positive" if r["rating"] >= 4 else
                    "negative" if r["rating"] <= 2 else "neutral"
                ),
                "score": float(r["rating"]) * 2.0,
            }
            for r in batch
        }


def analyze_topics(reviews: list, app_name: str) -> dict:
    sample = reviews[:300]
    content = "\n".join(
        f"[{(r.get('sentiment') or 'neutral').upper()} | {r.get('rating', '?')}★] {(r.get('content') or '')[:200]}"
        for r in sample
    )

    prompt = (
        f"Analyze these {app_name} app reviews and identify the top 8–10 recurring themes.\n\n"
        "For each theme return a JSON object with:\n"
        '- "topic": short name'
        f" (use from this list if applicable: {', '.join(_TOPICS)})\n"
        '- "count": estimated number of reviews mentioning it (integer)\n'
        '- "sentiment": dominant sentiment "positive", "neutral", or "negative"\n'
        '- "positive_pct": approximate % positive mentions (0–100)\n'
        '- "negative_pct": approximate % negative mentions (0–100)\n'
        '- "key_insight": one sharp, specific sentence about this theme\n\n'
        f"Reviews sample:\n{content[:8000]}\n\n"
        "Return ONLY a valid JSON array of topic objects."
    )

    msg = _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=2048,
        messages=[{"role": "user", "content": prompt}],
    )

    try:
        raw = msg.content[0].text.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        return {"topics": json.loads(raw)}
    except Exception:
        return {"topics": []}


def generate_executive_summary(app_name: str, stats: dict, topics: dict, reviews: list) -> str:
    positives = [r['content'][:200] for r in reviews if r.get('sentiment') == 'positive'][:6]
    negatives = [r['content'][:200] for r in reviews if r.get('sentiment') == 'negative'][:6]

    topic_text = "\n".join(
        f"- {t['topic']}: {t.get('key_insight', '')} ({t.get('positive_pct', 0):.0f}% positive)"
        for t in topics.get("topics", [])
    )

    prompt = f"""You are a senior product analyst. Write a comprehensive executive summary for {app_name}.

METRICS:
- Reviews analyzed: {stats['total']}
- Avg rating: {stats['avg_rating']:.2f}/5
- Sentiment: {stats['pct_positive']:.1f}% positive | {stats['pct_neutral']:.1f}% neutral | {stats['pct_negative']:.1f}% negative
- AI Sentiment Score: {stats['avg_sentiment_score']:.1f}/10

TOPIC ANALYSIS:
{topic_text}

SAMPLE POSITIVE REVIEWS:
{chr(10).join(f'• {p}' for p in positives)}

SAMPLE NEGATIVE REVIEWS:
{chr(10).join(f'• {n}' for n in negatives)}

Write a structured report using these exact sections in markdown:

## Overall Health Assessment
(2–3 sentences, data-driven)

## 🟢 Key Strengths
(4–5 specific bullet points backed by review data)

## 🔴 Critical Issues & Pain Points
(4–5 specific bullet points with frequency/impact)

## 💡 Product Team Recommendations
(3–4 actionable items, each tagged with priority: **High** / **Medium** / **Low**)

## 🎯 CX Team Action Items
(3–4 immediate actions to improve customer experience)

## ⚠️ Watch List
(2–3 emerging trends or risks to monitor)

Be specific, data-driven, and actionable. Reference actual review themes and frequencies."""

    msg = _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=3000,
        messages=[{"role": "user", "content": prompt}],
    )
    return msg.content[0].text
