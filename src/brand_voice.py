"""Builds a cached public-site-derived PW brand voice profile."""

import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import anthropic
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

CACHE_PATH = Path("output/brand_voice_cache.json")
CACHE_SCHEMA_VERSION = 3
CACHE_MAX_AGE_DAYS = 7
MODEL = "claude-sonnet-4-6"
MAX_TOKENS = 1800
REQUEST_TIMEOUT = 15
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
}

ABOUT_URL = "https://www.theproteinworks.com/about-us"
BLOG_INDEX_URL = "https://www.theproteinworks.com/thelockerroom/"
PDP_STANDARDS_PATH = Path("data/pw_pdp_standards.json")
CATALOGUE_INSIGHTS_PATH = Path("output/catalogue_insights.json")
PDP_SEED_URLS = [
    "https://www.theproteinworks.com/whey-protein-360",
    "https://www.theproteinworks.com/diet-meal-replacement",
    "https://www.theproteinworks.com/creatine-monohydrate",
    "https://www.theproteinworks.com/peanut-butter",
    "https://www.theproteinworks.com/vegan-protein",
    "https://www.theproteinworks.com/ai-greens",
]

FALLBACK_PROFILE: dict[str, Any] = {
    "schema_version": CACHE_SCHEMA_VERSION,
    "tone_markers": ["direct", "energetic", "science-backed", "unpretentious", "motivating"],
    "vocabulary": [
        "performance",
        "quality",
        "in-house",
        "formula",
        "nutrition",
        "fuel",
        "360 Innovation",
        "PW Campus",
        "Liverpool",
        "transparent",
    ],
    "claim_style": (
        "PW backs efficacy claims with specific dosages, ingredient rationale, or ownable "
        "manufacturing proof rather than vague supplement-category superlatives."
    ),
    "pdp_voice": {
        "headline_patterns": [
            "Product name plus tier where relevant, especially BLACK/GOLD/PLATINUM.",
            "Benefit-led headline or short use-case signal before detailed feature copy.",
        ],
        "benefit_copy_patterns": [
            "Short outcome-led benefit bullets supported by ingredient, dosage, or format detail.",
            "Protein PDPs use the 360 concept to connect formula quality, taste, and real-life use.",
        ],
        "proof_patterns": [
            "Use product review count when mature; use 500m shakes, 50k Trustpilot reviews, or 2.5m customers when review volume is low.",
            "Use in-house manufacturing and PW Campus proof as the strongest ownable trust signal.",
        ],
        "cta_patterns": [
            "Keep value signals close to the buy area: delivery, subscription saving, cost per serving, guarantees.",
        ],
        "category_variants": {
            "protein_powder": "Tier comparison, protein per serving, flavour range, how-to-use, and 360 concept.",
            "greens_superfood": "Outcome-led wellness benefits, honest taste framing, ingredient blend clarity, compliance-safe wording.",
            "vitamins_supplements": "Award badges, authorised claim wording, dosage context, and qualified expert review.",
        },
    },
    "things_they_avoid": [
        "passive voice",
        "unsubstantiated superlatives",
        "jargon without explanation",
        "celebrity lifestyle imagery",
        "fear-based messaging",
    ],
    "example_sentence": "Every product is made at the PW Campus in Liverpool, so quality stays under one roof.",
    "source_type": "public_site_inferred",
    "prototype_note": (
        "Prototype voice profile inferred from public PW brand pages, current PDP patterns, "
        "and the local public-site PDP standards file. Production should replace or validate "
        "this with internal tone of voice docs and marketer-approved examples."
    ),
    "source_urls": [ABOUT_URL, BLOG_INDEX_URL, *PDP_SEED_URLS],
    "source": "fallback",
}

BRAND_VOICE_PROMPT = """You are analysing the public-site brand voice and PDP selling voice of a sports nutrition company.
Read the text below and return a JSON object with:
- schema_version: 2
- tone_markers: list of 5 adjectives describing the voice
- vocabulary: list of 10 words/phrases characteristic of this brand
- claim_style: one sentence describing how they substantiate claims
- pdp_voice: object with headline_patterns, benefit_copy_patterns, proof_patterns, cta_patterns, category_variants
- things_they_avoid: list of 5 things absent from the copy or clearly avoided by the brand
- example_sentence: one sentence from the text that best represents the brand or PDP voice
- source_type: "public_site_inferred"
- prototype_note: one sentence explaining that this is inferred from public pages and should be validated against internal brand guidelines in production

Distinguish general brand/editorial tone from PDP conversion copy. PDP voice matters most for product-page recommendations.
Return only valid JSON. No commentary.

TEXT:
{text}"""


