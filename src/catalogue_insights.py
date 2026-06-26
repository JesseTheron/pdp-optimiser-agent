"""Loads catalogue_baseline.json and computes feature correlations and opportunity scores."""

import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from src.deterministic_scorer import score_deterministic
from src.extractor import extract

logger = logging.getLogger(__name__)

BASELINE_PATH = Path("output/catalogue_baseline.json")
INSIGHTS_PATH = Path("output/catalogue_insights.json")
NEW_LAUNCH_THRESHOLD = 15
RECENT_REVIEW_DAYS = 90

FEATURE_KEYS = [
    "has_video",
    "has_faq",
    "has_schema",
    "subscription_available",
    "image_count_gte_5",
    "tier_assigned",
    "has_dietary_badges",
    "has_bnpl",
    "cross_sell_present",
    "recent_review",
]

# dim-h criteria that count as hygiene (H1, price, subscription) — excluded from optimisation
_HYGIENE_CRITERIA = {
    "H1 contains product name",
    "Price is visible",
    "Subscription option is visible",
}


def _is_recent(date_str: str | None) -> bool:
    """Return True if date_str is within RECENT_REVIEW_DAYS of today."""
    if not date_str:
        return False
    try:
        parsed = datetime.strptime(date_str[:10], "%Y-%m-%d").date()
        return (date.today() - parsed) <= timedelta(days=RECENT_REVIEW_DAYS)
    except (ValueError, TypeError):
        return False


def _feature_presence(product: dict, page_data: dict) -> dict[str, bool]:
    """Compute 10-feature presence dict from baseline + freshly scraped page_data."""
    return {
        "has_video": bool(page_data.get("has_video")),
        "has_faq": bool(page_data.get("has_faq")),
        "has_schema": bool(page_data.get("has_schema")),
        "subscription_available": bool(product.get("subscription_available")),
        "image_count_gte_5": (product.get("image_count") or 0) >= 5,
        "tier_assigned": product.get("tier") is not None,
        "has_dietary_badges": bool(page_data.get("dietary_badges")),
        "has_bnpl": bool(page_data.get("bnpl_mentioned")),
        "cross_sell_present": (page_data.get("cross_sell_count") or 0) > 0,
        "recent_review": _is_recent(page_data.get("latest_review_date")),
    }


def _hygiene_and_optimisation(page_data: dict) -> tuple[int, int, int]:
    """Return (hygiene_score, optimisation_score, optimisation_max) from dim-h checks."""
    checks = score_deterministic("h", page_data)
    hygiene = 0
    opt_met = 0
    opt_max = 0
    for c in checks:
        name = c.get("criterion", "")
        met = c.get("result") == "MET"
        is_hygiene = any(h.lower() in name.lower() for h in _HYGIENE_CRITERIA)
        if is_hygiene:
            if met:
                hygiene += 1
        else:
            opt_max += 1
            if met:
                opt_met += 1
    return hygiene, opt_met, opt_max


def _opportunity_tier(wilson: float, opt_score: int, opt_max: int, new_launch: bool) -> str:
    """Return opportunity quadrant label."""
    if new_launch:
        return "NEW_LAUNCH"
    opt_ratio = opt_score / opt_max if opt_max > 0 else 0.0
    if wilson >= 0.6 and opt_ratio >= 0.6:
        return "BRAND_HERO"
    if wilson >= 0.6 and opt_ratio < 0.6:
        return "HIDDEN_GEM"
    if wilson < 0.6 and opt_ratio >= 0.6:
        return "TRAFFIC_WASTER"
    return "DEAD_ZONE"


def _compute_feature_correlations(products: list[dict]) -> list[dict]:
    """Compute Wilson-score lift for each feature. Returns list sorted by abs(lift) desc."""
    correlations = []
    for key in FEATURE_KEYS:
        with_vals = [p["wilson_score"] for p in products if p.get(key)]
        without_vals = [p["wilson_score"] for p in products if not p.get(key)]
        mean_with = sum(with_vals) / len(with_vals) if with_vals else 0.0
        mean_without = sum(without_vals) / len(without_vals) if without_vals else 0.0
        lift = round(mean_with - mean_without, 4)
        correlations.append({
            "feature": key,
            "products_with": len(with_vals),
            "mean_wilson_with": round(mean_with, 4),
            "products_without": len(without_vals),
            "mean_wilson_without": round(mean_without, 4),
            "wilson_lift": lift,
        })
    correlations.sort(key=lambda x: abs(x["wilson_lift"]), reverse=True)
    return correlations


