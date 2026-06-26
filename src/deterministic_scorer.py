"""Scores rubric criteria that are directly assessable from extracted page data fields.

Called before Claude API calls to pre-score binary/checkable criteria,
reducing hallucination risk on facts already determined by the extractor.
"""

import logging
import json
from typing import Any

logger = logging.getLogger(__name__)

TRUST_SIGNAL_TYPES: dict[str, list[str]] = {
    "guarantee_badge": ["guarantee", "money back"],
    "security_badge": ["secure checkout", "ssl", "protected"],
    "return_policy": ["return policy", "returns", "refund"],
    "free_shipping": ["free delivery", "free shipping"],
    "certification": ["b corp", "certified", "certification"],
    "made_in_uk": ["made in uk", "manufactured in uk", "uk made"],
    "subscription_saving": ["subscription", "subscribe & save", "save 15%", "auto-delivery"],
}
TRUST_SIGNAL_CEILING = 3
PAGESPEED_MOBILE_THRESHOLD = 80

SITE_WIDE_SIGNALS = [
    "500 million",
    "500m shakes",
    "50,000 trustpilot",
    "2.5 million customers",
    "50,000 reviews",
]

REVIEW_THRESHOLD = 50


def _social_proof_signal_text(page_data: dict) -> str:
    """Return searchable social proof text from body copy and structured extraction."""
    extras = page_data.get("social_proof_extras") or {}
    try:
        extras_text = json.dumps(extras, ensure_ascii=False)
    except TypeError:
        extras_text = str(extras)
    return f"{page_data.get('body_text') or ''} {extras_text}".lower()


def _review_maturity_check(page_data: dict) -> tuple[str, str, float]:
    """MET if review_count >= 50, or if site-wide signals compensate for low count."""
    count = page_data.get("review_count")
    if count is None:
        return "NOT_MET", "review_count not found in extraction", 0
    if count >= REVIEW_THRESHOLD:
        return "MET", f"review_count: {count} (above {REVIEW_THRESHOLD}-review credibility threshold)", 2
    social_text = _social_proof_signal_text(page_data)
    found = next((s for s in SITE_WIDE_SIGNALS if s in social_text), None)
    extras = page_data.get("social_proof_extras") or {}
    if not found and extras.get("trustpilot_present"):
        found = "trustpilot aggregate proof"
    if found:
        return "MET", f"review_count: {count} (below threshold) but site-wide signal present: '{found}'", 2
    return (
        "NOT_MET",
        f"review_count: {count} — below {REVIEW_THRESHOLD}-review threshold with no compensating site-wide social proof",
        0,
    )


def _site_wide_social_proof_check(page_data: dict) -> tuple[str, str, float]:
    """MET if count >= threshold (N/A) or if site-wide signals present in body text."""
    count = page_data.get("review_count")
    if count is not None and count >= REVIEW_THRESHOLD:
        return "MET", f"review_count {count} >= {REVIEW_THRESHOLD} — site-wide signal not required at this maturity", 2
    social_text = _social_proof_signal_text(page_data)
    found = next((s for s in SITE_WIDE_SIGNALS if s in social_text), None)
    extras = page_data.get("social_proof_extras") or {}
    if not found and extras.get("trustpilot_present"):
        found = "trustpilot aggregate proof"
    if found:
        return "MET", f"Site-wide signal found: '{found}'", 2
    return (
        "NOT_MET",
        "No site-wide social proof found — 500m shakes, 50k Trustpilot, 2.5m customers absent from body text",
        0,
    )


def _h1_name_check(page_data: dict) -> tuple[str, str, float]:
    """MET if H1 is present."""
    h1 = page_data.get("h1")
    if h1:
        snippet = h1[:70] + ("..." if len(h1) > 70 else "")
        return "MET", f"H1 found: '{snippet}'", 1
    return "NOT_MET", "H1 not found in page source", 0


def _price_visible_check(page_data: dict) -> tuple[str, str, float]:
    """MET if price field was extracted."""
    price = page_data.get("price")
    if price:
        return "MET", f"price: {price}", 1
    return "NOT_MET", "price not found in page source", 0


def _subscription_check(page_data: dict) -> tuple[str, str, float]:
    """PARTIALLY_MET if subscription is available (saving amount needs visual verification)."""
    if page_data.get("subscription_available"):
        return (
            "PARTIALLY_MET",
            "subscription_available: True — subscription present on page; saving amount cannot be verified from source HTML alone",
            1,
        )
    return "NOT_MET", "subscription_available: False — no subscription option detected", 0