def _scrape_text(url: str) -> str:
    """Scrape visible text from a URL, stripping nav/script/style elements."""
    try:
        r = requests.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
        r.raise_for_status()
        r.encoding = r.apparent_encoding or "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        for tag in soup.find_all(["nav", "header", "footer", "script", "style", "noscript"]):
            tag.decompose()
        return soup.get_text(separator="\n", strip=True)[:8000]
    except Exception as exc:
        logger.warning("Failed to scrape %s: %s", url, exc)
        return ""


def _scrape_pdp_voice_text(url: str) -> str:
    """Scrape PDP copy most useful for voice analysis."""
    try:
        r = requests.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
        r.raise_for_status()
        r.encoding = r.apparent_encoding or "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        for tag in soup.find_all(["nav", "header", "footer", "script", "style", "noscript"]):
            tag.decompose()

        fragments: list[str] = []
        for selector in ["h1", "h2", "h3", "li", "p", "button"]:
            for tag in soup.select(selector):
                text = " ".join(tag.get_text(" ", strip=True).split())
                if 24 <= len(text) <= 280 and text not in fragments:
                    fragments.append(text)
                if len(fragments) >= 80:
                    break
            if len(fragments) >= 80:
                break
        return "\n".join(fragments)[:8000]
    except Exception as exc:
        logger.warning("Failed to scrape PDP voice text from %s: %s", url, exc)
        return ""


def _get_blog_article_urls(limit: int = 2) -> list[str]:
    """Return the first N article URLs from the Locker Room blog index."""
    try:
        r = requests.get(BLOG_INDEX_URL, headers=HEADERS, timeout=REQUEST_TIMEOUT)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        links = []
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if (
                ("/thelockerroom/" in href or "/locker-room/" in href)
                and href not in links
                and len(href.rstrip("/")) > len("/thelockerroom")
                and not any(s in href for s in ["about-our-authors", "recipes", "supplements", "health-wellbeing"])
            ):
                full = href if href.startswith("http") else "https://www.theproteinworks.com" + href
                links.append(full)
            if len(links) >= limit:
                break
        return links
    except Exception as exc:
        logger.warning("Failed to get blog URLs: %s", exc)
        return []


def _load_pdp_standards_summary() -> str:
    """Return a compact text summary of locally captured public PDP patterns."""
    if not PDP_STANDARDS_PATH.exists():
        return ""
    try:
        with open(PDP_STANDARDS_PATH, encoding="utf-8") as f:
            standards = json.load(f)
    except Exception as exc:
        logger.warning("Failed to load PDP standards: %s", exc)
        return ""

    universal = standards.get("universal_elements", {})
    categories = standards.get("categories", {})
    good = standards.get("what_good_looks_like", {})
    patterns = standards.get("patterns_and_insights", {})
    lines = [
        "LOCAL PUBLIC PDP STANDARDS SUMMARY",
        f"Present on all: {', '.join(universal.get('present_on_all', [])[:8])}",
        f"Absent from all: {', '.join(universal.get('absent_from_all', [])[:8])}",
        f"Must-have target state: {', '.join(good.get('must_have', [])[:10])}",
    ]
    for name, data in categories.items():
        lines.append(f"Category {name}: {data.get('content_hierarchy_observed', '')}")
        lines.append(f"Category {name} CRO notes: {data.get('cro_notes', '')}")
    for key, value in list(patterns.items())[:6]:
        lines.append(f"{key}: {value}")
    return "\n".join(line for line in lines if line.strip())[:6000]


def _get_pdp_seed_urls(limit: int = 6) -> list[str]:
    """Return representative PDP URLs from catalogue insights, with curated fallback."""
    urls: list[str] = []
    target_names = {
        "Only Peanuts",
        "Diet Meal 360",
        "Creatine 360",
        "Whey Protein 360",
        "Vegan Protein 360",
        "AI Greens",
    }
    if CATALOGUE_INSIGHTS_PATH.exists():
        try:
            with open(CATALOGUE_INSIGHTS_PATH, encoding="utf-8") as f:
                products = json.load(f).get("products", [])
            seen_names: set[str] = set()
            for product in products:
                name = product.get("name")
                url = product.get("url")
                if name in target_names and name not in seen_names and url and url not in urls:
                    urls.append(url)
                    seen_names.add(name)
                if len(urls) >= limit:
                    break
        except Exception as exc:
            logger.warning("Failed to read catalogue insights for PDP voice seeds: %s", exc)

    for url in PDP_SEED_URLS:
        if url not in urls:
            urls.append(url)
        if len(urls) >= limit:
            break
    return urls


