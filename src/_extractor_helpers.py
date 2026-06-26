"""Helper functions for extractor.py — variant/media/badge detection."""

import json
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# Matches "£1.39 each" or "£1.09 per shake" style per-unit pricing
PER_UNIT_PRICE_RE = re.compile(
    r"£\s*(\d+\.?\d*)\s*(?:each|per shake|per serving|per day)", re.IGNORECASE
)
# Matches size indicators near prices: "600g", "1.2kg", "17 shakes"
SIZE_RE = re.compile(r"(\d+\.?\d*)\s*(g|kg|shakes?|servings?|capsules?|tabs?)", re.IGNORECASE)

BNPL_RE = re.compile(
    r"\b(klarna|clearpay|clearpay|paypal\s+credit|buy\s+now[,\s]+pay\s+later|bnpl)\b",
    re.IGNORECASE,
)

DIETARY_LABELS = ["Vegan", "Gluten-Free", "Dairy-Free", "Low Sugar", "GMO-Free", "Nut-Free"]

CROSS_SELL_PATTERNS = re.compile(
    r"(customers\s+also\s+(viewed|bought)|frequently\s+bought\s+together"
    r"|you\s+may\s+also\s+like|related\s+products|people\s+also\s+(buy|viewed))",
    re.IGNORECASE,
)

FLAVOUR_LABEL_RE = re.compile(r"\b(flavour|flavor|taste|variety)\b", re.IGNORECASE)
SIZE_LABEL_RE = re.compile(r"\b(size|weight|serving|pack\s*size|grams?|kg)\b", re.IGNORECASE)

REVIEW_DATE_SELECTORS = [
    {"itemprop": "datePublished"},
    {"class": re.compile(r"review[_-]?date|date[_-]?review", re.I)},
]
REVIEW_BODY_SELECTORS = [
    {"itemprop": "reviewBody"},
    {"class": re.compile(r"review[_-]?body|review[_-]?text|review[_-]?content", re.I)},
]


def _extract_variant_options(soup: BeautifulSoup, body_text: str, raw_html: str) -> dict:
    """Detect size/variant options and per-unit pricing to assess default selection risk."""
    magento_prices: list[float] = []
    for script in soup.find_all("script", type=re.compile(r"text/(javascript|x-magento)", re.I)):
        content = script.string or ""
        prices_in_script = re.findall(r'"finalPrice":\s*\{[^}]*"amount":\s*([\d.]+)', content)
        for p in prices_in_script:
            try:
                magento_prices.append(float(p))
            except ValueError:
                pass

    per_unit_prices: list[float] = []
    for m in PER_UNIT_PRICE_RE.finditer(body_text):
        try:
            per_unit_prices.append(float(m.group(1)))
        except ValueError:
            pass

    size_matches = SIZE_RE.findall(body_text)
    size_options_count = len(set(f"{v}{u.lower()}" for v, u in size_matches)) if size_matches else 0

    all_prices = sorted(set(magento_prices)) if magento_prices else sorted(set(per_unit_prices))
    price_per_serving = min(per_unit_prices) if per_unit_prices else None

    return {
        "variant_prices": all_prices,
        "price_per_serving": price_per_serving,
        "size_options_count": size_options_count,
        "has_multiple_sizes": size_options_count > 1,
    }


def _extract_review_texts(soup: BeautifulSoup, max_count: int = 20) -> list[str]:
    """Return up to max_count review body texts, stripped of name/date metadata."""
    texts: list[str] = []
    for sel in REVIEW_BODY_SELECTORS:
        for el in soup.find_all(attrs=sel):
            text = el.get_text(separator=" ", strip=True)
            if text and len(text) > 15:
                texts.append(text)
            if len(texts) >= max_count:
                return texts
    return texts


def _extract_latest_review_date(soup: BeautifulSoup) -> Optional[str]:
    """Return ISO date string of the most recent review, or None if not parseable."""
    dates: list[datetime] = []
    for sel in REVIEW_DATE_SELECTORS:
        for el in soup.find_all(attrs=sel):
            raw = el.get("content") or el.get("datetime") or el.get_text(strip=True)
            if not raw:
                continue
            for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%B %d, %Y", "%d %B %Y", "%Y-%m-%dT%H:%M:%S%z"):
                try:
                    parsed = datetime.strptime(raw[:26], fmt)
                    dates.append(parsed)
                    break
                except ValueError:
                    continue
    if not dates:
        return None
    return max(dates).date().isoformat()


