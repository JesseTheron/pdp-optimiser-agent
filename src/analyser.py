"""Runs 11 parallel Claude API calls, one per evaluation dimension."""

import json
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import anthropic
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

from src.deterministic_scorer import score_deterministic
from src.critic import run_critic
from src._json_repair import _repair_and_parse
from src.tracker import get_few_shot_examples, _extract_category

load_dotenv()

logger = logging.getLogger(__name__)

RUBRICS_DIR = Path("data/rubrics")
BENCHMARKS_PATH = Path("data/benchmarks/dtc_supplement.json")
PDP_STANDARDS_PATH = Path("data/pw_pdp_standards.json")
MODEL = "claude-sonnet-4-6"
MAX_TOKENS = 8192
REQUEST_TIMEOUT = 15
AMAZON_CACHE_PATH = Path("output/amazon_lookup_cache.json")
AMAZON_FAILURE_TTL_HOURS = 24
AMAZON_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-GB,en;q=0.9",
}

DIMENSION_IDS = ["a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k"]


def _amazon_unavailable(reason: str) -> dict:
    """Return structured Amazon unavailable data for the dimension-j prompt."""
    return {
        "available": False,
        "status": "unavailable",
        "source": "amazon_search_scrape",
        "reason": reason,
        "production_fix": "Use a PW SKU/ASIN marketplace map or Amazon Selling Partner API feed.",
    }


