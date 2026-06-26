"""Scrapes a single PW PDP URL and returns a structured dict."""

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

import requests
from bs4 import BeautifulSoup

from src._extractor_helpers import (
    _check_schema_completeness,
    _compute_review_age_distribution,
    _detect_bnpl,
    _detect_free_delivery,
    _detect_guarantee,
    _detect_qa_section,
    _detect_social_proof_extras,
    _detect_urgency_signals,
    _extract_certifications,
    _extract_cross_sell_count,
    _extract_cta_info,
    _extract_dietary_badges,
    _extract_hreflang,
    _fetch_pagespeed_mobile,
    _extract_flavour_count,
    _extract_latest_review_date,
    _extract_review_texts,
    _extract_size_variant_count,
    _extract_variant_options,
    fetch_paginated_reviews,
)

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-GB,en;q=0.9",
}
REQUEST_TIMEOUT = 15

CLAIM_KEYWORDS = [
    "protein", "vitamin", "mineral", "energy", "immune", "muscle",
    "performance", "gut", "recovery", "collagen", "omega", "probiotic",
    "antioxidant", "fibre", "fiber", "amino", "creatine", "caffeine",
    "electrolyte", "hydration", "testosterone", "estrogen", "hormone",
    "metabolism", "fat burning", "weight loss", "lean",
]

TIER_PATTERNS = {
    "BLACK": re.compile(r"\bBLACK\s+(EDITION|Innovation)\b", re.IGNORECASE),
    "GOLD": re.compile(r"\bGOLD\s+(EDITION|Innovation)\b", re.IGNORECASE),
    "PLATINUM": re.compile(r"\bPLATINUM\s+(EDITION|Innovation)\b", re.IGNORECASE),
}


def _safe(func, field_name: str, default=None):
    """Run func(), log a warning on any exception, return default."""
    try:
        return func()
    except Exception as exc:
        logger.warning("Could not extract '%s': %s", field_name, exc)
        return default