def _extract_flavour_count(soup: BeautifulSoup) -> int:
    """Return the number of flavour/taste dropdown options (0 if no flavour selector found)."""
    for select in soup.find_all("select"):
        label = (
            select.get("name", "") + " " +
            select.get("id", "") + " " +
            select.get("aria-label", "")
        )
        if FLAVOUR_LABEL_RE.search(label):
            options = [o for o in select.find_all("option") if o.get("value", "").strip()]
            return len(options)
    # Fallback: swatch/button groups with flavour labels
    for wrapper in soup.find_all(class_=re.compile(r"swatch|option|variant", re.I)):
        label_text = wrapper.get_text(" ", strip=True)
        if FLAVOUR_LABEL_RE.search(label_text):
            items = wrapper.find_all("li") or wrapper.find_all("button")
            if items:
                return len(items)
    return 0


def _extract_size_variant_count(soup: BeautifulSoup) -> int:
    """Return the number of size/weight dropdown options (0 if none found)."""
    for select in soup.find_all("select"):
        label = (
            select.get("name", "") + " " +
            select.get("id", "") + " " +
            select.get("aria-label", "")
        )
        if SIZE_LABEL_RE.search(label):
            options = [o for o in select.find_all("option") if o.get("value", "").strip()]
            return len(options)
    return 0


def _extract_dietary_badges(soup: BeautifulSoup, body_text: str) -> list[str]:
    """Return deduplicated list of explicit dietary badge labels found on the page."""
    found: set[str] = set()
    lower_body = body_text.lower()
    for label in DIETARY_LABELS:
        pattern = label.lower().replace("-", r"[\s\-]?")
        if re.search(pattern, lower_body):
            found.add(label)
    # Also check img alt text and aria labels for badge icons
    for el in soup.find_all(attrs={"alt": True}):
        alt = el["alt"]
        for label in DIETARY_LABELS:
            if label.lower() in alt.lower():
                found.add(label)
    return sorted(found)


def _detect_bnpl(body_text: str) -> bool:
    """Return True if BNPL payment options are mentioned on the page."""
    return bool(BNPL_RE.search(body_text))


def _extract_cross_sell_count(soup: BeautifulSoup) -> int:
    """Return count of cross-sell/related product items shown on the page."""
    for el in soup.find_all(string=CROSS_SELL_PATTERNS):
        parent = el.parent
        if parent is None:
            continue
        # Walk up to find the containing section
        for _ in range(4):
            parent = parent.parent
            if parent is None:
                break
            items = parent.find_all("li") or parent.find_all(
                class_=re.compile(r"product[_-]?item|product[_-]?card", re.I)
            )
            if items:
                return len(items)
    return 0


# ---------------------------------------------------------------------------
# Review pagination helpers
# ---------------------------------------------------------------------------

def _extract_product_id(soup: BeautifulSoup, raw_html: str = "") -> Optional[str]:
    """Extract Magento product ID from page HTML. Returns None with warning if not found.

    raw_html should be the original response text — script tags may already be
    decomposed from soup by the time this is called.
    """
    # Method 1: <input name="product" value="12345">
    inp = soup.find("input", {"name": "product"})
    if inp and str(inp.get("value", "")).isdigit():
        return str(inp["value"])
    # Method 2: data-product-id attribute on any element
    tag = soup.find(attrs={"data-product-id": True})
    if tag:
        val = str(tag.get("data-product-id", ""))
        if val.isdigit():
            return val
    # Method 3: JSON-LD productID field (soup scripts may already be decomposed)
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
            pid = (data if isinstance(data, dict) else {}).get("productID", "")
            if str(pid).isdigit():
                return str(pid)
        except (json.JSONDecodeError, TypeError, AttributeError):
            pass
    # Method 4: "product_id" in raw HTML (works even after soup scripts are decomposed)
    for text in [raw_html] + [s.string or "" for s in soup.find_all("script")]:
        m = re.search(r'"product_id"\s*:\s*"?(\d+)', text)
        if m:
            return m.group(1)
    logger.warning("Could not find Magento product ID — review pagination unavailable")
    return None