def _load_amazon_cache() -> dict:
    """Load cached Amazon lookup failures."""
    if not AMAZON_CACHE_PATH.exists():
        return {}
    try:
        with open(AMAZON_CACHE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _cache_amazon_failure(cache_key: str, reason: str) -> None:
    """Cache an Amazon lookup failure to avoid repeated blocked public search scrapes."""
    cache = _load_amazon_cache()
    cache[cache_key] = {"reason": reason, "fetched_at": datetime.now(timezone.utc).isoformat()}
    AMAZON_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(AMAZON_CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2)


def _cached_amazon_failure(cache_key: str) -> Optional[dict]:
    """Return a fresh cached Amazon failure if one exists."""
    entry = _load_amazon_cache().get(cache_key)
    if not entry:
        return None
    try:
        fetched = datetime.fromisoformat(entry["fetched_at"])
        age_hours = (datetime.now(timezone.utc) - fetched.replace(tzinfo=timezone.utc)).total_seconds() / 3600
        if age_hours < AMAZON_FAILURE_TTL_HOURS:
            return _amazon_unavailable(entry.get("reason", "Cached Amazon lookup failure"))
    except Exception:
        return None
    return None

DIMENSION_PROMPT = """You are a conversion optimisation specialist reviewing a DTC supplement
product page for The Protein Works (PW), a UK sports nutrition and wellness brand serving
customers from competitive athletes to everyday health-conscious buyers.

DIMENSION: {dimension_name}
RUBRIC:
{rubric_json}

BRAND CONTEXT:
{brand_context_json}

BRAND VOICE PROFILE:
{brand_voice_json}

BENCHMARKS:
{benchmark_data}

PAGE CONTENT:
---
{page_text}
---

{extra_context}

Instructions:
1. EVALUATE each criterion in the rubric individually.
   Some rubrics have a flat "criteria" list. Others (dimension h) have "sub_areas" each
   containing their own "criteria" list. Evaluate every criterion in every sub_area.
   For each criterion, determine: MET, PARTIALLY_MET, or NOT_MET.
   Quote directly from the page as evidence. If no evidence exists, write: "not found on page".
   For visual criteria (images, layout) where source-only assessment is limited, reduce
   confidence and note the limitation - do not guess.

2. CALCULATE the score using this formula:
   - MET criterion = full points value
   - PARTIALLY_MET = half points value
   - NOT_MET = 0 points
   score = (sum of points awarded) / (sum of all possible points) * 10
   Round to one decimal place.
   For sub_area rubrics (dimension h): calculate each sub-area score independently,
   then average the sub-area scores for the overall dimension score.
   Do NOT estimate or guess the score - derive it from the criteria above.

   IMPORTANT: If the rubric contains pw_context, known_errors, or specific PW-known facts,
   use these when evaluating. For example: if pw_context states that a product has no tier
   designation, flag this in your evaluation - do not mark it as "not found on page" without noting
   why it matters. If pw_context identifies a specific factual error on the page (e.g. wrong job title,
   stale metric), flag it as a recommendation even if it is not a rubric criterion.
   Use CATEGORY PDP STANDARDS as directional product-page standards for this category.
   Do not treat prototype PDP standards as legal requirements; compliance rules still govern legal risk.

3. State your confidence 0.0-1.0.
   Reduce confidence if you cannot access images, layout, or above-fold state.
   If confidence < 0.6, explain why in uncertainty_reason.
   If a rubric criterion includes confidence_cap, do not report confidence above that cap
   when that criterion is PARTIALLY_MET or NOT_MET.
   Use category_applicability to decide whether a criterion is relevant to this product category.
   If a criterion is not applicable, mark it MET with evidence "not applicable to this category"
   and do not create a recommendation for it.

4. Write a concise marketer-facing recommendation list.
   Do not write one recommendation for every failed criterion by default. Merge related
   NOT_MET/PARTIALLY_MET criteria into a single action where the same marketer or owner
   would implement them together.
   Return at most 6 recommendations for this dimension. Prefer the few actions most likely
   to improve conversion, clarity, compliance confidence, or measurable performance.
   Each recommendation must quote directly from the page as evidence.
   If no page quote exists, evidence = "[not found on page]".
   Do not invent claims. Do not describe images you cannot see.
   Keep recommendation copy tight:
   - title: 8 words or fewer
   - detail: 45 words or fewer, written as one practical action
   - evidence: 160 characters or fewer
   - no background theory, no multi-paragraph explanation
   If a failed criterion is low value, leave it in criteria_evaluation only.

5. Return structured JSON only - no commentary outside the JSON.
   Escape all special characters inside string values.

Return this exact structure:
{{
  "dimension": "{dim_id}",
  "score": <float 0-10, derived from rubric calculation>,
  "confidence": <float 0.0-1.0>,
  "uncertainty_reason": <string or null>,
  "criteria_evaluation": [
    {{
      "criterion": "<criterion text>",
      "result": "<MET|PARTIALLY_MET|NOT_MET>",
      "evidence": "<direct quote or 'not found on page'>",
      "points_awarded": <float>
    }}
  ],
  "recommendations": [
    {{
      "rec_id": "{dim_id}-01",
      "title": "<short action title>",
      "detail": "<specific actionable recommendation>",
      "evidence": "<direct quote from page or [not found on page]>",
      "impact": "<low|medium|high>",
      "effort": "<low|medium|high>",
      "priority": "<P0|P1|P2|P3|P4>"
    }}
  ]
}}"""


def _load_rubric(dim_id: str) -> dict:
    """Load rubric JSON for a dimension."""
    path = RUBRICS_DIR / f"{dim_id}.json"
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        logger.warning("Could not load rubric %s: %s", dim_id, exc)
        return {"dimension_id": dim_id, "name": dim_id, "criteria": []}


def _load_benchmarks() -> dict:
    """Load DTC benchmark data."""
    try:
        with open(BENCHMARKS_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        logger.warning("Could not load benchmarks: %s", exc)
        return {}


def _standards_category(category: str) -> str:
    """Map tracker category labels to PDP standards category labels."""
    mapping = {
        "protein": "protein_powder",
        "greens": "greens_superfood",
        "vitamins": "vitamins_supplements",
        "omega": "vitamins_supplements",
        "weight-management": "protein_powder",
        "amino-acids": "protein_powder",
        "pre-workout": "vitamins_supplements",
        "sleep": "vitamins_supplements",
        "recovery": "vitamins_supplements",
    }
    return mapping.get(category, category)


def _load_pdp_standards_for_prompt(category: str) -> dict[str, Any]:
    """Load a compact category-relevant PDP standards slice for prompt context."""
    try:
        with open(PDP_STANDARDS_PATH, encoding="utf-8") as f:
            standards = json.load(f)
    except Exception as exc:
        logger.warning("Could not load PDP standards: %s", exc)
        return {}

    standards_category = _standards_category(category)
    category_data = standards.get("categories", {}).get(standards_category, {})
    applicable = []
    for standard in standards.get("structured_standards", []):
        categories = standard.get("category_applicability", [])
        if standards_category in categories or category in categories:
            applicable.append({
                "id": standard.get("id"),
                "target_standard": standard.get("target_standard"),
                "severity": standard.get("severity"),
                "related_dimensions": standard.get("related_dimensions", []),
                "recommended_action": standard.get("recommended_action"),
            })

    return {
        "source": standards.get("source"),
        "usage_note": standards.get("usage_note"),
        "category": standards_category,
        "category_notes": {
            "review_maturity": category_data.get("review_maturity"),
            "tier_note": category_data.get("tier_note"),
            "cro_notes": category_data.get("cro_notes"),
        },
        "applicable_standards": applicable[:8],
    }


def _rubric_confidence_caps(rubric: dict[str, Any]) -> dict[str, float]:
    """Return criterion text -> confidence_cap from a rubric, including sub-areas."""
    caps: dict[str, float] = {}

    def collect(criteria: list[dict[str, Any]]) -> None:
        for item in criteria:
            criterion = item.get("criterion")
            cap = item.get("confidence_cap")
            if criterion and isinstance(cap, (int, float)):
                caps[criterion] = float(cap)

    collect(rubric.get("criteria", []))
    for sub_area in rubric.get("sub_areas", []):
        collect(sub_area.get("criteria", []))
    return caps


def _apply_confidence_caps(result: dict[str, Any], rubric: dict[str, Any]) -> dict[str, Any]:
    """Reduce result confidence when unmet criteria have rubric-defined confidence caps."""
    caps = _rubric_confidence_caps(rubric)
    if not caps:
        return result

    active_caps: list[tuple[str, float]] = []
    for item in result.get("criteria_evaluation", []):
        criterion = item.get("criterion")
        outcome = str(item.get("result", "")).upper()
        cap = caps.get(criterion)
        if cap is not None and outcome in {"PARTIALLY_MET", "NOT_MET"}:
            active_caps.append((criterion, cap))

    if not active_caps:
        return result

    current = float(result.get("confidence", 0.5) or 0.5)
    cap_value = min(cap for _, cap in active_caps)
    if current <= cap_value:
        return result

    result["confidence"] = cap_value
    reason = result.get("uncertainty_reason")
    capped = "; ".join(criterion for criterion, _ in active_caps[:3])
    cap_note = f"Confidence capped at {cap_value:.2f} by rubric due to limited evidence for: {capped}."
    result["uncertainty_reason"] = f"{reason} {cap_note}".strip() if reason else cap_note
    return result


_PROMPT_SIGNAL_FIELDS = [
    "url", "product_name", "meta_title", "meta_description", "h1", "h2s",
    "price", "was_price", "review_count", "star_rating", "tier", "image_count",
    "has_video", "has_faq", "has_schema", "schema_types", "subscription_available",
    "word_count", "has_multiple_sizes", "size_options_count", "variant_prices",
    "price_per_serving", "latest_review_date", "review_velocity",
    "review_age_distribution", "reviews_scraped", "reviews_paginated",
    "reviews_source", "cta_info", "schema_completeness", "hreflang",
    "urgency_signals", "guarantee", "free_delivery", "certifications",
    "has_qa_section", "social_proof_extras", "flavour_count",
    "size_variant_count", "dietary_badges", "bnpl_mentioned",
    "cross_sell_count", "pagespeed_mobile",
]


def prompt_signal_coverage(page_data: dict) -> dict[str, list[str]]:
    """Return prompt coverage for extracted page_data fields."""
    prompt_fields = set(_PROMPT_SIGNAL_FIELDS) | {"body_text"}
    return {
        "covered": sorted(k for k in page_data if k in prompt_fields),
        "not_covered": sorted(k for k in page_data if k not in prompt_fields),
    }


def _append_signal(parts: list[str], label: str, page_data: dict, key: str) -> None:
    """Append a compact structured signal if it has useful content."""
    value = page_data.get(key)
    if value in (None, "", [], {}):
        return
    if isinstance(value, (dict, list)):
        value_s = json.dumps(value, ensure_ascii=False)
    else:
        value_s = str(value)
    if len(value_s) > 700:
        value_s = value_s[:700] + "... [truncated]"
    parts.append(f"{label}: {value_s}")


def _page_text_for_prompt(page_data: dict) -> str:
    """Build a compact page text representation for the prompt."""
    parts = []
    if page_data.get("product_name"):
        parts.append(f"PRODUCT NAME: {page_data['product_name']}")
    if page_data.get("meta_title"):
        parts.append(f"META TITLE: {page_data['meta_title']}")
    if page_data.get("meta_description"):
        parts.append(f"META DESCRIPTION: {page_data['meta_description']}")
    if page_data.get("h1"):
        parts.append(f"H1: {page_data['h1']}")
    if page_data.get("h2s"):
        parts.append("H2s: " + " | ".join(page_data["h2s"][:10]))
    parts.append(f"PRICE: {page_data.get('price', 'not found')}")
    parts.append(f"WAS PRICE: {page_data.get('was_price', 'not found')}")
    parts.append(f"REVIEW COUNT: {page_data.get('review_count', 'not found')}")
    parts.append(f"STAR RATING: {page_data.get('star_rating', 'not found')}")
    parts.append(f"TIER: {page_data.get('tier', 'not specified')}")
    parts.append(f"IMAGE COUNT: {page_data.get('image_count', 0)}")
    parts.append(f"HAS VIDEO: {page_data.get('has_video', False)}")
    parts.append(f"HAS FAQ: {page_data.get('has_faq', False)}")
    parts.append(f"HAS SCHEMA: {page_data.get('has_schema', False)}")
    parts.append(f"SCHEMA TYPES: {', '.join(page_data.get('schema_types', []))}")
    parts.append(f"SUBSCRIPTION AVAILABLE: {page_data.get('subscription_available', False)}")
    parts.append(f"WORD COUNT: {page_data.get('word_count', 0)}")
    parts.append(f"HAS MULTIPLE SIZES: {page_data.get('has_multiple_sizes', False)}")
    parts.append(f"SIZE OPTIONS COUNT: {page_data.get('size_options_count', 0)}")
    if page_data.get("variant_prices"):
        parts.append(f"VARIANT PRICES DETECTED: {page_data['variant_prices']}")
    if page_data.get("price_per_serving"):
        parts.append(f"PRICE PER SERVING (cheapest detected): £{page_data['price_per_serving']}")
    structured_parts: list[str] = []
    for label, key in [
        ("LATEST REVIEW DATE", "latest_review_date"),
        ("REVIEW VELOCITY", "review_velocity"),
        ("REVIEW AGE DISTRIBUTION", "review_age_distribution"),
        ("REVIEWS SCRAPED", "reviews_scraped"),
        ("REVIEWS PAGINATED", "reviews_paginated"),
        ("REVIEWS SOURCE", "reviews_source"),
        ("CTA INFO", "cta_info"),
        ("SCHEMA COMPLETENESS", "schema_completeness"),
        ("HREFLANG MARKETS", "hreflang"),
        ("URGENCY SIGNALS", "urgency_signals"),
        ("GUARANTEE", "guarantee"),
        ("FREE DELIVERY", "free_delivery"),
        ("CERTIFICATIONS", "certifications"),
        ("HAS Q&A SECTION", "has_qa_section"),
        ("SOCIAL PROOF EXTRAS", "social_proof_extras"),
        ("FLAVOUR COUNT", "flavour_count"),
        ("SIZE VARIANT COUNT", "size_variant_count"),
        ("DIETARY BADGES", "dietary_badges"),
        ("BNPL MENTIONED", "bnpl_mentioned"),
        ("CROSS-SELL COUNT", "cross_sell_count"),
        ("PAGESPEED MOBILE", "pagespeed_mobile"),
    ]:
        _append_signal(structured_parts, label, page_data, key)
    if structured_parts:
        parts.append("\nSTRUCTURED EXTRACTION SIGNALS:\n" + "\n".join(structured_parts))
    body = (page_data.get("body_text") or "")[:6000]
    if body:
        parts.append(f"\nBODY TEXT (first 6000 chars):\n{body}")
    return "\n".join(parts)


def _scrape_amazon(product_name: str) -> dict:
    """Lightweight scrape of Amazon UK search results for price and review data."""
    query = re.sub(r"[^\w\s]", "", product_name).strip()
    cache_key = query.lower()
    cached_failure = _cached_amazon_failure(cache_key)
    if cached_failure:
        return cached_failure

    try:
        url = f"https://www.amazon.co.uk/sk={query.replace(' ', '+')}"
        r = requests.get(url, headers=AMAZON_HEADERS, timeout=REQUEST_TIMEOUT)
        if r.status_code in (429, 503):
            reason = "Amazon blocked/rate-limited public search scrape"
            _cache_amazon_failure(cache_key, reason)
            logger.warning("Amazon comparison unavailable; continuing without marketplace data.")
            return _amazon_unavailable(reason)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        first = soup.find("div", attrs={"data-component-type": "s-search-result"})
        if not first:
            return {
                "available": False,
                "status": "not_found",
                "source": "amazon_search_scrape",
                "note": "No Amazon results found from public search scrape",
                "production_fix": "Use a canonical PW SKU/ASIN marketplace map rather than search matching.",
            }
        price_tag = first.find(class_=re.compile(r"a-price-whole"))
        frac_tag = first.find(class_=re.compile(r"a-price-fraction"))
        price = None
        if price_tag:
            price_str = price_tag.get_text(strip=True)
            frac = frac_tag.get_text(strip=True) if frac_tag else "00"
            price = f"£{price_str}{frac}"
        rating_tag = first.find(class_=re.compile(r"a-icon-alt"))
        review_tag = first.find(attrs={"aria-label": re.compile(r"[\d,]+ ratings", re.I)})
        rating = None
        if rating_tag:
            m = re.search(r"([\d.]+)\s*out of", rating_tag.get_text())
            if m:
                rating = float(m.group(1))
        review_count = None
        if review_tag:
            m = re.search(r"([\d,]+)", review_tag.get("aria-label", ""))
            if m:
                review_count = int(m.group(1).replace(",", ""))
        return {
            "available": True,
            "status": "ok",
            "source": "amazon_search_scrape",
            "price": price,
            "star_rating": rating,
            "review_count": review_count,
        }
    except Exception as exc:
        reason = "Amazon comparison unavailable from public search scrape"
        _cache_amazon_failure(cache_key, reason)
        logger.debug("Amazon scrape failed for %s: %s", product_name, exc)
        logger.warning("Amazon comparison unavailable; continuing without marketplace data.")
        return _amazon_unavailable(reason)


def _call_claude(prompt: str) -> dict:
    """Make a single Claude API call and return parsed JSON."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY not set")
    client = anthropic.Anthropic(api_key=api_key)
    message = client.messages.create(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = message.content[0].text.strip()
    json_match = re.search(r"\{[\s\S]*\}", raw)
    if json_match:
        raw = json_match.group(0)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return _repair_and_parse(raw)


def _extract_product_category(page_data: dict[str, Any]) -> str:
    """Extract product category from URL slug for few-shot example matching."""
    return _extract_category(page_data.get("url", ""))


def _format_prior_examples(dim_id: str, category: str, examples: dict) -> str:
    """Format accepted/rejected feedback examples as a PRIOR EXAMPLES prompt block."""
    dim_name = DIMENSION_IDS[DIMENSION_IDS.index(dim_id)] if dim_id in DIMENSION_IDS else dim_id
    lines = [
        f"PRIOR EXAMPLES FOR THIS DIMENSION ({dim_name}) + CATEGORY ({category}):",
        "",
    ]
    if examples.get("accepted"):
        lines.append("ACCEPTED:")
        for ex in examples["accepted"]:
            rec_text = ex.get("original_recommendation", "")[:200]
            ev = ex.get("evidence", "")[:120]
            why = ex.get("edited_version") or "accepted as written"
            lines.append(f'- Recommendation: "{rec_text}"')
            if ev:
                lines.append(f'  Evidence: "{ev}"')
            lines.append(f"  Why it was accepted: {why}")
        lines.append("")
    if examples.get("rejected"):
        lines.append("REJECTED:")
        for ex in examples["rejected"]:
            rec_text = ex.get("original_recommendation", "")[:200]
            reason = ex.get("reject_reason", "no reason given")
            lines.append(f'- Recommendation: "{rec_text}"')
            lines.append(f"  Reason rejected: {reason}")
        lines.append("")
    lines.append("Use these to calibrate tone, specificity, and what this team considers actionable.")
    return "\n".join(lines)


def run_single_dimension(
    dim_id: str,
    page_data: dict[str, Any],
    brand_context: dict[str, Any],
    brand_voice: dict[str, Any],
    comparator_data: Optional[dict] = None,
    verbose: bool = False,
) -> dict[str, Any]:
    """Run a single dimension analysis and return a result dict."""
    rubric = _load_rubric(dim_id)
    benchmarks = _load_benchmarks()
    page_text = _page_text_for_prompt(page_data)
    product_category = _extract_product_category(page_data)
    pdp_standards = _load_pdp_standards_for_prompt(product_category)

    extra_context = (
        f"PRODUCT CATEGORY: {product_category}\n"
        f"CATEGORY PDP STANDARDS:\n{json.dumps(pdp_standards, indent=2)}\n"
    )
    if dim_id == "i":
        if not comparator_data:
            return {
                "dimension": dim_id,
                "score": 0,
                "confidence": 0,
                "uncertainty_reason": "No comparator URL provided -- dimension i requires --compare flag",
                "recommendations": [],
            }
        extra_context += "\nCOMPARATOR PAGE:\n" + _page_text_for_prompt(comparator_data)

    if dim_id == "j":
        product_name = page_data.get("product_name", "")
        amazon_data = _scrape_amazon(product_name)
        extra_context += f"\nAMAZON UK DATA:\n{json.dumps(amazon_data, indent=2)}"

    pre_scored = score_deterministic(dim_id, page_data)
    pre_scored_section = ""
    if pre_scored:
        pre_scored_section = (
            "\nPRE-EVALUATED CRITERIA (scored from extracted page data - accept as ground truth, do not re-evaluate):\n"
            + json.dumps(pre_scored, indent=2)
            + "\n\nCopy these results directly into your criteria_evaluation output with source='deterministic'."
            + " Evaluate only the criteria NOT listed above.\n"
        )

    prompt = DIMENSION_PROMPT.format(
        dimension_name=rubric.get("name", dim_id),
        dim_id=dim_id,
        rubric_json=json.dumps(rubric, indent=2),
        brand_context_json=json.dumps(brand_context, indent=2),
        brand_voice_json=json.dumps(brand_voice, indent=2),
        benchmark_data=json.dumps(benchmarks, indent=2),
        page_text=page_text,
        extra_context=extra_context + pre_scored_section,
    )

    few_shot = get_few_shot_examples(dim_id, product_category)
    if few_shot.get("accepted") or few_shot.get("rejected"):
        prompt += "\n\n" + _format_prior_examples(dim_id, product_category, few_shot)

    if verbose:
        print(f"\n=== PROMPT dim={dim_id} (first 2000 chars) ===")
        print(prompt[:2000])
        print("===\n")

    try:
        result = _call_claude(prompt)
        result.setdefault("dimension", dim_id)
        result.setdefault("score", 0)
        result.setdefault("confidence", 0.5)
        result.setdefault("recommendations", [])
        return _apply_confidence_caps(result, rubric)
    except Exception as exc:
        logger.warning("Dimension %s analysis failed: %s", dim_id, exc)
        return {
            "dimension": dim_id,
            "score": 0,
            "confidence": 0,
            "uncertainty_reason": str(exc),
            "error": str(exc),
            "recommendations": [],
        }


def run_all_dimensions(
    page_data: dict[str, Any],
    brand_context: dict[str, Any],
    brand_voice: dict[str, Any],
    comparator_data: Optional[dict] = None,
    verbose: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run all 11 dimension analyses in parallel.

    Returns (dimension_results, critic_report).
    """
    results: list[Optional[dict]] = [None] * len(DIMENSION_IDS)
    with ThreadPoolExecutor(max_workers=11) as executor:
        futures = {
            executor.submit(
                run_single_dimension,
                dim_id,
                page_data,
                brand_context,
                brand_voice,
                comparator_data,
                verbose,
            ): i
            for i, dim_id in enumerate(DIMENSION_IDS)
        }
        for future in as_completed(futures):
            idx = futures[future]
            try:
                results[idx] = future.result()
            except Exception as exc:
                dim_id = DIMENSION_IDS[idx]
                logger.warning("Dimension %s executor error: %s", dim_id, exc)
                results[idx] = {
                    "dimension": dim_id,
                    "score": 0,
                    "confidence": 0,
                    "error": str(exc),
                    "recommendations": [],
                }
    dimension_results = [r for r in results if r is not None]
    critic_report = run_critic(page_data, dimension_results)
    return dimension_results, critic_report
