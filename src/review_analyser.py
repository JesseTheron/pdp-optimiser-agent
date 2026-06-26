"""Runs Claude NLP on review text from a single product's page_data."""

import json
import logging
import re
import time
from pathlib import Path
from typing import Any

import anthropic
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

CACHE_DIR = Path("output/review_cache")
CACHE_MAX_AGE_DAYS = 7
MODEL = "claude-sonnet-4-6"
MAX_TOKENS = 2048

_EMPTY_RESULT: dict[str, Any] = {
    "status": "no_reviews",
    "themes": [],
    "sentiment": None,
    "claim_review_gaps": [],
    "top_complaints": [],
    "top_praise": [],
}

_PROMPT_TEMPLATE = """\
You are analysing customer reviews for a sports nutrition product page.

PRODUCT CLAIMS (from the page):
{claims_json}

CUSTOMER REVIEWS ({count} reviews):
{reviews_text}

Return JSON only:
{{
  "sentiment": "positive|mixed|negative",
  "top_praise": [list of 3 most praised aspects, each a short phrase],
  "top_complaints": [list of 3 most common complaints, each a short phrase],
  "themes": [list of up to 5 recurring themes across reviews],
  "claim_review_gaps": [
    {{
      "claim": "exact claim from page",
      "review_evidence": "what reviews actually say about this",
      "gap": "brief description of discrepancy, or null if claim is supported"
    }}
  ],
  "review_velocity_note": "string — note if reviews appear concentrated in one period or spread over time"
}}

Flag only genuine gaps — if a claim is supported by reviews, gap should be null.\
"""


def _url_slug(url: str) -> str:
    """Return a filesystem-safe slug from a URL."""
    return re.sub(r"[^a-z0-9]", "-", url.lower().split("//")[-1]).strip("-")[:80]


def _cache_path(page_data: dict) -> Path:
    """Return the cache file path for a given page_data dict."""
    slug = _url_slug(page_data.get("url", "unknown"))
    return CACHE_DIR / f"{slug}.json"


def _cache_is_fresh(path: Path) -> bool:
    """Return True if the cache file exists and is within max age."""
    if not path.exists():
        return False
    try:
        age_days = (time.time() - path.stat().st_mtime) / 86400
        return age_days < CACHE_MAX_AGE_DAYS
    except OSError:
        return False


def analyse_reviews(page_data: dict) -> dict:
    """Extract themes, sentiment, and claim-review gaps from review text.

    Returns an empty result dict if structured reviews/review_texts are absent or empty.
    """
    structured_reviews = page_data.get("reviews") or []
    review_texts: list[str] = [
        r.get("body", "").strip()
        for r in structured_reviews
        if isinstance(r, dict) and r.get("body")
    ]
    if not review_texts:
        review_texts = page_data.get("review_texts") or []
    if not review_texts:
        return dict(_EMPTY_RESULT)

    cache_p = _cache_path(page_data)
    if _cache_is_fresh(cache_p):
        try:
            with open(cache_p, encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            logger.warning("Failed to read review cache %s: %s", cache_p, exc)

    claims = page_data.get("claims") or []
    claims_json = json.dumps(claims[:15], ensure_ascii=False)
    reviews_text = "\n\n".join(f"[{i+1}] {r}" for i, r in enumerate(review_texts))
    prompt = _PROMPT_TEMPLATE.format(
        claims_json=claims_json,
        count=len(review_texts),
        reviews_text=reviews_text,
    )

    try:
        client = anthropic.Anthropic()
        response = client.messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text.strip()
        # Strip markdown code fences if present
        if raw.startswith("```"):
            raw = re.sub(r"^```[a-z]*\n?", "", raw).rstrip("`").strip()
        result: dict = json.loads(raw)
    except Exception as exc:
        logger.warning("Review analysis API call failed: %s", exc)
        return {"status": "error", "error": str(exc)}

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        with open(cache_p, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
    except Exception as exc:
        logger.warning("Failed to write review cache %s: %s", cache_p, exc)

    return result