def _parse_review_block(block) -> Optional[dict]:
    """Extract review data from a single Magento review HTML block."""
    try:
        # Rating — PW embeds 0-100 percentage; normalise to 1-5 via bestRating
        rating: Optional[float] = None
        rv = block.find(attrs={"itemprop": "ratingValue"})
        if rv:
            try:
                raw_rv = (rv.get("content") or rv.get_text(strip=True)).replace("%", "").strip()
                best_tag = block.find(attrs={"itemprop": "bestRating"})
                best = float((best_tag.get("content") if best_tag else None) or 100)
                rating = round(float(raw_rv) / best * 5, 2)
            except (ValueError, TypeError):
                pass
        if rating is None:
            pct_tag = block.find(attrs={"title": re.compile(r"\d+\s*%")})
            if pct_tag:
                m = re.search(r"(\d+)", pct_tag["title"])
                if m:
                    rating = round(int(m.group(1)) / 20, 2)
        # Title — prefer dedicated title class/element over generic headings
        title_tag = (
            block.find(class_=re.compile(r"review[_-]?title", re.I)) or
            block.find(["strong", "h3", "h4", "h5"])
        )
        title = title_tag.get_text(strip=True) if title_tag else None
        # Body — prefer itemprop or dedicated content class
        body_tag = (
            block.find(attrs={"itemprop": "reviewBody"}) or
            block.find(class_=re.compile(r"review[_-]?(content|text|body|description)", re.I))
        )
        body = body_tag.get_text(strip=True) if body_tag else None
        if not body or len(body) < 5:
            return None
        # Date
        dt = block.find("time") or block.find(attrs={"itemprop": "datePublished"})
        date_str = (
            dt.get("datetime") or dt.get("content") or dt.get_text(strip=True)
        ) if dt else None
        # Author
        auth = (
            block.find(attrs={"itemprop": "author"}) or
            block.find(class_=re.compile(r"review[_-]?(author|name|reviewer)", re.I))
        )
        return {
            "rating": rating,
            "title": title,
            "body": body,
            "date": date_str,
            "author": auth.get_text(strip=True) if auth else None,
        }
    except Exception as exc:
        logger.warning("Error parsing review block: %s", exc)
        return None


def _fetch_all_reviews(
    product_id: str, base_url: str, headers: dict, max_pages: int = 20
) -> tuple[list[dict], str, bool]:
    """Paginate Magento AJAX review endpoint. Returns (reviews, source, went_beyond_page_1)."""
    ajax_base = f"{base_url}/review/product/listAjax/id/{product_id}/"
    all_reviews: list[dict] = []
    went_beyond_page_1 = False
    for page in range(1, max_pages + 1):
        try:
            r = requests.get(f"{ajax_base}?p={page}", headers=headers, timeout=15)
            if r.status_code == 404:
                logger.warning(
                    "Review AJAX 404 for product %s — likely Yotpo/Trustpilot. "
                    "reviews_source=page_html_only", product_id
                )
                return all_reviews, "page_html_only", went_beyond_page_1
            r.raise_for_status()
            soup = BeautifulSoup(r.text, "html.parser")
            blocks = (
                soup.find_all(class_=re.compile(r"review-item|review_item", re.I)) or
                soup.find_all(attrs={"itemtype": re.compile(r"schema.org/Review", re.I)}) or
                soup.find_all(class_=re.compile(r"review-block|review_block", re.I))
            )
            if not blocks:
                break
            for block in blocks:
                parsed = _parse_review_block(block)
                if parsed:
                    all_reviews.append(parsed)
            if page == 2:
                went_beyond_page_1 = True
            if page < max_pages:
                time.sleep(0.5)
        except Exception as exc:
            logger.warning("Review AJAX page %d failed: %s", page, exc)
            break
    return all_reviews, "ajax", went_beyond_page_1


def fetch_paginated_reviews(
    soup: BeautifulSoup,
    base_url: str,
    headers: dict,
    existing_texts: list[str],
    raw_html: str = "",
) -> tuple[list[dict], int, bool, str]:
    """Fetch all paginated reviews for a product. Returns (reviews, count, paginated, source)."""
    fallback = [
        {"rating": None, "title": None, "body": t, "date": None, "author": None}
        for t in existing_texts
    ]
    product_id = _extract_product_id(soup, raw_html)
    if not product_id:
        return fallback, len(fallback), False, "page_html_only"
    reviews, source, paginated = _fetch_all_reviews(product_id, base_url, headers)
    if not reviews:
        return fallback, len(fallback), False, source
    return reviews, len(reviews), paginated, source


_PAGESPEED_CACHE_PATH = Path("output/pagespeed_cache.json")
_PAGESPEED_TTL_HOURS = 24
_PAGESPEED_TIMEOUT = 10
_PAGESPEED_RATE_LIMITED = False