def _cost_per_serving_check(page_data: dict) -> tuple[str, str, float]:
    """MET if price_per_serving was extracted from page text."""
    pps = page_data.get("price_per_serving")
    if pps is not None:
        return "MET", f"price_per_serving: £{pps:.2f} detected in page text", 2
    return "NOT_MET", "price_per_serving: not found — no per-serving cost detected in page text", 0


def _default_variant_check(page_data: dict) -> tuple[str, str, float]:
    """Assesses whether default variant selection creates sticker shock."""
    has_multi = page_data.get("has_multiple_sizes", False)
    pps = page_data.get("price_per_serving")
    size_count = page_data.get("size_options_count", 0)
    price = page_data.get("price", "unknown")
    variant_prices = page_data.get("variant_prices", [])
    if not has_multi:
        return "MET", "Single variant product — default selection concern not applicable", 2
    if pps is not None:
        return (
            "PARTIALLY_MET",
            (
                f"Multiple variants detected ({size_count} options, variant prices: {variant_prices}). "
                f"Per-serving cost visible (£{pps:.2f}), which mitigates sticker shock. "
                f"Displayed price: {price}. Cannot determine if default selection is optimal without visual check."
            ),
            1,
        )
    return (
        "NOT_MET",
        (
            f"Multiple variants ({size_count} options) but no per-serving cost shown. "
            f"Displayed price {price} may create sticker shock with no value context. "
            f"Variant prices detected: {variant_prices}."
        ),
        0,
    )


# Maps (dim_id, criterion_key_phrase) → checker function
# criterion_key_phrase must be an exact match to the criterion text in the rubric JSON
_CHECKS: dict[str, list[tuple[str, Any]]] = {
    "c": [
        (
            "Product tier (BLACK / GOLD / PLATINUM Innovation) displayed if applicable",
            lambda pd: (
                ("MET", f"Tier '{pd['tier']}' detected in page content", 2)
                if pd.get("tier")
                else ("NOT_MET", "No tier designation found — AI Greens has no tier; flag for tier assignment consideration", 0)
            ),
        ),
    ],
    "d": [
        (
            "PW's 3-month review lag acknowledged as context where review count is low",
            lambda pd: (
                ("MET", f"review_count: {pd.get('review_count')} — below {REVIEW_THRESHOLD}, lag context applied", 1)
                if (pd.get("review_count") is not None and pd["review_count"] < REVIEW_THRESHOLD)
                else ("MET", f"review_count: {pd.get('review_count', 'N/A')} — above threshold, criterion N/A", 1)
            ),
        ),
    ],
    "e": [
        (
            "Review count display appropriate to the product's social proof maturity",
            _review_maturity_check,
        ),
        (
            "Site-wide social proof present when on-page review count is below credibility threshold",
            _site_wide_social_proof_check,
        ),
    ],
    "f": [
        (
            "Schema.org Product markup present in source",
            lambda pd: (
                ("MET", "has_schema: True, 'Product' in schema_types", 1)
                if (pd.get("has_schema") and "Product" in pd.get("schema_types", []))
                else ("NOT_MET", f"has_schema: {pd.get('has_schema')}, schema_types: {pd.get('schema_types', [])}", 0)
            ),
        ),
        (
            "FAQ section present with conversational question format",
            lambda pd: (
                ("MET", "has_faq: True — FAQ section detected", 1)
                if pd.get("has_faq")
                else ("NOT_MET", "has_faq: False — no FAQ section detected in page source", 0)
            ),
        ),
        (
            "FAQ schema markup present",
            lambda pd: (
                ("MET", "'FAQPage' found in schema_types", 1)
                if "FAQPage" in pd.get("schema_types", [])
                else ("NOT_MET", f"schema_types: {pd.get('schema_types', [])} — FAQPage schema not present", 0)
            ),
        ),
    ],
    "h": [
        # h1 — above-fold completeness
        (
            "Product name visible above fold (desktop)",
            _h1_name_check,
        ),
        (
            "Price visible above fold (desktop)",
            _price_visible_check,
        ),
        # h2 — information hierarchy
        (
            "FAQ section present with product-specific questions (not generic brand FAQ)",
            lambda pd: (
                ("MET", "has_faq: True — FAQ section detected", 1)
                if pd.get("has_faq")
                else ("NOT_MET", "has_faq: False — no FAQ section detected", 0)
            ),
        ),
        # h3 — CTA and value communication
        (
            "Subscription option visible on PDP with saving amount stated",
            _subscription_check,
        ),
        (
            "Cost per serving shown explicitly on PDP",
            _cost_per_serving_check,
        ),
        (
            "Default variant selection presents the most accessible or best-value entry point — not the most expensive total price",
            _default_variant_check,
        ),
        # h4 — visual content
        (
            "Minimum 5 images in gallery",
            lambda pd: (
                ("MET", f"image_count: {pd.get('image_count', 0)} (>= 5)", 1)
                if pd.get("image_count", 0) >= 5
                else ("NOT_MET", f"image_count: {pd.get('image_count', 0)} — below minimum 5 for effective visual storytelling", 0)
            ),
        ),
        (
            "Video present on page (gallery, embedded, or background)",
            lambda pd: (
                ("MET", "has_video: True", 2)
                if pd.get("has_video")
                else (
                    "NOT_MET",
                    "has_video: False — PW facility walkthrough video on /about-us could be embedded at zero production cost",
                    0,
                )
            ),
        ),
        # h5 — trust signals and social proof
        (
            "Review display appropriate to maturity: count shown only if >= 50, site-wide proof substituted if below",
            _review_maturity_check,
        ),
    ],
}