def _compute_review_velocity(reviews: list[dict], window_days: int = 90) -> int:
    """Count reviews posted within the last window_days days."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=window_days)
    count = 0
    for r in reviews:
        date_str = r.get("date")
        if not date_str:
            continue
        for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S"):
            try:
                parsed = datetime.strptime(date_str[:19], fmt)
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                if parsed >= cutoff:
                    count += 1
                break
            except ValueError:
                continue
    return count


def _get_schema_data(soup: BeautifulSoup) -> list[dict]:
    """Return parsed JSON-LD objects from the page."""
    schemas = []
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
            if isinstance(data, list):
                schemas.extend(data)
            else:
                schemas.append(data)
        except (json.JSONDecodeError, TypeError):
            pass
    return schemas


def _extract_reviews_from_schema(schemas: list[dict]) -> tuple[Optional[int], Optional[float]]:
    """Pull review count and rating from JSON-LD Product schema."""
    for obj in schemas:
        if obj.get("@type") == "Product":
            agg = obj.get("aggregateRating", {})
            count = agg.get("reviewCount") or agg.get("ratingCount")
            rating = agg.get("ratingValue")
            if count is not None or rating is not None:
                return (
                    int(count) if count is not None else None,
                    float(rating) if rating is not None else None,
                )
    return None, None


def _extract_reviews_from_microdata(soup: BeautifulSoup) -> tuple[Optional[int], Optional[float]]:
    """Pull review count and rating from microdata (schema.org AggregateRating)."""
    agg = soup.find(attrs={"itemtype": re.compile(r"AggregateRating", re.I)})
    if not agg:
        return None, None
    count_tag = agg.find(attrs={"itemprop": "ratingCount"}) or agg.find(attrs={"itemprop": "reviewCount"})
    value_tag = agg.find(attrs={"itemprop": "ratingValue"})
    best_tag = agg.find(attrs={"itemprop": "bestRating"})
    count = None
    rating = None
    if count_tag:
        raw = count_tag.get("content") or count_tag.get_text(strip=True)
        try:
            count = int(re.sub(r"[^\d]", "", raw))
        except (ValueError, TypeError):
            pass
    if value_tag:
        raw = value_tag.get("content") or value_tag.get_text(strip=True)
        best_raw = (best_tag.get("content") if best_tag else None) or "5"
        try:
            value = float(raw)
            best = float(best_raw)
            # Normalise percentage-scale ratings to 5-star
            rating = round((value / best) * 5, 2)
        except (ValueError, TypeError):
            pass
    return count, rating


NAV_MARKERS = re.compile(
    r"(\|{1,}|>>{1,}|zoom|click|scroll|cookie|basket|checkout|sign in|"
    r"add to cart|my account|trustpilot|privacy|terms|©|\bdelivery\b.*\bfree\b)",
    re.IGNORECASE,
)
REVIEW_MARKERS = re.compile(
    r"^\s*(i was|i've|i have|i am|my |we |after using|after taking|would recommend"
    r"|verified|stars?|bought|ordered|arrived|taste is|tastes? great|tastes? good)",
    re.IGNORECASE,
)


def _extract_claims(text: str) -> list[str]:
    """Return clean product-claim sentences containing nutrition/health keywords.

    Excludes navigation fragments, UI copy, review sentences, and duplicates.
    """
    lower_kws = [kw.lower() for kw in CLAIM_KEYWORDS]
    seen: set[str] = set()
    claims = []

    for line in text.split("\n"):
        line = line.strip()
        # Must be a plausible prose sentence
        if len(line) < 20 or len(line) > 220:
            continue
        # Drop navigation / UI lines
        if NAV_MARKERS.search(line):
            continue
        # Drop customer review sentences and quote-snippets
        if REVIEW_MARKERS.match(line):
            continue
        if line.startswith(("“", "‘", '"', "'", "«")):
            continue
        # Must contain a keyword
        if not any(kw in line.lower() for kw in lower_kws):
            continue
        if line in seen:
            continue
        seen.add(line)
        claims.append(line)
        if len(claims) >= 30:
            break

    return claims


def _detect_tier(text: str) -> Optional[str]:
    """Return BLACK / GOLD / PLATINUM if a tier edition is mentioned."""
    for tier, pattern in TIER_PATTERNS.items():
        if pattern.search(text):
            return tier
    return None


def extract(url: str, lightweight: bool = False) -> dict:
    """Scrape a single PW PDP and return a structured dict of page data.

    lightweight=True skips review_texts extraction for fast batch catalogue crawls.
    """
    response = requests.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    response.encoding = response.apparent_encoding or "utf-8"
    soup = BeautifulSoup(response.text, "html.parser")
    for tag in soup.find_all(["nav", "header", "footer", "script", "style", "noscript"]):
        tag.decompose()
    body_text = _safe(
        lambda: soup.get_text(separator="\n", strip=True),
        "body_text",
        default="",
    )
    schemas = _safe(lambda: _get_schema_data(soup), "schema_data", default=[])
    schema_review_count, schema_rating = _safe(
        lambda: _extract_reviews_from_schema(schemas),
        "schema_reviews",
        default=(None, None),
    )

    # --- product_name ---
    product_name = _safe(
        lambda: (
            soup.find("h1").get_text(strip=True)
            if soup.find("h1")
            else soup.find("title").get_text(strip=True)
        ),
        "product_name",
    )

    # --- meta fields ---
    meta_title = _safe(
        lambda: soup.find("title").get_text(strip=True) if soup.find("title") else None,
        "meta_title",
    )
    meta_description = _safe(
        lambda: (
            soup.find("meta", attrs={"name": "description"}) or
            soup.find("meta", attrs={"property": "og:description"})
        ).get("content"),
        "meta_description",
    )

    # --- headings ---
    h1 = _safe(
        lambda: soup.find("h1").get_text(strip=True) if soup.find("h1") else None,
        "h1",
    )
    h2s = _safe(
        lambda: [h.get_text(strip=True) for h in soup.find_all("h2") if h.get_text(strip=True)],
        "h2s",
        default=[],
    )

    # --- claims ---
    claims = _safe(lambda: _extract_claims(body_text), "claims", default=[])

    # --- reviews: JSON-LD → microdata → regex fallbacks ---
    review_count = schema_review_count
    star_rating = schema_rating
    if review_count is None or star_rating is None:
        md_count, md_rating = _safe(
            lambda: _extract_reviews_from_microdata(soup),
            "microdata_reviews",
            default=(None, None),
        )
        if review_count is None:
            review_count = md_count
        if star_rating is None:
            star_rating = md_rating
    if review_count is None:
        review_count = _safe(
            lambda: int(re.search(r"(\d[\d,]*)\s*(?:review|Review)", response.text).group(1).replace(",", "")),
            "review_count",
        )
    if star_rating is None:
        star_rating = _safe(
            lambda: float(re.search(r"(\d+\.?\d*)\s*(?:out of|/)\s*5", response.text).group(1)),
            "star_rating",
        )

    # --- price ---
    price = _safe(
        lambda: next(
            (
                obj.get("offers", {}).get("price") or obj.get("offers", [{}])[0].get("price")
                for obj in schemas
                if obj.get("@type") == "Product" and obj.get("offers")
            ),
            None,
        ) or re.search(r"£\s*\d+\.?\d*", response.text).group(0),
        "price",
    )
    _wpm = re.search(r"(?:was|RRP|rrp)[:\s]*£\s*(\d+\.?\d*)", response.text)
    was_price = _wpm.group(0) if _wpm else None

    # --- tier ---
    tier = _safe(lambda: _detect_tier(body_text or ""), "tier")

    # --- images ---
    image_urls = _safe(
        lambda: list(dict.fromkeys(
            img["src"] for img in soup.find_all("img", src=True)
            if img["src"].startswith("http") and any(
                ext in img["src"].lower() for ext in [".jpg", ".jpeg", ".png", ".webp"]
            )
        )),
        "image_urls",
        default=[],
    )
    image_count = len(image_urls) if image_urls else 0

    # --- media / structural flags ---
    has_video = _safe(
        lambda: bool(
            soup.find("video") or
            soup.find("iframe", src=re.compile(r"youtube|vimeo", re.I)) or
            "video" in body_text.lower()
        ),
        "has_video",
        default=False,
    )
    has_faq = _safe(
        lambda: bool(
            soup.find(id=re.compile(r"faq", re.I)) or
            soup.find(class_=re.compile(r"faq", re.I)) or
            re.search(r"\bfaq\b|frequently asked", body_text, re.IGNORECASE)
        ),
        "has_faq",
        default=False,
    )
    has_schema = bool(schemas)
    schema_types = _safe(
        lambda: list(dict.fromkeys(
            obj.get("@type", "") for obj in schemas if obj.get("@type")
        )),
        "schema_types",
        default=[],
    )

    # --- word count ---
    word_count = _safe(
        lambda: len(body_text.split()),
        "word_count",
        default=0,
    )

    # --- subscription ---
    subscription_available = _safe(
        lambda: bool(re.search(r"\bsubscri(?:be|ption)\b", body_text, re.IGNORECASE)),
        "subscription_available",
        default=False,
    )

    # --- variant options and per-unit pricing ---
    variant_data = _safe(
        lambda: _extract_variant_options(soup, body_text, response.text),
        "variant_options",
        default={"variant_prices": [], "price_per_serving": None, "size_options_count": 0, "has_multiple_sizes": False},
    )

    # --- Phase 1 enrichment fields ---
    review_texts = [] if lightweight else _safe(
        lambda: _extract_review_texts(soup), "review_texts", default=[]
    )
    latest_review_date = None if lightweight else _safe(
        lambda: _extract_latest_review_date(soup), "latest_review_date"
    )
    reviews, reviews_scraped, reviews_paginated, reviews_source = (
        fetch_paginated_reviews(soup, "/".join(url.split("/", 3)[:3]), HEADERS, review_texts, response.text)
        if not lightweight else ([], 0, False, "skipped")
    )
    review_velocity = _compute_review_velocity(reviews)
    review_age_distribution = _compute_review_age_distribution(reviews)
    cta_info = _safe(lambda: _extract_cta_info(soup), "cta_info", default={})
    hreflang = _safe(lambda: _extract_hreflang(soup), "hreflang", default={})
    schema_completeness = _safe(
        lambda: _check_schema_completeness(_get_schema_data(soup)), "schema_completeness", default={}
    )
    urgency_signals = _safe(lambda: _detect_urgency_signals(body_text), "urgency_signals", default=[])
    guarantee = _safe(lambda: _detect_guarantee(body_text), "guarantee", default={})
    free_delivery = _safe(lambda: _detect_free_delivery(body_text), "free_delivery", default={})
    certifications = _safe(
        lambda: _extract_certifications(soup, body_text), "certifications", default=[]
    )
    has_qa_section = _safe(lambda: _detect_qa_section(soup, body_text), "has_qa_section", default=False)
    social_proof_extras = _safe(
        lambda: _detect_social_proof_extras(soup, body_text), "social_proof_extras", default={}
    )
    flavour_count = _safe(lambda: _extract_flavour_count(soup), "flavour_count", default=0)
    size_variant_count = _safe(
        lambda: _extract_size_variant_count(soup), "size_variant_count", default=0
    )
    dietary_badges = _safe(
        lambda: _extract_dietary_badges(soup, body_text), "dietary_badges", default=[]
    )
    bnpl_mentioned = _safe(lambda: _detect_bnpl(body_text), "bnpl_mentioned", default=False)
    cross_sell_count = _safe(
        lambda: _extract_cross_sell_count(soup), "cross_sell_count", default=0
    )

    return {
        "url": url,
        "product_name": product_name,
        "meta_title": meta_title,
        "meta_description": meta_description,
        "h1": h1,
        "h2s": h2s,
        "body_text": body_text,
        "claims": claims,
        "review_count": review_count,
        "star_rating": star_rating,
        "price": price,
        "was_price": was_price,
        "tier": tier,
        "image_urls": image_urls,
        "image_count": image_count,
        "has_video": has_video,
        "has_faq": has_faq,
        "has_schema": has_schema,
        "schema_types": schema_types,
        "word_count": word_count,
        "subscription_available": subscription_available,
        "variant_prices": variant_data.get("variant_prices", []),
        "price_per_serving": variant_data.get("price_per_serving"),
        "size_options_count": variant_data.get("size_options_count", 0),
        "has_multiple_sizes": variant_data.get("has_multiple_sizes", False),
        "review_texts": review_texts,
        "reviews": reviews,
        "reviews_scraped": reviews_scraped,
        "reviews_paginated": reviews_paginated,
        "reviews_source": reviews_source,
        "latest_review_date": latest_review_date,
        "review_velocity": review_velocity,  # reviews in last 90 days
        "review_age_distribution": review_age_distribution,
        "cta_info": cta_info,
        "hreflang": hreflang,
        "schema_completeness": schema_completeness,
        "urgency_signals": urgency_signals,
        "guarantee": guarantee,
        "free_delivery": free_delivery,
        "certifications": certifications,
        "has_qa_section": has_qa_section,
        "social_proof_extras": social_proof_extras,
        "flavour_count": flavour_count,
        "size_variant_count": size_variant_count,
        "dietary_badges": dietary_badges,
        "bnpl_mentioned": bnpl_mentioned,
        "cross_sell_count": cross_sell_count,
        "scraped_at": datetime.now(timezone.utc).isoformat(),
        "pagespeed_mobile": _fetch_pagespeed_mobile(url),
    }