_CTA_PRIMARY_RE = re.compile(r"add[_-]?to[_-]?(bag|basket|cart)|buy now|tocart|btn[_-]cart", re.I)
_CTA_SECONDARY_RE = re.compile(r"subscribe|save\s+\d+%|add to wishlist|notify me|pre.?order", re.I)
_CTA_STICKY_RE = re.compile(r"sticky|fixed|floating|scroll|persistent", re.I)
_URGENCY_RE = re.compile(
    r"only\s+\d+\s+(left|remaining|in stock)|selling (fast|quickly)|limited (stock|availability)"
    r"|hurry|low stock|almost (gone|sold out)|last (few|chance)",
    re.I,
)
_GUARANTEE_RE = re.compile(
    r"(\d+)[- ]day\s+(money[- ]back|satisfaction|return|refund)|money[- ]back guarantee"
    r"|satisfaction guaranteed|no[- ]quibble refund|full refund",
    re.I,
)
_DELIVERY_RE = re.compile(
    r"free (delivery|shipping|dispatch).{0,40}(£\s*\d+\.?\d*|over|spend|order)",
    re.I,
)
_DELIVERY_THRESHOLD_RE = re.compile(r"£\s*(\d+\.?\d*)", re.I)
_CERTIFICATION_KEYWORDS = [
    ("Informed Sport", re.compile(r"informed[- ]sport", re.I)),
    ("Informed Choice", re.compile(r"informed[- ]choice", re.I)),
    ("NSF Certified", re.compile(r"\bnsf\b", re.I)),
    ("B Corp", re.compile(r"b\s*corp(oration)?", re.I)),
    ("ISO 9001", re.compile(r"iso\s*9001", re.I)),
    ("Soil Association", re.compile(r"soil association", re.I)),
    ("Organic", re.compile(r"\bcertified organic\b", re.I)),
    ("Banned Substance Tested", re.compile(r"banned substance tested", re.I)),
]
_QA_RE = re.compile(r"q\s*(&amp;|&|and)\s*a|questions?\s*(&amp;|&|and)\s*answers?|customer questions?", re.I)
_AWARD_RE = re.compile(
    r"award[- ]winning|best\s+\w+\s+(brand|product|supplement|protein|greens)\s+\d{4}"
    r"|\bwinner\b.{0,30}(award|prize|trophy)|\bnominated\b",
    re.I,
)
_PRESS_RE = re.compile(
    r"(as\s+seen|featured|covered|mentioned)\s+(in|on|by)\s+[A-Z]"
    r"|men.s health|women.s health|forbes|bbc|guardian|telegraph|times|runner.s world|coach magazine",
    re.I,
)
_HUMAN_RE = re.compile(
    r"(our\s+)?(in[- ]house\s+)?(nutritionist|dietitian|sports scientist|food scientist|pharmacist|doctor|dr\.)"
    r"|formulated by|developed by|created by|our (nutrition|science|research) team"
    r"|head of nutrition|chief (nutrition|science)|phd",
    re.I,
)


def _extract_cta_text(soup: BeautifulSoup) -> Optional[str]:
    """Return the primary add-to-cart CTA button label (kept for backward compat)."""
    btn = (
        soup.find("button", {"id": _CTA_PRIMARY_RE}) or
        soup.find("button", {"class": _CTA_PRIMARY_RE}) or
        soup.find("input", {"type": "submit", "id": _CTA_PRIMARY_RE}) or
        soup.find("button", string=re.compile(r"add to (bag|basket|cart)|buy now", re.I))
    )
    if btn:
        text = btn.get("value") or btn.get_text(strip=True)
        return text if text else None
    return None


def _extract_cta_info(soup: BeautifulSoup) -> dict:
    """Return count, sticky detection, primary label, and secondary CTAs."""
    all_btns = soup.find_all("button") + soup.find_all("input", {"type": "submit"})
    primary_btns = [b for b in all_btns if _CTA_PRIMARY_RE.search(
        " ".join([b.get("id", ""), " ".join(b.get("class", [])), b.get_text(strip=True)])
    )]
    secondary_btns = [b for b in all_btns if _CTA_SECONDARY_RE.search(
        " ".join([b.get("id", ""), " ".join(b.get("class", [])), b.get_text(strip=True)])
    ) and b not in primary_btns]

    has_sticky = any(
        _CTA_STICKY_RE.search(" ".join(b.get("class", [])) + b.get("id", ""))
        for b in primary_btns
    ) or bool(soup.find(attrs={"class": _CTA_STICKY_RE}))

    primary_text = None
    if primary_btns:
        primary_text = primary_btns[0].get("value") or primary_btns[0].get_text(strip=True) or None

    return {
        "primary_text": primary_text,
        "count": len(primary_btns),
        "has_sticky_cta": has_sticky,
        "secondary_ctas": [
            b.get_text(strip=True) for b in secondary_btns if b.get_text(strip=True)
        ][:5],
    }


