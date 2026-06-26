"""Crawls all PW products and builds a ranked baseline."""

import json
import logging
import re
import time
from math import sqrt
from pathlib import Path
from typing import Optional

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

SITEMAP_URL = "https://www.theproteinworks.com/sitemap.xml"
BASE_URL = "https://www.theproteinworks.com"

# Depth-3 sitemap discovery is filtered to these four branches.
# Depth-2 parent pages (e.g. /products/shakes) only show 18 curated products
# and do NOT cascade to show all subcategory products.
PRODUCT_BRANCHES = frozenset(["shakes", "supplements", "foods", "accessories"])

# Expanded fallback — used when sitemap discovery fails.
CATEGORY_URLS = [
    "https://www.theproteinworks.com/products/shakes/protein",
    "https://www.theproteinworks.com/products/shakes/meal-shakes",
    "https://www.theproteinworks.com/products/shakes/vegan",
    "https://www.theproteinworks.com/products/shakes/weight-loss",
    "https://www.theproteinworks.com/products/shakes/muscle-gainer",
    "https://www.theproteinworks.com/products/shakes/health-and-wellness",
    "https://www.theproteinworks.com/products/shakes/focus-and-energy",
    "https://www.theproteinworks.com/products/supplements",
    "https://www.theproteinworks.com/products/foods",
    "https://www.theproteinworks.com/products/accessories",
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-GB,en;q=0.9",
}
REQUEST_TIMEOUT = 15
OUTPUT_PATH = Path("output/catalogue_baseline.json")
CRAWL_DELAY = 0.5  # seconds between requests


def wilson_score(star_rating: float, review_count: int, z: float = 1.96) -> float:
    """Lower bound of Wilson score confidence interval. Treats >=4 stars as positive."""
    if review_count == 0 or star_rating is None:
        return 0.0
    positive = review_count * max(0, (star_rating - 1) / 4)
    p = positive / review_count
    n = review_count
    denominator = 1 + z ** 2 / n
    centre = p + z ** 2 / (2 * n)
    margin = z * sqrt(p * (1 - p) / n + z ** 2 / (4 * n ** 2))
    return (centre - margin) / denominator


def _social_proof_flag(review_count: Optional[int]) -> Optional[str]:
    """Return a social proof risk flag based on review count."""
    if review_count is None:
        return "CRITICAL"
    if review_count < 10:
        return "CRITICAL"
    if review_count < 50:
        return "LOW"
    if review_count < 200:
        return "ADEQUATE"
    return None


def _parse_price(text: str) -> Optional[float]:
    """Extract numeric price from a price string."""
    if not text:
        return None
    m = re.search(r"[\d,]+\.?\d*", text.replace(",", ""))
    return float(m.group(0)) if m else None


def _scrape_product_card(card, base_url: str = "https://www.theproteinworks.com") -> Optional[dict]:
    """Extract lightweight product data from a category page product card."""
    try:
        link_tag = card.find("a", href=True)
        if not link_tag:
            return None
        href = link_tag["href"]
        url = href if href.startswith("http") else base_url + href

        name_tag = (
            card.find(class_=re.compile(r"product.?name|ProductItemV2_product_name", re.I)) or
            card.find(attrs={"itemprop": "name"}) or
            card.find(["h2", "h3", "h4"])
        )
        name = name_tag.get_text(strip=True) if name_tag else None

        price_tag = card.find(class_=re.compile(r"price", re.I))
        price_text = price_tag.get_text(strip=True) if price_tag else ""
        # Strip encoding artefacts from price
        price_text = price_text.replace("\xa3", "£").strip()

        # Look for original/was price
        was_tag = card.find(class_=re.compile(r"old.?price|was.?price|original|rrp|strike", re.I))
        was_text = was_tag.get_text(strip=True).replace("\xa3", "£").strip() if was_tag else None

        # Rating via microdata — PW uses itemprop="aggregateRating"
        agg = card.find(attrs={"itemprop": "aggregateRating"})
        review_count = None
        star_rating = None
        if agg:
            count_tag = agg.find(attrs={"itemprop": "ratingCount"}) or agg.find(attrs={"itemprop": "reviewCount"})
            value_tag = agg.find(attrs={"itemprop": "ratingValue"})
            best_tag = agg.find(attrs={"itemprop": "bestRating"})
            if count_tag:
                raw = count_tag.get("content") or count_tag.get_text(strip=True)
                try:
                    review_count = int(re.sub(r"[^\d]", "", raw))
                except (ValueError, TypeError):
                    pass
            if value_tag:
                raw = value_tag.get("content") or value_tag.get_text(strip=True)
                best_raw = (best_tag.get("content") if best_tag else None) or "100"
                try:
                    value = float(raw)
                    best = float(best_raw)
                    # PW uses a 0-100 percentage scale — normalise to 5-star
                    star_rating = round((value / best) * 5, 2)
                except (ValueError, TypeError):
                    pass

        # Tier detection
        card_text = card.get_text()
        tier = None
        for t in ("PLATINUM", "GOLD", "BLACK"):
            if re.search(rf"\b{t}\s+EDITION\b", card_text, re.IGNORECASE):
                tier = t
                break

        # Subscription
        subscription_available = bool(re.search(r"\bsubscri(?:be|ption)\b", card_text, re.IGNORECASE))

        # Image count (just count images in the card)
        image_count = len(card.find_all("img", src=True))

        price_num = _parse_price(price_text)
        was_num = _parse_price(was_text)
        discount_pct = None
        if price_num and was_num and was_num > price_num:
            discount_pct = round((1 - price_num / was_num) * 100, 1)

        if not name or not url:
            return None

        return {
            "name": name,
            "url": url,
            "price": price_text or None,
            "was_price": was_text or None,
            "discount_pct": discount_pct,
            "review_count": review_count,
            "star_rating": star_rating,
            "wilson_score": wilson_score(star_rating or 0.0, review_count or 0),
            "tier": tier,
            "image_count": image_count,
            "word_count": len(card.get_text().split()),
            "subscription_available": subscription_available,
            "social_proof_flag": _social_proof_flag(review_count),
        }
    except Exception as exc:
        logger.warning("Error parsing product card: %s", exc)
        return None