def _build_profile_via_claude(text: str) -> dict[str, Any]:
    """Call Claude to extract a brand voice profile from scraped text."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        logger.warning("ANTHROPIC_API_KEY not set - using fallback brand voice profile")
        return {**FALLBACK_PROFILE, "source": "fallback_no_key"}
    try:
        client = anthropic.Anthropic(api_key=api_key)
        message = client.messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            messages=[{"role": "user", "content": BRAND_VOICE_PROMPT.format(text=text)}],
        )
        raw = message.content[0].text.strip()
        import re as _re

        json_match = _re.search(r"\{[\s\S]*\}", raw)
        if json_match:
            raw = json_match.group(0)
        profile = json.loads(raw)
        profile["schema_version"] = CACHE_SCHEMA_VERSION
        profile["source"] = "claude_public_site_inferred"
        return profile
    except Exception as exc:
        logger.warning("Claude brand voice extraction failed: %s", exc)
        return {**FALLBACK_PROFILE, "source": "fallback_error"}


def _cache_is_fresh() -> bool:
    """Return True if the cache file exists, is current schema, and is within max age."""
    if not CACHE_PATH.exists():
        return False
    try:
        with open(CACHE_PATH, encoding="utf-8") as f:
            cached = json.load(f)
        if cached.get("schema_version") != CACHE_SCHEMA_VERSION:
            return False
        if cached.get("source") == "fallback_error":
            return False
        mtime = CACHE_PATH.stat().st_mtime
        age_days = (time.time() - mtime) / 86400
        return age_days < CACHE_MAX_AGE_DAYS
    except (OSError, json.JSONDecodeError):
        return False


def get_brand_voice() -> dict[str, Any]:
    """Return PW brand voice profile, using cache if fresh, else scrape and re-generate."""
    if _cache_is_fresh():
        try:
            with open(CACHE_PATH, encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            logger.warning("Failed to read brand voice cache: %s", exc)

    if not os.environ.get("ANTHROPIC_API_KEY"):
        logger.warning("ANTHROPIC_API_KEY not set - using fallback brand voice profile")
        profile = {**FALLBACK_PROFILE, "source": "fallback_no_key"}
        profile["cached_at"] = datetime.now(timezone.utc).isoformat()
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(CACHE_PATH, "w", encoding="utf-8") as f:
                json.dump(profile, f, indent=2, ensure_ascii=False)
        except Exception as exc:
            logger.warning("Failed to write brand voice cache: %s", exc)
        return profile

    logger.info("Regenerating brand voice profile...")
    source_urls = [ABOUT_URL]
    texts = []
    live_text_found = False

    about_text = _scrape_text(ABOUT_URL)
    if about_text:
        live_text_found = True
        texts.append(f"SOURCE: {ABOUT_URL}\n{about_text}")

    blog_urls = _get_blog_article_urls(limit=2)
    source_urls.extend(blog_urls)
    for url in blog_urls:
        text = _scrape_text(url)
        if text:
            live_text_found = True
            texts.append(f"SOURCE: {url}\n{text}")
        time.sleep(0.5)

    pdp_urls = _get_pdp_seed_urls(limit=6)
    source_urls.extend(pdp_urls)
    for url in pdp_urls:
        text = _scrape_pdp_voice_text(url)
        if text:
            live_text_found = True
            texts.append(f"PDP SOURCE: {url}\n{text}")
        time.sleep(0.5)

    standards_summary = _load_pdp_standards_summary()
    if standards_summary:
        texts.append(standards_summary)

    if not live_text_found:
        logger.warning("Live brand/PDP pages unavailable - using local PDP standards fallback")
        profile = {**FALLBACK_PROFILE, "source": "fallback_local_standards"}
        profile["source_urls"] = list(dict.fromkeys(source_urls))
        profile["cached_at"] = datetime.now(timezone.utc).isoformat()
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(CACHE_PATH, "w", encoding="utf-8") as f:
                json.dump(profile, f, indent=2, ensure_ascii=False)
        except Exception as exc:
            logger.warning("Failed to write brand voice cache: %s", exc)
        return profile

    combined = "\n\n---\n\n".join(t for t in texts if t.strip())[:18000]
    profile = _build_profile_via_claude(combined)
    profile["schema_version"] = CACHE_SCHEMA_VERSION
    profile["source_urls"] = list(dict.fromkeys(source_urls))
    profile.setdefault("source_type", "public_site_inferred")
    profile.setdefault(
        "prototype_note",
        (
            "Inferred from public PW pages and representative PDP copy for the interview prototype; "
            "production should validate against internal brand guidelines and approved examples."
        ),
    )
    profile["cached_at"] = datetime.now(timezone.utc).isoformat()

    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(profile, f, indent=2, ensure_ascii=False)
    except Exception as exc:
        logger.warning("Failed to write brand voice cache: %s", exc)

    return profile