def _detect_urgency_signals(body_text: str) -> list[str]:
    """Return list of urgency phrases found in body text."""
    return [m.group(0) for m in _URGENCY_RE.finditer(body_text)][:5]


def _detect_guarantee(body_text: str) -> dict:
    """Return guarantee presence and matched text snippet."""
    m = _GUARANTEE_RE.search(body_text)
    return {"has_guarantee": bool(m), "guarantee_text": m.group(0) if m else None}


def _detect_free_delivery(body_text: str) -> dict:
    """Return whether free delivery is mentioned and the spend threshold if found."""
    m = _DELIVERY_RE.search(body_text)
    if not m:
        return {"free_delivery_mentioned": False, "free_delivery_threshold": None}
    threshold_m = _DELIVERY_THRESHOLD_RE.search(m.group(0))
    return {
        "free_delivery_mentioned": True,
        "free_delivery_threshold": f"£{threshold_m.group(1)}" if threshold_m else None,
    }


def _extract_certifications(soup: BeautifulSoup, body_text: str) -> list[str]:
    """Return list of recognised certifications found in page text or alt text."""
    combined = body_text + " " + " ".join(
        img.get("alt", "") for img in soup.find_all("img")
    )
    return [name for name, pattern in _CERTIFICATION_KEYWORDS if pattern.search(combined)]


def _detect_qa_section(soup: BeautifulSoup, body_text: str) -> bool:
    """Return True if page contains a Q&A section distinct from FAQ."""
    heading_match = any(
        _QA_RE.search(el.get_text(strip=True))
        for el in soup.find_all(["h2", "h3", "h4", "section", "div"])
        if el.get_text(strip=True)
    )
    return heading_match or bool(_QA_RE.search(body_text))


def _detect_social_proof_extras(soup: BeautifulSoup, body_text: str) -> dict:
    """Return award mentions, press mentions, Trustpilot proof, and human references."""
    award_matches = [m.group(0) for m in _AWARD_RE.finditer(body_text)][:3]
    press_matches = [m.group(0) for m in _PRESS_RE.finditer(body_text)][:3]
    human_matches = [m.group(0) for m in _HUMAN_RE.finditer(body_text)][:5]

    # Also check image alts for press logos / award badges
    img_text = " ".join(img.get("alt", "") for img in soup.find_all("img"))
    full_text = soup.get_text(" ", strip=True)
    full_lower = full_text.lower()
    combined_social_text = f"{full_text} {img_text}"
    if not press_matches:
        press_matches = [m.group(0) for m in _PRESS_RE.finditer(img_text)][:3]
    if not award_matches:
        award_matches = [m.group(0) for m in _AWARD_RE.finditer(img_text)][:3]

    trustpilot_mentions = []
    for text in soup.stripped_strings:
        clean = re.sub(r"\s+", " ", text).strip()
        lower = clean.lower()
        if "trustpilot" in lower or "our customers say" in lower or "rated: excellent" in lower:
            if clean not in trustpilot_mentions:
                trustpilot_mentions.append(clean)
        if len(trustpilot_mentions) >= 5:
            break

    trustpilot_review_count = None
    count_patterns = [
        r"([\d,]+)\s+Trustpilot\s+reviews",
        r"based\s+on\s+([\d,]+)\s+reviews",
    ]
    for pattern in count_patterns:
        match = re.search(pattern, combined_social_text, re.IGNORECASE)
        if match:
            try:
                trustpilot_review_count = int(match.group(1).replace(",", ""))
            except ValueError:
                trustpilot_review_count = None
            break

    trustpilot_rating = None
    rating_match = re.search(r"(\d+(?:\.\d+)?)\s+out\s+of\s+5", combined_social_text, re.IGNORECASE)
    if rating_match:
        try:
            trustpilot_rating = float(rating_match.group(1))
        except ValueError:
            trustpilot_rating = None

    trustpilot_locations = []
    early_text = full_lower[:2500]
    if "trustpilot" in early_text and ("rated: excellent" in early_text or "50,000" in early_text):
        trustpilot_locations.append("sitewide_top_banner")
    if "our customers say" in full_lower or "based on" in full_lower and "trustpilot" in full_lower:
        trustpilot_locations.append("trustpilot_widget")

    return {
        "award_mentions": award_matches,
        "press_mentions": press_matches,
        "human_mentions": human_matches,
        "has_human_element": bool(human_matches),
        "trustpilot_present": bool(trustpilot_mentions or "trustpilot" in full_lower),
        "trustpilot_mentions": trustpilot_mentions,
        "trustpilot_review_count": trustpilot_review_count,
        "trustpilot_rating": trustpilot_rating,
        "trustpilot_locations": trustpilot_locations,
    }