def _discover_category_urls_from_sitemap() -> list[str]:
    """Return depth-3 product category URLs from the PW sitemap.

    Depth-3 = /products/<branch>/<leaf> — the actual per-subcategory listings.
    Depth-2 parents (/products/shakes etc.) only show 18 curated products and
    do not cascade, so they are excluded.
    Returns an empty list on any failure so the caller can fall back.
    """
    try:
        r = requests.get(SITEMAP_URL, headers=HEADERS, timeout=REQUEST_TIMEOUT)
        r.raise_for_status()
        locs = re.findall(r"<loc>(.*?)</loc>", r.text)
        prefix = f"{BASE_URL}/products/"
        results: list[str] = []
        for loc in locs:
            if not loc.startswith(prefix):
                continue
            sub = loc[len(prefix):].rstrip("/")
            parts = [p for p in sub.split("/") if p]
            # Keep exactly depth-3: /products/<branch>/<leaf>
            if len(parts) == 2 and parts[0] in PRODUCT_BRANCHES:
                results.append(loc)
        logger.info("Sitemap discovery: %d depth-3 category URLs", len(results))
        return sorted(set(results))
    except Exception as exc:
        logger.warning("Sitemap discovery failed, using fallback CATEGORY_URLS: %s", exc)
        return []


def _scrape_category(url: str) -> list[dict]:
    """Scrape a category page and return a list of lightweight product dicts."""
    try:
        response = requests.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        response.encoding = response.apparent_encoding or "utf-8"
        soup = BeautifulSoup(response.text, "html.parser")

        # PW category pages — product cards use ProductItemV2_product__ class
        cards = (
            soup.find_all(attrs={"itemtype": re.compile(r"schema.org/Product", re.I)}) or
            soup.find_all(class_=re.compile(r"ProductItemV2_product|product-item-info", re.I)) or
            soup.find_all("article")
        )
        products = []
        seen_urls = set()
        for card in cards:
            data = _scrape_product_card(card)
            if data and data["url"] not in seen_urls:
                seen_urls.add(data["url"])
                products.append(data)
        return products
    except Exception as exc:
        logger.warning("Failed to scrape category %s: %s", url, exc)
        return []


def build_catalogue() -> list[dict]:
    """Crawl all PW category pages and save a Wilson-Score-ranked baseline."""
    discovered = _discover_category_urls_from_sitemap()
    urls_to_crawl = discovered if discovered else CATEGORY_URLS
    source = "sitemap-discovered" if discovered else "fallback hardcoded"
    print(f"Catalogue crawl ({source}): {len(urls_to_crawl)} categories")

    all_products: dict[str, dict] = {}
    total_cats = len(urls_to_crawl)

    for i, cat_url in enumerate(urls_to_crawl, 1):
        logger.info("Scraping category %d/%d: %s", i, total_cats, cat_url)
        products = _scrape_category(cat_url)
        new_count = 0
        for p in products:
            if p["url"] not in all_products:
                all_products[p["url"]] = p
                new_count += 1
        leaf = cat_url.rstrip("/").rsplit("/", 1)[-1]
        print(f"  [{i}/{total_cats}] {leaf}: {len(products)} cards, {new_count} new")
        time.sleep(CRAWL_DELAY)

    ranked = sorted(all_products.values(), key=lambda x: x["wilson_score"], reverse=True)

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(ranked, f, indent=2, ensure_ascii=False)

    total = len(ranked)
    critical = sum(1 for p in ranked if p["social_proof_flag"] == "CRITICAL")
    low = sum(1 for p in ranked if p["social_proof_flag"] == "LOW")
    adequate = sum(1 for p in ranked if p["social_proof_flag"] == "ADEQUATE")
    print(f"Catalogue built: {total} products")
    print(f"  CRITICAL: {critical}  LOW: {low}  ADEQUATE: {adequate}  OK: {total - critical - low - adequate}")
    print(f"  Saved to {OUTPUT_PATH}")
    return ranked


def get_catalogue_context(url: str) -> Optional[dict]:
    """Return rank, wilson_score, social_proof_flag, percentile for a given product URL."""
    if not OUTPUT_PATH.exists():
        logger.warning("Catalogue baseline not found at %s — run --catalogue first", OUTPUT_PATH)
        return None
    with open(OUTPUT_PATH, encoding="utf-8") as f:
        catalogue = json.load(f)
    total = len(catalogue)
    for i, product in enumerate(catalogue):
        if product["url"].rstrip("/") == url.rstrip("/"):
            rank = i + 1
            percentile = round((1 - rank / total) * 100, 1)
            return {
                "rank": rank,
                "total_products": total,
                "wilson_score": product["wilson_score"],
                "social_proof_flag": product["social_proof_flag"],
                "percentile": percentile,
            }
    logger.warning("URL not found in catalogue: %s", url)
    return None