def _trust_signal_ceiling(page_data: dict[str, Any]) -> dict[str, Any]:
    """Check 17: flag if more than 3 trust signal types detected (Baymard ceiling effect)."""
    body = (page_data.get("body_text") or "").lower()
    found: list[str] = []
    if page_data.get("review_count") is not None and page_data.get("star_rating") is not None:
        found.append("review_stars")
    for signal_type, patterns in TRUST_SIGNAL_TYPES.items():
        if any(p in body for p in patterns):
            found.append(signal_type)
    count = len(found)
    base = {"check": "trust_signal_ceiling", "value": count, "threshold": TRUST_SIGNAL_CEILING}
    if count > TRUST_SIGNAL_CEILING:
        return {**base, "result": "WARNING",
                "detail": f"{count} trust signal types detected — Baymard data shows >{TRUST_SIGNAL_CEILING} types can reduce conversion vs. 1-{TRUST_SIGNAL_CEILING}"}
    if count > 0:
        return {**base, "result": "PASS",
                "detail": f"{count} trust signal type(s) detected — within optimal 1-{TRUST_SIGNAL_CEILING} range"}
    return {**base, "result": "FAIL", "detail": "No trust signal types detected on page"}


def _return_policy_on_pdp(page_data: dict[str, Any]) -> dict[str, Any]:
    """Check 18: flag if return/refund language is absent from product page (Baymard: 60% of shoppers look for it)."""
    body = (page_data.get("body_text") or "").lower()
    keywords = ["return", "refund", "money back", "guarantee"]
    if any(k in body for k in keywords):
        return {"check": "return_policy_on_pdp", "result": "PASS",
                "detail": "Return policy language found in page content"}
    return {"check": "return_policy_on_pdp", "result": "FAIL",
            "detail": "No return policy language detected on PDP — 60% of shoppers look for this specifically on the product page (Baymard)"}


def _pagespeed_mobile_check(page_data: dict[str, Any]) -> dict[str, Any]:
    """Check 19: flag if Google PageSpeed mobile score < 80 (direct conversion penalty on mobile)."""
    score = page_data.get("pagespeed_mobile")
    base = {"check": "pagespeed_mobile", "threshold": PAGESPEED_MOBILE_THRESHOLD}
    if score is None:
        return {**base, "result": "SKIPPED", "detail": "PageSpeed API unavailable — check was skipped", "value": None}
    value = int(score)
    if value < PAGESPEED_MOBILE_THRESHOLD:
        return {**base, "result": "WARNING", "value": value,
                "detail": f"Mobile PageSpeed score {value} — below {PAGESPEED_MOBILE_THRESHOLD} threshold (conversion penalty range for supplement brands; 70%+ of purchases happen on mobile)"}
    return {**base, "result": "PASS", "value": value,
            "detail": f"Mobile PageSpeed score {value} — above {PAGESPEED_MOBILE_THRESHOLD} threshold"}


def run_checks(page_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Run all standalone commercial uplift checks. Returns a list of check result dicts."""
    return [
        _trust_signal_ceiling(page_data),
        _return_policy_on_pdp(page_data),
        _pagespeed_mobile_check(page_data),
    ]


def score_deterministic(dim_id: str, page_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Return pre-scored criteria for a dimension from page_data fields, or [] if none apply."""
    checks = _CHECKS.get(dim_id, [])
    if not checks:
        return []
    results: list[dict[str, Any]] = []
    for criterion_text, checker in checks:
        try:
            result, evidence, points = checker(page_data)
            results.append({
                "criterion": criterion_text,
                "result": result,
                "evidence": evidence,
                "points_awarded": points,
                "source": "deterministic",
            })
        except Exception as exc:
            logger.warning("Deterministic check failed for %s / '%.40s': %s", dim_id, criterion_text, exc)
    return results