def _extract_hreflang(soup: BeautifulSoup) -> dict[str, str]:
    """Return {lang: url} mapping from hreflang link tags. Empty dict if none found."""
    result = {}
    for tag in soup.find_all("link", rel="alternate"):
        lang = tag.get("hreflang", "").strip()
        href = tag.get("href", "").strip()
        if lang and href:
            result[lang] = href
    return result


def _check_schema_completeness(schemas: list[dict]) -> dict:
    """Assess completeness of Product and FAQPage schemas. Returns a summary dict."""
    result: dict = {
        "has_product_schema": False,
        "has_aggregate_rating_in_schema": False,
        "has_faqpage_schema": False,
        "schema_missing_fields": [],
    }
    required_product_fields = ["name", "description", "image", "offers"]
    for obj in schemas:
        schema_type = obj.get("@type", "")
        if schema_type == "Product":
            result["has_product_schema"] = True
            missing = [f for f in required_product_fields if not obj.get(f)]
            if missing:
                result["schema_missing_fields"] = missing
            if obj.get("aggregateRating"):
                result["has_aggregate_rating_in_schema"] = True
        elif schema_type == "FAQPage":
            result["has_faqpage_schema"] = True
    return result


def _compute_review_age_distribution(reviews: list[dict]) -> dict:
    """Return count of reviews posted within 30, 90, and 180 days."""
    now = datetime.now(timezone.utc)
    buckets = {30: 0, 90: 0, 180: 0}
    for r in reviews:
        date_str = r.get("date")
        if not date_str:
            continue
        for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S"):
            try:
                parsed = datetime.strptime(date_str[:19], fmt)
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                age_days = (now - parsed).days
                for window in buckets:
                    if age_days <= window:
                        buckets[window] += 1
                break
            except ValueError:
                continue
    return {f"reviews_last_{k}d": v for k, v in buckets.items()}


def _fetch_pagespeed_mobile(url: str) -> Optional[float]:
    """Call Google PageSpeed Insights for mobile score (0-100). Returns None on any failure."""
    global _PAGESPEED_RATE_LIMITED
    if _PAGESPEED_RATE_LIMITED:
        return None

    cache: dict = {}
    if _PAGESPEED_CACHE_PATH.exists():
        try:
            with open(_PAGESPEED_CACHE_PATH, encoding="utf-8") as f:
                cache = json.load(f)
        except Exception:
            cache = {}

    if url in cache:
        entry = cache[url]
        try:
            fetched = datetime.fromisoformat(entry["fetched_at"])
            age_hours = (datetime.now(timezone.utc) - fetched.replace(tzinfo=timezone.utc)).total_seconds() / 3600
            if age_hours < _PAGESPEED_TTL_HOURS:
                return entry.get("score")
        except Exception:
            pass

    try:
        api_url = (
            "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
            f"?url={requests.utils.quote(url, safe='')}&strategy=mobile"
        )
        resp = requests.get(api_url, timeout=_PAGESPEED_TIMEOUT)
        if resp.status_code == 429:
            _PAGESPEED_RATE_LIMITED = True
            logger.warning("PageSpeed unavailable; continuing without score.")
            return None
        resp.raise_for_status()
        data = resp.json()
        raw_score = data["lighthouseResult"]["categories"]["performance"]["score"]
        score = round(raw_score * 100, 1)
        cache[url] = {"score": score, "fetched_at": datetime.now(timezone.utc).isoformat()}
        _PAGESPEED_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(_PAGESPEED_CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=2)
        return score
    except Exception as exc:
        logger.debug("PageSpeed API call failed for %s: %s", url, exc)
        logger.warning("PageSpeed unavailable; continuing without score.")
        return None