def _health_summary(products: list[dict]) -> dict[str, int]:
    """Compute catalogue-level health summary counts."""
    return {
        "total_products": len(products),
        "new_launches": sum(1 for p in products if p.get("new_launch_flag")),
        "social_proof_risk": sum(
            1 for p in products
            if p.get("social_proof_flag") in ("CRITICAL", "LOW")
        ),
        "no_tier": sum(
            1 for p in products
            if p.get("tier") is None and not p.get("new_launch_flag")
        ),
        "no_video": sum(1 for p in products if not p.get("has_video")),
        "stale_products": sum(1 for p in products if p.get("stale_flag")),
        "cross_sell_gaps": sum(1 for p in products if not p.get("cross_sell_present")),
        "priority_products": sum(
            1 for p in products if p.get("opportunity_tier") == "DEAD_ZONE"
        ),
    }


def build_catalogue_insights(refresh: bool = False) -> dict:
    """Compute feature correlations and opportunity rankings from catalogue baseline.

    refresh=True forces a re-scrape of all products for deterministic fields.
    Returns insights dict. Saves to output/catalogue_insights.json.
    """
    if not BASELINE_PATH.exists():
        raise FileNotFoundError(
            f"{BASELINE_PATH} not found — run: python run.py --catalogue"
        )
    with open(BASELINE_PATH, encoding="utf-8") as f:
        baseline: list[dict] = json.load(f)

    if not refresh and INSIGHTS_PATH.exists():
        try:
            with open(INSIGHTS_PATH, encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            logger.warning("Failed to load insights cache: %s — rebuilding", exc)

    enriched: list[dict] = []
    total = len(baseline)
    for i, product in enumerate(baseline):
        url = product.get("url", "")
        logger.info("Scraping %d/%d: %s", i + 1, total, url)
        try:
            # lightweight=True skips review AJAX pagination (~217 requests for 103 products).
            # TODO: enable full pagination here once per-product review caching is in place,
            # or replace with a Magento/analytics API feed in production.
            page_data = extract(url, lightweight=True)
        except Exception as exc:
            logger.warning("Failed to scrape %s: %s — using baseline fields only", url, exc)
            page_data = {}

        features = _feature_presence(product, page_data)
        hygiene, opt_score, opt_max = _hygiene_and_optimisation({**product, **page_data})
        new_launch = (product.get("review_count") or 0) < NEW_LAUNCH_THRESHOLD
        wilson = product.get("wilson_score") or 0.0
        stale = (
            wilson > 0.6
            and not _is_recent(page_data.get("latest_review_date"))
        )
        tier = _opportunity_tier(wilson, opt_score, opt_max, new_launch)

        enriched.append({
            **product,
            **features,
            "hygiene_score": hygiene,
            "optimisation_score": opt_score,
            "optimisation_max": opt_max,
            "new_launch_flag": new_launch,
            "stale_flag": stale,
            "opportunity_tier": tier,
        })

    correlations = _compute_feature_correlations(enriched)
    health = _health_summary(enriched)

    insights: dict[str, Any] = {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "health_summary": health,
        "feature_correlations": correlations,
        "products": enriched,
    }

    INSIGHTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(INSIGHTS_PATH, "w", encoding="utf-8") as f:
        json.dump(insights, f, indent=2, ensure_ascii=False)

    return insights


def get_insights() -> dict:
    """Load cached insights. Build if not present."""
    if INSIGHTS_PATH.exists():
        try:
            with open(INSIGHTS_PATH, encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            logger.warning("Failed to load insights: %s — rebuilding", exc)
    return build_catalogue_insights()
