"""Generates a self-contained HTML report from analysis results."""

import html
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

MOCK_DATA: dict[str, Any] = {
    "product_name": '"All In" A.I. Greens',
    "url": "https://www.theproteinworks.com/ai-greens",
    "market": "UK",
    "run_timestamp": "2026-06-24T10:00:00Z",
    "page_data": {
        "word_count": 2989, "image_count": 7, "has_faq": True,
        "has_video": True, "has_schema": True, "review_count": 32,
        "star_rating": 4.15, "price": "£34.99", "subscription_available": True,
        "has_multiple_sizes": False, "size_options_count": 1,
    },
    "catalogue_context": {
        "rank": 12, "total_products": 57, "wilson_score": 0.72,
        "social_proof_flag": "LOW", "percentile": 78.9,
    },
    "compliance_result": {
        "compliance_block": False,
        "claims_found": [
            "172 Health Benefits", "boosts gut health",
            "strengthen your body's natural defences",
            "Vitamin C contributes to normal immune function",
        ],
        "flags": [
            {"claim": "172 Health Benefits", "classification": "POTENTIAL_BREACH",
             "rule_matched": "172 health benefits",
             "note": "Unsubstantiated aggregate claim. No authorised claim permits a blanket count."},
            {"claim": "boosts gut health", "classification": "POTENTIAL_BREACH",
             "rule_matched": "boosts gut health",
             "note": "'Boost' is not authorised language. Replace with authorised equivalent tied to a specific nutrient."},
            {"claim": "strengthen your body's natural defences", "classification": "POTENTIAL_BREACH",
             "rule_matched": "strengthen your body's natural defences",
             "note": "Immune claims require specific nutrient wording per EFSA/UK FSA authorised list."},
            {"claim": "Vitamin C contributes to normal immune function", "classification": "PERMITTED",
             "rule_matched": "Vitamin C contributes to normal immune function", "note": ""},
        ],
    },
    "dimension_results": [
        {"dimension": "a", "score": 1.7, "confidence": 0.88, "uncertainty_reason": None, "criteria_evaluation": [
            {"criterion": "Product name is descriptive - first-time visitor understands category without prior knowledge", "result": "NOT_MET", "evidence": "\"All In\" A.I. Greens - 'AI' is an internal code, not a consumer-facing term", "points_awarded": 0},
            {"criterion": "Primary outcome stated above fold - not an ingredient, not a format", "result": "NOT_MET", "evidence": "not found on page", "points_awarded": 0},
            {"criterion": "No jargon requiring prior product knowledge to decode", "result": "NOT_MET", "evidence": "A.I. Greens Advanced Formula - acronym unexplained above fold", "points_awarded": 0},
            {"criterion": "First-time visitor can determine within 5 seconds whether this product is for them", "result": "PARTIALLY_MET", "evidence": "our next-generation greens formula, developed to revolutionise the way you fuel your body", "points_awarded": 1},
        ]},
        {"dimension": "b", "score": 3.3, "confidence": 0.82, "uncertainty_reason": None, "criteria_evaluation": [
            {"criterion": "Benefits written as customer outcomes, not ingredient descriptions", "result": "PARTIALLY_MET", "evidence": "helps reduce tiredness and supports sustained energy levels", "points_awarded": 1},
            {"criterion": "Most emotionally resonant benefit listed first", "result": "NOT_MET", "evidence": "Antioxidant Greens & Superfruit Blend (4459mg) listed before outcome benefits", "points_awarded": 0},
            {"criterion": "No benefit that is purely an ingredient name or gram weight with no outcome", "result": "NOT_MET", "evidence": "Antioxidant Greens & Superfruit Blend (4459mg): Featuring powerhouse ingredients like spinach, spirulina...", "points_awarded": 0},
            {"criterion": "Copy written from the customer perspective, not the product perspective", "result": "MET", "evidence": "With \"All In\" A.I. Greens, you're not just covering the basics - you're going beyond them", "points_awarded": 1},
            {"criterion": "Trustpilot customer outcome language mirrored in benefit copy", "result": "NOT_MET", "evidence": "not found on page", "points_awarded": 0},
        ]},
        {"dimension": "c", "score": 1.7, "confidence": 0.85, "uncertainty_reason": None, "criteria_evaluation": [
            {"criterion": "Specific use case or target customer stated on the page", "result": "PARTIALLY_MET", "evidence": "perfect for anyone looking to support their energy, immunity, digestion, and overall wellbeing", "points_awarded": 0.5},
            {"criterion": "PW in-house manufacturing advantage communicated", "result": "NOT_MET", "evidence": "not found on page", "points_awarded": 0},
            {"criterion": "Reason to choose PW over alternatives", "result": "NOT_MET", "evidence": "not found on page", "points_awarded": 0},
            {"criterion": "Product tier (BLACK/GOLD/PLATINUM) displayed if applicable", "result": "NOT_MET", "evidence": "not found on page - AI Greens has no tier designation", "points_awarded": 0},
            {"criterion": "Named expert credentials stated accurately and specifically", "result": "NOT_MET", "evidence": "Kyle Crowley, our lead nutritionist - actual title is Chief Product Officer (CPO)", "points_awarded": 0},
        ]},
        {"dimension": "d", "score": 2.5, "confidence": 0.80, "uncertainty_reason": None, "criteria_evaluation": [
            {"criterion": "Price contextualised with cost-per-serving or value framing", "result": "NOT_MET", "evidence": "not found on page", "points_awarded": 0},
            {"criterion": "Taste addressed honestly - no contradiction between page claims and reviews", "result": "NOT_MET", "evidence": "clean and fresh taste with hints of pineapple - contradicts review evidence of earthy/strong flavour", "points_awarded": 0},
            {"criterion": "Efficacy evidence present: dosages, studies, named expert with credentials", "result": "PARTIALLY_MET", "evidence": "A significant step forward in greens nutrition - expert quote present but credentials inaccurate", "points_awarded": 1},
            {"criterion": "Self-selection guidance present", "result": "MET", "evidence": "perfect for anyone looking to support their energy, immunity, digestion, and overall wellbeing", "points_awarded": 1},
        ]},
        {"dimension": "e", "score": 2.2, "confidence": 0.82, "uncertainty_reason": None, "criteria_evaluation": [
            {"criterion": "Review count display appropriate to social proof maturity (< 50 = trust risk)", "result": "NOT_MET", "evidence": "32 Reviews displayed prominently - below 50-review credibility threshold", "points_awarded": 0},
            {"criterion": "Site-wide social proof present when on-page reviews below threshold", "result": "NOT_MET", "evidence": "not found in body - 500m Shakes sold appears only in site ticker, not product body", "points_awarded": 0},
            {"criterion": "Third-party certifications present", "result": "NOT_MET", "evidence": "not found on page", "points_awarded": 0},
            {"criterion": "Expert endorsement tied to verifiable credentials", "result": "NOT_MET", "evidence": "Kyle Crowley, our lead nutritionist - 'lead nutritionist' is not his title and not a regulated UK credential", "points_awarded": 0},
            {"criterion": "Manufacturing quality claim backed by something concrete", "result": "NOT_MET", "evidence": "not found on page", "points_awarded": 0},
        ]},
        {"dimension": "f", "score": 4.5, "confidence": 0.85, "uncertainty_reason": None, "criteria_evaluation": [
            {"criterion": "Page title contains primary search term beyond product name", "result": "NOT_MET", "evidence": "All In A.I. Greens | Go All In on Better Habits | Protein Works - no category keyword", "points_awarded": 0},
            {"criterion": "H1 aligned to natural search language", "result": "NOT_MET", "evidence": "Introducing \"All In\" A.I. Greens - not how anyone searches for this product", "points_awarded": 0},
            {"criterion": "Schema.org Product markup present", "result": "MET", "evidence": "has_schema: True", "points_awarded": 1},
            {"criterion": "Page contains standalone answer to 'what is this product for?'", "result": "MET", "evidence": "our next-generation greens formula, developed to revolutionise the way you fuel your body", "points_awarded": 2},
            {"criterion": "FAQ section present with conversational question format", "result": "MET", "evidence": "When should I drink \"All In\" A.I. Greens? / How do I make it?", "points_awarded": 1},
            {"criterion": "FAQ schema markup present", "result": "NOT_MET", "evidence": "not found in schema_types", "points_awarded": 0},
            {"criterion": "Entity clarity: brand + category unambiguous", "result": "NOT_MET", "evidence": "Opening copy does not state brand + category clearly", "points_awarded": 0},
        ]},
        {"dimension": "g", "score": 5.0, "confidence": 0.45,
         "uncertainty_reason": "Visual content cannot be verified from source HTML without vision API. Confidence reduced. image_count and has_video used as proxies.",
         "criteria_evaluation": [
            {"criterion": "Hero image shows product in context - not just packaging on white", "result": "PARTIALLY_MET", "evidence": "image: What Is AI Greens - suggests contextual image but cannot verify without vision API", "points_awarded": 1},
            {"criterion": "Video present on page", "result": "MET", "evidence": "has_video: True - video play button present, rare among PW PDPs", "points_awarded": 2},
            {"criterion": "Minimum 5 images in gallery", "result": "MET", "evidence": "image_count: 7", "points_awarded": 1},
            {"criterion": "At least one lifestyle image with human presence", "result": "PARTIALLY_MET", "evidence": "Cannot verify without vision API - confidence penalty applied", "points_awarded": 1},
            {"criterion": "Ingredient or formula visualised graphically", "result": "NOT_MET", "evidence": "Antioxidant Greens & Superfruit Blend (4459mg) - text only, no visual breakdown", "points_awarded": 0},
        ]},
        {"dimension": "h", "score": 3.8, "confidence": 0.72,
         "uncertainty_reason": "Above-fold placement and mobile viewport cannot be fully verified from static source.",
         "criteria_evaluation": []},
        {"dimension": "i", "score": 0.0, "confidence": 0.0,
         "uncertainty_reason": "No comparator URL provided - run with --compare to enable creative ideas dimension",
         "criteria_evaluation": []},
        {"dimension": "j", "score": 2.5, "confidence": 0.65,
         "uncertainty_reason": "Amazon scrape returned partial data - review count and A+ content unavailable.",
         "criteria_evaluation": []},
        {"dimension": "k", "score": 0.0, "confidence": 0.0,
         "uncertainty_reason": "Brand voice profile not cached - run without --demo to generate from live PW site",
         "criteria_evaluation": []},
    ],
    "critic_report": {
        "fuzzy_flags": [
            {"rec_id": "d-01", "ratio": 0.61, "evidence_snippet": "clean and fresh taste with hints of pineapple"},
        ],
        "critic_flags": {
            "contradictions": [
                {"rec_ids": ["a-01", "f-01"], "note": "a-01 recommends rewriting H1 for benefit clarity; f-01 recommends rewriting for search intent - both valid but should be coordinated into a single H1 change"},
            ],
            "suspicious_evidence": [
                {"rec_id": "d-01", "note": "Evidence quote 'clean and fresh taste' appears paraphrased - verify exact wording in FAQ source text"},
            ],
            "duplicates": [],
            "overall_quality": "medium",
        },
    },
    "routed_recommendations": [
        {"rec_id": "e-01", "dimension": "e", "priority": "P1",
         "title": "Replace low review count with site-wide social proof",
         "detail": "32 reviews displayed prominently is a trust liability at this volume. Replace with '500 million shakes sold' and '50,000 Trustpilot reviews, rated Excellent' near the CTA. Both figures are verified on PW's own site and dramatically outperform a low review count as a trust signal.",
         "evidence": "32 Reviews",
         "impact": "high", "effort": "low", "confidence": 0.92,
         "routing_note": "High confidence, low effort, high impact - implement immediately", "status": "new"},
        {"rec_id": "f-01", "dimension": "f", "priority": "P1",
         "title": "Add FAQPage schema markup to existing FAQ section",
         "detail": "The page already has 8 product-specific FAQ questions. Adding FAQPage schema takes under an hour of dev time and makes this content eligible for Google rich results and AI answer engine citations (Perplexity, ChatGPT). Zero new content required.",
         "evidence": "When should I drink \"All In\" A.I. Greens? / How do I make \"All In\" A.I. Greens?",
         "impact": "medium", "effort": "low", "confidence": 0.93,
         "routing_note": "Technical change, high confidence, existing content - queue for implementation", "status": "new"},
        {"rec_id": "h-01", "dimension": "h", "priority": "P1",
         "title": "Surface subscription saving amount on PDP",
         "detail": "Subscription is available but the saving percentage is not shown on the product page - it only appears at checkout. AG1 shows subscription saving above the fold. Add: 'Subscribe & save [X]% - just £[Y] per serving' immediately below the price, before the CTA.",
         "evidence": "subscription_available: True",
         "impact": "medium", "effort": "low", "confidence": 0.87,
         "routing_note": "High confidence, low effort - confirm saving % with the team then implement", "status": "new"},
        {"rec_id": "a-01", "dimension": "a", "priority": "P2",
         "title": "Rewrite H1 as benefit-led headline",
         "detail": "Current H1 'Introducing \"All In\" A.I. Greens' tells a first-time visitor nothing. Replace with outcome-led copy, e.g. 'Daily Greens for Energy, Immunity & Gut Health - 69 Superfoods in One Scoop'. Aligns with how people search and immediately answers 'what does this do for me?'",
         "evidence": "Introducing \"All In\" A.I. Greens",
         "impact": "high", "effort": "low", "confidence": 0.88,
         "routing_note": "High impact on SEO + first impression - human approval required before publishing", "status": "new"},
        {"rec_id": "c-01", "dimension": "c", "priority": "P2",
         "title": "Add in-house manufacturing statement to product body",
         "detail": "PW's manufacturing story (own facility in Liverpool, full supply chain traceability, in-house food scientists) is the single differentiator no competitor can copy. It appears on the brand team page and /why-protein-works. It appears nowhere on this PDP. Suggested copy: 'Made in our own facility in Liverpool - from formulation to fulfilment, we control every step.'",
         "evidence": "[not found on page]",
         "impact": "medium", "effort": "low", "confidence": 0.91,
         "routing_note": "Evidence not found on page - human verification of copy required before publishing", "status": "new"},
        {"rec_id": "c-02", "dimension": "c", "priority": "P2",
         "title": "Correct Kyle Crowley's title from 'lead nutritionist' to 'Chief Product Officer'",
         "detail": "The page states 'This is what Kyle Crowley, our lead nutritionist had to say'. His actual title is Chief Product Officer (CPO). This is factually wrong and an undersell - CPO conveys more organisational weight. Suggested: 'Kyle Crowley, Chief Product Officer at Protein Works'.",
         "evidence": "This is what Kyle Crowley, our lead nutritionist had to say about the product...",
         "impact": "medium", "effort": "low", "confidence": 0.95,
         "routing_note": "Factual correction - confirm title with HR before publishing", "status": "new"},
        {"rec_id": "d-01", "dimension": "d", "priority": "P3",
         "title": "Honest taste reframe - remove superlative claims contradicted by reviews",
         "detail": "The FAQ states AI Greens has a 'clean and fresh taste'. Published reviews describe it as earthy, strong, or challenging. Honest reframe: 'AI Greens has a strong, earthy flavour - that's what 69 real food ingredients taste like. Add to juice or a smoothie.' This converts a liability into proof of substance.",
         "evidence": "\"All In\" A.I. Greens has a clean and fresh taste with hints of pineapple and apple",
         "impact": "high", "effort": "low", "confidence": 0.55,
         "routing_note": "Low confidence (0.55) - taste review sentiment needs direct review corpus analysis. 4h SLA.",
         "status": "existing", "first_seen": "20260610T120000Z", "days_open": 15, "stale_flag": "CRITICAL_OVERDUE"},
    ],
    "review_insights": {
        "sentiment": "mixed",
        "top_praise": [
            "Noticeable energy improvement",
            "Convenient single-scoop daily habit",
            "Digestive health benefits felt quickly",
        ],
        "top_complaints": [
            "Strong earthy flavour difficult to drink plain",
            "Clumps when mixed with water",
            "Price feels high relative to perceived scoop size",
        ],
        "themes": [
            "Taste is polarising - acquired flavour, better blended",
            "Energy and focus benefits noticed within 1-2 weeks",
            "Gut health and digestion consistently praised",
            "Mixing instructions unclear - many first-timers add too little liquid",
            "Repeat purchase rate appears high despite taste comments",
        ],
        "claim_review_gaps": [
            {
                "claim": '"All In" A.I. Greens has a clean and fresh taste with hints of pineapple and apple',
                "review_evidence": "Reviews describe the taste as earthy, strong, or 'an acquired taste' - several mention mixing with juice to mask it",
                "gap": "Page claims 'clean and fresh'; reviews consistently describe 'earthy' or 'strong' - a material discrepancy that could drive returns",
            },
            {
                "claim": "supports sustained energy levels",
                "review_evidence": "Multiple reviews specifically mention improved energy and reduced afternoon fatigue",
                "gap": None,
            },
        ],
        "review_velocity_note": "Reviews appear spread across 6+ months with a concentration in Q4 2025, consistent with PW's ~3 month review publication lag after purchase.",
    },
    "uplift_checks": [
        {"check": "trust_signal_ceiling", "result": "WARNING", "value": 5, "threshold": 3,
         "detail": "5 trust signal types detected - Baymard data shows >3 types can reduce conversion vs. 1-3"},
        {"check": "return_policy_on_pdp", "result": "FAIL",
         "detail": "No return policy language detected on PDP - 60% of shoppers look for this specifically on the product page (Baymard)"},
        {"check": "pagespeed_mobile", "result": "WARNING", "value": 62, "threshold": 80,
         "detail": "Mobile PageSpeed score 62 - below 80 threshold (conversion penalty range for supplement brands; 70%+ of purchases happen on mobile)"},
    ],
}

DIMENSION_NAMES = {
    "a": "Headline Clarity", "b": "Benefit Hierarchy", "c": "Product Positioning",
    "d": "Customer Objections", "e": "Trust Signals", "f": "SEO & AEO",
    "g": "Visual Messaging", "h": "DTC Benchmark", "i": "Creative Ideas",
    "j": "Channel Comparison", "k": "Brand Voice",
}

DIMENSION_OWNER = {
    "a": "CRO / Product", "b": "CRO / Product", "c": "CRO / Product",
    "d": "CRO / Product", "e": "CRO / Product", "f": "Tech",
    "g": "Brand Voice",   "h": "CRO / Product", "i": "Brand Voice",
    "j": "Analytics",     "k": "Brand Voice",
}

COMMERCIAL_ACTION_LIMIT = 10
IMPROVEMENT_ACTION_LIMIT = 14
PRIORITY_RANK = {"P0": 0, "P1": 1, "P2": 2, "P3": 3, "P4": 4}
IMPACT_RANK = {"high": 0, "medium": 1, "low": 2}
EFFORT_RANK = {"low": 0, "medium": 1, "high": 2}

ACTION_THEMES: list[tuple[str, tuple[str, ...]]] = [
    ("claims_governance", ("172 health", "health benefits", "substantiat", "authorised claim", "compliance", "prohibited")),
    ("credential_fix", ("kyle crowley", "lead nutritionist", "chief product officer", "cpo", "registered dietitian", "regulated credential", "credential")),
    ("hero_clarity", ("h1", "headline", "sub-headline", "subheading", "above fold", "tagline", "hero", "audience", "target", "use-case", "category")),
    ("benefit_outcomes", ("benefit", "outcome", "bullet", "ingredient-led", "customer perspective", "review language", "emotional hook")),
    ("buy_direct", ("buy direct", "buy here", "amazon", "dtc", "direct-purchase", "loyalty", "subscription", "subscribe", "save", "prime")),
    ("trust_proof", ("trustpilot", "social proof", "500m", "50,000", "award", "certification", "guarantee", "money-back", "quality seal", "third-party")),
    ("manufacturing_expertise", ("manufacturing", "pw campus", "in-house", "facility", "liverpool", "expert", "credential", "nutritionist", "kyle crowley", "dietitian")),
    ("price_value", ("price", "cost-per", "per-serving", "per 100g", "value", "size", "variant")),
    ("risk_objections", ("taste", "caffeine", "sleep", "dosage", "warning", "objection", "claim", "reframe")),
    ("product_tiering", ("tier", "black", "gold", "platinum")),
    ("visual_media", ("image", "visual", "video", "gallery", "badge", "module")),
    ("technical_visibility", ("schema", "faq", "seo", "aeo", "pagespeed", "hreflang", "structured data")),
]

THEME_LABELS = {
    "claims_governance": "Fix claim substantiation",
    "credential_fix": "Correct expert credentials",
    "hero_clarity": "Clarify the hero message",
    "benefit_outcomes": "Rewrite benefits as outcomes",
    "buy_direct": "Build the direct-buy case",
    "trust_proof": "Move trust proof near the CTA",
    "manufacturing_expertise": "Make expertise and manufacture credible",
    "price_value": "Add value and price context",
    "risk_objections": "Resolve buyer objections",
    "product_tiering": "Clarify product tiering",
    "visual_media": "Use visuals as proof",
    "technical_visibility": "Fix technical visibility",
}

COMMERCIAL_RATIONALES = {
    "claims_governance": "Reduces regulatory and trust risk by ensuring bold product claims can be defended before they reach customers.",
    "credential_fix": "Protects credibility by replacing vague or inaccurate expertise claims with verifiable named credentials.",
    "hero_clarity": "Helps first-time visitors understand the product faster, reducing bounce before they reach the purchase controls.",
    "benefit_outcomes": "Turns feature scanning into buyer motivation by making the value clear in the language customers use.",
    "buy_direct": "Gives shoppers a reason to complete the purchase on PW instead of defaulting to Amazon or another retailer.",
    "trust_proof": "Reduces purchase hesitation at the decision point by placing stronger proof beside the CTA and product rating.",
    "manufacturing_expertise": "Makes PW's ownable credibility visible, which can support premium pricing and reduce quality concerns.",
    "price_value": "Makes value easier to justify before checkout, especially where size, serving count, or price comparisons matter.",
    "risk_objections": "Answers the doubts most likely to stop purchase, lowering the need for visitors to leave the PDP for reassurance.",
    "product_tiering": "Helps the team decide whether the product needs a clearer range position before making louder commercial claims.",
    "visual_media": "Uses visual proof to make claims easier to believe and faster to process on mobile.",
    "technical_visibility": "Improves discoverability and machine readability without changing the customer-facing proposition.",
}

COMMERCIAL_THEMES = {
    "hero_clarity",
    "benefit_outcomes",
    "buy_direct",
    "trust_proof",
    "price_value",
    "risk_objections",
}

PRIORITY_COLORS = {"P0": "#dc2626", "P1": "#16a34a", "P2": "#d97706", "P3": "#ea580c", "P4": "#6b7280"}
IMPACT_COLORS = {"high": "#dc2626", "medium": "#d97706", "low": "#16a34a"}
STATUS_COLORS = {"new": "#f0c040", "existing": "#6b7280", "resolved": "#16a34a"}
STALE_COLORS = {
    "OVERDUE": "#d97706",
    "CRITICAL_OVERDUE": "#dc2626",
    "PROMOTED_FROM_BACKLOG": "#9333ea",
}
COMPLIANCE_COLORS = {
    "PERMITTED": "#16a34a", "CONDITIONAL": "#d97706",
    "POTENTIAL_BREACH": "#ea580c", "PROHIBITED": "#dc2626", "WATCHLIST": "#9333ea",
}
FLAG_COLORS = {"CRITICAL": "#dc2626", "LOW": "#d97706", "ADEQUATE": "#16a34a"}
UPLIFT_RESULT_COLORS = {"PASS": "#16a34a", "FAIL": "#dc2626", "WARNING": "#d97706", "SKIPPED": "#6b7280"}


def _e(text: Any) -> str:
    """HTML-escape a value."""
    return html.escape(str(text) if text is not None else "")


def _short_text(text: Any, limit: int = 260) -> str:
    """Return a compact display version without cutting mid-word when possible."""
    value = " ".join(str(text or "").split())
    if len(value) <= limit:
        return value
    clipped = value[:limit].rsplit(" ", 1)[0].rstrip(" .,;:")
    return clipped + "..."


def _expand_if_long(text: Any, limit: int = 260, label: str = "More context") -> str:
    """Render an expandable full text block only when compacting hides content."""
    value = " ".join(str(text or "").split())
    if len(value) <= limit:
        return ""
    return (
        f'<details class="more-context">'
        f'<summary>{_e(label)}</summary>'
        f'<p>{_e(value)}</p>'
        f'</details>'
    )


def _badge(text: str, color: str) -> str:
    """Render a small coloured pill badge."""
    return (
        f'<span style="display:inline-block;padding:2px 8px;border-radius:4px;'
        f'font-size:11px;font-weight:700;color:{color};border:1px solid {color}">'
        f'{_e(text)}</span>'
    )


def _overall_score(dim_results: list) -> tuple:
    """Return (mean score, verdict string) across scored dimensions."""
    scored = [r for r in dim_results if r.get("confidence", 0) > 0 and r.get("score", 0) > 0]
    if not scored:
        return 0.0, "Insufficient data"
    mean = sum(r["score"] for r in scored) / len(scored)
    if mean >= 7:
        verdict = "Strong - well optimised"
    elif mean >= 5:
        verdict = "Moderate - several clear improvement opportunities"
    elif mean >= 3:
        verdict = "Weak - significant gaps, prioritised action needed"
    else:
        verdict = "Critical - fundamental conversion barriers present"
    return mean, verdict


def _score_bar(dim_result: dict) -> str:
    """Render a dimension score bar with expandable criteria breakdown."""
    dim_id = dim_result.get("dimension", "?")
    score = dim_result.get("score", 0)
    confidence = dim_result.get("confidence", 0)
    uncertainty = dim_result.get("uncertainty_reason")
    criteria = dim_result.get("criteria_evaluation", [])
    name = DIMENSION_NAMES.get(dim_id, dim_id.upper())
    pct = min(100, max(0, score * 10))
    color = "#16a34a" if score >= 7 else "#d97706" if score >= 4 else "#dc2626"

    skip_note = ""
    if confidence == 0 and uncertainty:
        skip_note = f'<p style="color:#6b7280;font-size:11px;font-style:italic;margin-top:4px">{_e(uncertainty)}</p>'

    criteria_html = ""
    if criteria:
        rows = ""
        for c in criteria:
            result = c.get("result", "")
            r_color = {"MET": "#16a34a", "PARTIALLY_MET": "#d97706", "NOT_MET": "#dc2626"}.get(result, "#6b7280")
            pts = c.get("points_awarded", 0)
            evidence = c.get("evidence", "")
            ev_display = (
                f'<span style="color:#f0c040;font-size:10px">&ldquo;{_e(evidence)}&rdquo;</span>'
                if evidence and evidence != "not found on page"
                else f'<span style="color:#475569;font-size:10px;font-style:italic">{_e(evidence)}</span>'
            )
            rows += (
                f'<tr>'
                f'<td style="padding:5px 8px;color:#cbd5e1;font-size:11px;vertical-align:top">{_e(c.get("criterion",""))}</td>'
                f'<td style="padding:5px 8px;text-align:center;vertical-align:top;white-space:nowrap"><span style="color:{r_color};font-weight:700;font-size:10px">{_e(result)}</span></td>'
                f'<td style="padding:5px 8px;vertical-align:top">{ev_display}</td>'
                f'<td style="padding:5px 8px;text-align:right;color:{r_color};font-size:11px;vertical-align:top;white-space:nowrap">+{pts}</td>'
                f'</tr>'
            )
        criteria_html = (
            f'<details style="margin-top:6px">'
            f'<summary style="color:#64748b;font-size:11px;cursor:pointer;list-style:none;user-select:none">&#9658; Show rubric breakdown</summary>'
            f'<div style="overflow-x:auto;margin-top:6px"><table style="width:100%;border-collapse:collapse">'
            f'<thead><tr>'
            f'<th style="padding:4px 8px;text-align:left;color:#64748b;font-size:10px;text-transform:uppercase;border-bottom:1px solid #1e2a3a">Criterion</th>'
            f'<th style="padding:4px 8px;color:#64748b;font-size:10px;text-transform:uppercase;border-bottom:1px solid #1e2a3a">Result</th>'
            f'<th style="padding:4px 8px;color:#64748b;font-size:10px;text-transform:uppercase;border-bottom:1px solid #1e2a3a">Evidence from page</th>'
            f'<th style="padding:4px 8px;text-align:right;color:#64748b;font-size:10px;text-transform:uppercase;border-bottom:1px solid #1e2a3a">Pts</th>'
            f'</tr></thead><tbody>{rows}</tbody></table></div></details>'
        )

    return (
        f'<div style="margin-bottom:16px">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:4px">'
        f'<span style="color:#e2e8f0;font-size:13px;font-weight:600">{_e(name)}</span>'
        f'<span style="color:{color};font-weight:700;font-size:13px">{"&mdash;" if confidence == 0 else f"{score:.1f}/10"}'
        f'<span style="color:#475569;font-size:10px"> conf {confidence:.0%}</span></span>'
        f'</div>'
        f'<div style="background:#1e2a3a;border-radius:4px;height:6px">'
        f'<div style="width:{pct if confidence > 0 else 0}%;height:100%;background:{color};border-radius:4px"></div></div>'
        f'{skip_note}{criteria_html}'
        f'</div>'
    )


def _compliance_row(flag: dict) -> str:
    """Render a single compliance flag table row."""
    cls = flag.get("classification", "")
    color = COMPLIANCE_COLORS.get(cls, "#6b7280")
    return (
        f'<tr><td style="padding:8px 12px;color:#e2e8f0;font-size:13px;vertical-align:top">{_e(flag.get("claim",""))}</td>'
        f'<td style="padding:8px 12px;vertical-align:top">{_badge(cls, color)}</td>'
        f'<td style="padding:8px 12px;color:#94a3b8;font-size:12px;vertical-align:top">{_e(flag.get("note",""))}</td></tr>'
    )


def _impact_label(rec: dict) -> str:
    """Return marketer-readable expected impact."""
    impact = rec.get("impact", "medium").lower()
    dimension = rec.get("dimension", "")
    dim_name = DIMENSION_NAMES.get(dimension, str(dimension)).lower()
    if "seo" in dim_name:
        focus = "search visibility and answer-engine clarity"
    elif "trust" in dim_name:
        focus = "buyer confidence near the CTA"
    elif "headline" in dim_name:
        focus = "first-impression clarity"
    elif "objection" in dim_name:
        focus = "objection handling and returns risk"
    elif "benchmark" in dim_name:
        focus = "checkout confidence and subscription uptake"
    elif "positioning" in dim_name:
        focus = "brand differentiation"
    else:
        focus = "conversion confidence"
    return f"{impact.capitalize()} expected impact on {focus}"


def _effort_label(rec: dict) -> str:
    """Return marketer-readable effort estimate."""
    title = (rec.get("title") or "").lower()
    detail = (rec.get("detail") or "").lower()
    if "schema" in title or "schema" in detail:
        return "Dev required; no new copy needed"
    if "title" in title or "factual" in detail or "confirm" in detail:
        return "CMS copy edit plus internal confirmation"
    if rec.get("evidence") == "[not found on page]":
        return "Copy addition; human verification required"
    effort = rec.get("effort", "medium").lower()
    return {
        "low": "Low effort; copy/CMS change",
        "medium": "Medium effort; copy plus layout or dev support",
        "high": "High effort; cross-functional implementation",
    }.get(effort, "Effort to confirm")


def _before_after(rec: dict) -> tuple[str, str]:
    """Infer safe current-state and suggested-change text from existing recommendation data."""
    evidence = rec.get("evidence") or "[not found on page]"
    current = "Current state: " + evidence
    detail = rec.get("detail", "")
    suggested = detail
    markers = ["Suggested copy:", "Suggested:", "Replace with", "Add:", "Suggested options:"]
    for marker in markers:
        if marker in detail:
            suggested = detail.split(marker, 1)[1].strip()
            suggested = marker.rstrip(":") + ": " + suggested
            break
    return current, suggested


def _rec_card(rec: dict) -> str:
    """Render a marketer-facing recommendation action card."""
    p_color = PRIORITY_COLORS.get(rec.get("priority", "P4"), "#6b7280")
    i_color = IMPACT_COLORS.get(rec.get("impact", "medium"), "#6b7280")
    current, suggested = _before_after(rec)
    detail = rec.get("detail", "")
    return (
        f'<div class="action-card" style="border-left-color:{p_color}">'
        f'<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px">'
        f'<div style="flex:1">'
        f'<div style="display:flex;align-items:center;gap:8px;margin-bottom:8px;flex-wrap:wrap">'
        f'{_badge(rec.get("priority",""), p_color)} {_badge(rec.get("impact","").upper() + " IMPACT", i_color)} {_badge(rec.get("effort","").upper() + " EFFORT", "#6b7280")}'
        f'</div>'
        f'<h3 class="action-title">{_e(rec.get("title",""))}</h3>'
        f'<div class="action-grid">'
        f'<div><div class="action-label">Why this matters</div><p>{_e(_short_text(detail, 240))}</p>{_expand_if_long(detail, 240)}</div>'
        f'<div><div class="action-label">Expected impact</div><p>{_e(_impact_label(rec))}</p>'
        f'<div class="action-label" style="margin-top:10px">Effort estimate</div><p>{_e(_effort_label(rec))}</p></div>'
        f'</div>'
        f'<div class="before-after">'
        f'<div><div class="action-label">Current state</div><p>{_e(_short_text(current, 180))}</p>{_expand_if_long(current, 180)}</div>'
        f'<div><div class="action-label">Suggested change</div><p>{_e(_short_text(suggested, 220))}</p>{_expand_if_long(suggested, 220)}</div>'
        f'</div>'
        f'{_approval_controls()}'
        f'</div>'
        f'<span style="color:#64748b;font-size:11px;white-space:nowrap">{_e(rec.get("rec_id",""))}</span>'
        f'</div></div>'
    )


def _approval_controls(compact: bool = False) -> str:
    """Render prototype approval controls for recommendation feedback."""
    note = (
        "Prototype control - v2 would log this to the approval queue, analytics loop, and Magento workflow."
        if not compact else
        "Prototype approval control."
    )
    compact_class = " compact" if compact else ""
    return (
        f'<div class="approval-box{compact_class}" data-state="pending">'
        f'<div class="approval-title">Approval decision</div>'
        f'<div class="approval-actions">'
        f'<button type="button" class="approval-btn approve" onclick="setApprovalState(this, \'approve\')">Approve</button>'
        f'<button type="button" class="approval-btn edit" onclick="setApprovalState(this, \'edit\')">Edit</button>'
        f'<button type="button" class="approval-btn reject" onclick="setApprovalState(this, \'reject\')">Reject</button>'
        f'</div>'
        f'<div class="approval-panel approve-panel">'
        f'<p>Approved. Ready for the implementation queue.</p>'
        f'<div class="approval-actions secondary">'
        f'<button type="button" class="approval-btn post" onclick="finishApprovalAction(this, \'post\')">Post to site</button>'
        f'</div></div>'
        f'<div class="approval-panel edit-panel">'
        f'<p>Thanks for your feedback. Adjust the proposed copy before approval.</p>'
        f'<textarea class="approval-textarea" placeholder="Edit recommendation or final copy..."></textarea>'
        f'<div class="approval-actions secondary">'
        f'<button type="button" class="approval-btn post" onclick="finishApprovalAction(this, \'post\')">Post to site</button>'
        f'<button type="button" class="approval-btn save" onclick="finishApprovalAction(this, \'save\')">Save for later</button>'
        f'</div></div>'
        f'<div class="approval-panel reject-panel">'
        f'<p>Thanks for your feedback. Add a reason so the system can learn from the decision.</p>'
        f'<textarea class="approval-textarea" placeholder="Reason for rejection..."></textarea>'
        f'<div class="approval-actions secondary">'
        f'<button type="button" class="approval-btn save" onclick="finishApprovalAction(this, \'reject\')">Log reason</button>'
        f'</div></div>'
        f'<p class="approval-note">{note}</p>'
        f'<p class="approval-result"></p>'
        f'</div>'
    )


def _stale_badge(rec: dict) -> str:
    """Render stale/overdue badge if applicable."""
    stale = rec.get("stale_flag")
    if not stale:
        return ""
    color = STALE_COLORS.get(stale, "#6b7280")
    days = rec.get("days_open", 0)
    label = f"{stale} ({days}d)" if days else stale
    return f' {_badge(label, color)}'


def _rec_sort_key(rec: dict) -> tuple[int, int, int, float]:
    """Sort strongest recommendations first."""
    return (
        PRIORITY_RANK.get(rec.get("priority", "P4"), 9),
        IMPACT_RANK.get(str(rec.get("impact", "medium")).lower(), 9),
        EFFORT_RANK.get(str(rec.get("effort", "medium")).lower(), 9),
        -float(rec.get("confidence", 0) or 0),
    )


def _recommendation_theme(rec: dict) -> str:
    """Return a deterministic cross-dimension action theme for consolidation."""
    text = " ".join(
        str(rec.get(k, ""))
        for k in ("title", "detail", "evidence", "dimension")
    ).lower()
    text = re.sub(r"[^a-z0-9£$.,%/+ -]", " ", text)
    for theme, needles in ACTION_THEMES:
        if any(n in text for n in needles):
            return theme
    return f"single::{rec.get('rec_id', '')}"


def _owner_for_rec(rec: dict) -> str:
    return DIMENSION_OWNER.get(rec.get("dimension", ""), "Other")


def _merge_priority(current: str, candidate: str) -> str:
    return current if PRIORITY_RANK.get(current, 9) <= PRIORITY_RANK.get(candidate, 9) else candidate


def _merge_impact(current: str, candidate: str) -> str:
    return current if IMPACT_RANK.get(current, 9) <= IMPACT_RANK.get(candidate, 9) else candidate


def _merge_effort(current: str, candidate: str) -> str:
    return current if EFFORT_RANK.get(current, 9) >= EFFORT_RANK.get(candidate, 9) else candidate


def _consolidate_recommendations(recs: list[dict]) -> list[dict]:
    """Merge repeated recommendations into a marketer-facing action queue."""
    groups: dict[str, dict] = {}
    for rec in sorted(recs, key=_rec_sort_key):
        theme = _recommendation_theme(rec)
        group = groups.get(theme)
        if not group:
            merged = dict(rec)
            merged["theme"] = theme
            merged["action_label"] = THEME_LABELS.get(theme, rec.get("title", "Action"))
            merged["commercial_rationale"] = COMMERCIAL_RATIONALES.get(
                theme,
                "Prioritised because the underlying rubric found a measurable PDP gap with page evidence.",
            )
            merged["source_rec_ids"] = [rec.get("rec_id", "")]
            merged["source_dimensions"] = [rec.get("dimension", "")]
            merged["source_owners"] = [_owner_for_rec(rec)]
            merged["source_actions"] = [{
                "rec_id": rec.get("rec_id", ""),
                "dimension": rec.get("dimension", ""),
                "owner": _owner_for_rec(rec),
                "title": rec.get("title", ""),
                "detail": rec.get("detail", ""),
            }]
            groups[theme] = merged
            continue

        group["priority"] = _merge_priority(group.get("priority", "P4"), rec.get("priority", "P4"))
        group["impact"] = _merge_impact(group.get("impact", "medium"), rec.get("impact", "medium"))
        group["effort"] = _merge_effort(group.get("effort", "medium"), rec.get("effort", "medium"))
        group["confidence"] = max(float(group.get("confidence", 0) or 0), float(rec.get("confidence", 0) or 0))
        if rec.get("rec_id") not in group["source_rec_ids"]:
            group["source_rec_ids"].append(rec.get("rec_id", ""))
        if rec.get("dimension") not in group["source_dimensions"]:
            group["source_dimensions"].append(rec.get("dimension", ""))
        owner = _owner_for_rec(rec)
        if owner not in group["source_owners"]:
            group["source_owners"].append(owner)
        group["source_actions"].append({
            "rec_id": rec.get("rec_id", ""),
            "dimension": rec.get("dimension", ""),
            "owner": owner,
            "title": rec.get("title", ""),
            "detail": rec.get("detail", ""),
        })

    consolidated = sorted(groups.values(), key=_rec_sort_key)
    for rec in consolidated:
        if len(rec.get("source_rec_ids", [])) > 1:
            rec["rec_id"] = f'{rec["source_rec_ids"][0]} +{len(rec["source_rec_ids"]) - 1}'
            dims = [
                DIMENSION_NAMES.get(d, d)
                for d in rec.get("source_dimensions", [])
                if d
            ]
            rec["routing_note"] = (
                f"Consolidated from {len(rec['source_rec_ids'])} related audit findings"
                + (f": {', '.join(dims[:3])}" if dims else "")
                + ("..." if len(dims) > 3 else "")
            )
    return consolidated


def _split_action_sections(recs: list[dict]) -> tuple[list[dict], list[dict]]:
    """Return (commercial action plan, improvement backlog)."""
    commercial = [r for r in recs if r.get("theme") in COMMERCIAL_THEMES]
    backlog = [r for r in recs if r.get("theme") not in COMMERCIAL_THEMES]
    return commercial[:COMMERCIAL_ACTION_LIMIT], backlog[:IMPROVEMENT_ACTION_LIMIT]


def _rec_row(rec: dict) -> str:
    """Render a full recommendations table row."""
    p = rec.get("priority", "P4")
    p_color = PRIORITY_COLORS.get(p, "#6b7280")
    i_color = IMPACT_COLORS.get(rec.get("impact", "medium"), "#6b7280")
    s_color = STATUS_COLORS.get(rec.get("status", "new"), "#6b7280")
    evidence = rec.get("evidence", "")
    detail = rec.get("detail", "")
    ev_display = (
        f'<blockquote style="margin:6px 0 0;padding:4px 8px;border-left:2px solid #f0c040;color:#f0c040;font-size:11px;font-style:italic">{_e(_short_text(evidence, 160))}</blockquote>{_expand_if_long(evidence, 160, "Full evidence")}'
        if evidence and evidence != "[not found on page]"
        else (f'<span style="color:#475569;font-size:11px;font-style:italic">[not found on page]</span>' if evidence == "[not found on page]" else "")
    )
    days_open = rec.get("days_open", 0)
    age_display = f'<br><span style="color:#475569;font-size:10px">{days_open}d open</span>' if days_open > 0 else ""
    source_owners = rec.get("source_owners") or [DIMENSION_OWNER.get(rec.get("dimension", ""), "Other")]
    owner = source_owners[0] if source_owners else "Other"
    owner_label = owner if len(source_owners) == 1 else "Mixed: " + ", ".join(source_owners[:3])
    source_ids = rec.get("source_rec_ids") or []
    source_actions = rec.get("source_actions") or []
    source_html = ""
    if len(source_actions) > 1:
        source_items = "".join(
            f'<li><strong>{_e(a.get("rec_id",""))}</strong> '
            f'{_e(DIMENSION_NAMES.get(a.get("dimension",""), a.get("dimension","")))}'
            f' &mdash; {_e(_short_text(a.get("title",""), 90))}</li>'
            for a in source_actions
        )
        source_html = (
            f'<details class="more-context"><summary>Merged source actions ({len(source_actions)})</summary>'
            f'<ul style="margin-top:6px;padding-left:16px;color:#94a3b8;font-size:11px">{source_items}</ul></details>'
        )
    rationale = rec.get("commercial_rationale", "")
    rationale_cell = (
        f'<td style="padding:10px 12px;color:#cbd5e1;font-size:11px;vertical-align:top">{_e(rationale)}</td>'
        if rationale else
        '<td style="padding:10px 12px;color:#475569;font-size:11px;vertical-align:top">Not scored as a direct commercial lever; keep as quality, governance or technical improvement.</td>'
    )
    return (
        f'<tr class="rec-row" data-priority="{_e(p)}" data-impact="{_e(rec.get("impact",""))}" data-owner="{_e(owner)}">'
        f'<td style="padding:10px 12px;color:#64748b;font-size:11px;white-space:nowrap;vertical-align:top">{_e(rec.get("rec_id",""))}</td>'
        f'<td style="padding:10px 12px;color:#94a3b8;font-size:12px;vertical-align:top;white-space:nowrap">'
        f'{_e(DIMENSION_NAMES.get(rec.get("dimension",""), rec.get("dimension","")))}'
        f'<br><span style="color:#475569;font-size:10px">{_e(owner_label)}</span></td>'
        f'<td style="padding:10px 12px;vertical-align:top"><strong style="color:#e2e8f0;font-size:13px">{_e(rec.get("title",""))}</strong><br>'
        f'<span style="color:#94a3b8;font-size:12px">{_e(_short_text(detail, 220))}</span>{_expand_if_long(detail, 220)}{ev_display}{source_html}</td>'
        f'{rationale_cell}'
        f'<td style="padding:10px 12px;text-align:center;vertical-align:top">{_badge(rec.get("impact","").upper(), i_color)}</td>'
        f'<td style="padding:10px 12px;text-align:center;vertical-align:top">{_badge(rec.get("effort","").upper(), "#6b7280")}</td>'
        f'<td style="padding:10px 12px;text-align:center;vertical-align:top">{_badge(p, p_color)}</td>'
        f'<td style="padding:10px 12px;color:#475569;font-size:11px;vertical-align:top">{_e(rec.get("routing_note",""))}</td>'
        f'<td style="padding:10px 12px;text-align:center;vertical-align:top">{_badge(rec.get("status","new").upper(), s_color)}{_stale_badge(rec)}{age_display}</td>'
        f'<td style="padding:10px 12px;vertical-align:top;min-width:170px">{_approval_controls(compact=True)}</td>'
        f'</tr>'
    )


def _critic_panel(critic_report: dict) -> str:
    """Render a collapsible analysis quality panel (team-facing, not marketer-facing)."""
    if not critic_report:
        return ""
    fuzzy = critic_report.get("fuzzy_flags", [])
    cf = critic_report.get("critic_flags", {})
    contradictions = cf.get("contradictions", [])
    suspicious = cf.get("suspicious_evidence", [])
    duplicates = cf.get("duplicates", [])
    quality = cf.get("overall_quality", "high")
    total_flags = len(fuzzy) + len(contradictions) + len(suspicious) + len(duplicates)
    if total_flags == 0 and quality == "high":
        return (
            '<details style="margin-bottom:20px">'
            '<summary style="color:#475569;font-size:11px;cursor:pointer;list-style:none;padding:8px 0">&#9658; Analysis quality check - no issues found</summary>'
            '</details>'
        )
    quality_color = "#16a34a" if quality == "high" else "#d97706" if quality == "medium" else "#dc2626"
    rows = ""
    for f in fuzzy:
        rows += (
            f'<tr><td style="padding:6px 10px;color:#94a3b8;font-size:11px">{_e(f.get("rec_id",""))}</td>'
            f'<td style="padding:6px 10px"><span style="color:#d97706;font-size:11px;font-weight:700">FUZZY MATCH</span></td>'
            f'<td style="padding:6px 10px;color:#94a3b8;font-size:11px">Evidence match ratio: {f.get("ratio","?")} &mdash; {_e(f.get("evidence_snippet",""))}</td></tr>'
        )
    for c in contradictions:
        rows += (
            f'<tr><td style="padding:6px 10px;color:#94a3b8;font-size:11px">{_e(", ".join(c.get("rec_ids",[])))}</td>'
            f'<td style="padding:6px 10px"><span style="color:#ea580c;font-size:11px;font-weight:700">CONTRADICTION</span></td>'
            f'<td style="padding:6px 10px;color:#94a3b8;font-size:11px">{_e(c.get("note",""))}</td></tr>'
        )
    for s in suspicious:
        rows += (
            f'<tr><td style="padding:6px 10px;color:#94a3b8;font-size:11px">{_e(s.get("rec_id",""))}</td>'
            f'<td style="padding:6px 10px"><span style="color:#d97706;font-size:11px;font-weight:700">SUSPICIOUS EVIDENCE</span></td>'
            f'<td style="padding:6px 10px;color:#94a3b8;font-size:11px">{_e(s.get("note",""))}</td></tr>'
        )
    for d in duplicates:
        rows += (
            f'<tr><td style="padding:6px 10px;color:#94a3b8;font-size:11px">{_e(", ".join(d.get("rec_ids",[])))}</td>'
            f'<td style="padding:6px 10px"><span style="color:#6b7280;font-size:11px;font-weight:700">DUPLICATE</span></td>'
            f'<td style="padding:6px 10px;color:#94a3b8;font-size:11px">{_e(d.get("note",""))}</td></tr>'
        )
    return (
        f'<details style="margin-bottom:20px">'
        f'<summary style="color:#475569;font-size:11px;cursor:pointer;list-style:none;padding:8px 0">'
        f'&#9658; Analysis quality &mdash; <span style="color:{quality_color};font-weight:700">{quality.upper()}</span>'
        f' &nbsp;&middot;&nbsp; {total_flags} flag(s)</summary>'
        f'<div style="background:#0d1526;border:1px solid #1e2a3a;border-radius:6px;padding:12px;margin-top:8px">'
        f'<p style="color:#475569;font-size:11px;margin-bottom:8px">Team-facing quality flags. Fuzzy match failures and contradictions are automatically routed to P2 for human review.</p>'
        f'<table><thead><tr>'
        f'<th style="font-size:10px">Rec ID(s)</th><th style="font-size:10px">Type</th><th style="font-size:10px">Detail</th>'
        f'</tr></thead><tbody>{rows}</tbody></table></div></details>'
    )


def _review_intelligence_section(review_insights: dict) -> str:
    """Return HTML card for the Review Intelligence section."""
    if not review_insights or review_insights.get("status") == "no_reviews":
        return (
            '<div class="card">'
            '<h2>Review Intelligence</h2>'
            '<p style="color:#94a3b8;font-size:13px">No review text available - run full analysis once reviews are published.</p>'
            '</div>'
        )
    if review_insights.get("status") == "error":
        return (
            '<div class="card">'
            '<h2>Review Intelligence</h2>'
            f'<p style="color:#ef4444;font-size:13px">Review analysis error: {_e(str(review_insights.get("error","unknown")))}</p>'
            '</div>'
        )
    sentiment = review_insights.get("sentiment") or "unknown"
    sentiment_colour = {"positive": "#22c55e", "mixed": "#f59e0b", "negative": "#ef4444"}.get(sentiment, "#94a3b8")
    praise = review_insights.get("top_praise") or []
    complaints = review_insights.get("top_complaints") or []
    themes = review_insights.get("themes") or []
    gaps = review_insights.get("claim_review_gaps") or []
    velocity = review_insights.get("review_velocity_note") or ""
    praise_html = "".join(f'<li style="color:#94a3b8;font-size:12px;margin-bottom:3px">{_e(p)}</li>' for p in praise)
    complaints_html = "".join(f'<li style="color:#94a3b8;font-size:12px;margin-bottom:3px">{_e(c)}</li>' for c in complaints)
    themes_html = "".join(f'<li style="color:#475569;font-size:11px;margin-bottom:2px">{_e(t)}</li>' for t in themes)
    gap_rows = ""
    for g in gaps:
        gap = g.get("gap")
        if gap:
            gap_cell = f'<td style="padding:6px 10px"><span style="color:#f59e0b;font-size:11px;font-weight:700">Discrepancy</span> &mdash; <span style="color:#94a3b8;font-size:11px">{_e(gap)}</span></td>'
        else:
            gap_cell = '<td style="padding:6px 10px"><span style="color:#22c55e;font-size:11px;font-weight:700">Supported</span></td>'
        gap_rows += (
            f'<tr><td style="padding:6px 10px;color:#94a3b8;font-size:11px"><em>{_e(g.get("claim",""))}</em></td>'
            f'<td style="padding:6px 10px;color:#94a3b8;font-size:11px">{_e(g.get("review_evidence",""))}</td>'
            f'{gap_cell}</tr>'
        )
    gap_table = (
        '<div style="overflow-x:auto;margin-top:12px"><table><thead><tr>'
        '<th style="font-size:10px">Page Claim</th><th style="font-size:10px">Review Evidence</th><th style="font-size:10px">Gap</th>'
        f'</tr></thead><tbody>{gap_rows}</tbody></table></div>'
    ) if gap_rows else ""
    return (
        '<div id="reviews" class="card">'
        '<h2>Review Intelligence</h2>'
        '<div class="grid2" style="margin-bottom:16px">'
        f'<div><p style="color:#64748b;font-size:11px;text-transform:uppercase;letter-spacing:.05em;margin-bottom:6px">Overall Sentiment</p>'
        f'<span style="font-size:18px;font-weight:700;color:{sentiment_colour}">{_e(sentiment.capitalize())}</span></div>'
        f'<div><p style="color:#64748b;font-size:11px;text-transform:uppercase;letter-spacing:.05em;margin-bottom:4px">Velocity Note</p>'
        f'<p style="color:#94a3b8;font-size:12px">{_e(velocity)}</p></div>'
        '</div>'
        '<div class="grid2" style="margin-bottom:16px">'
        f'<div><p style="color:#22c55e;font-size:12px;font-weight:600;margin-bottom:6px">Top Praise</p><ul style="list-style:disc;padding-left:16px">{praise_html}</ul></div>'
        f'<div><p style="color:#ef4444;font-size:12px;font-weight:600;margin-bottom:6px">Top Complaints</p><ul style="list-style:disc;padding-left:16px">{complaints_html}</ul></div>'
        '</div>'
        + (f'<p style="color:#64748b;font-size:11px;text-transform:uppercase;letter-spacing:.05em;margin-bottom:4px">Themes</p><ul style="list-style:disc;padding-left:16px;margin-bottom:12px">{themes_html}</ul>' if themes else "")
        + (f'<p style="color:#64748b;font-size:11px;text-transform:uppercase;letter-spacing:.05em;margin-bottom:4px">Claim-Review Gaps</p>{gap_table}' if gap_table else "")
        + '</div>'
    )


def _uplift_checks_panel(checks: list[dict]) -> str:
    """Render the commercial uplift checks panel (Checks 17-19)."""
    if not checks:
        return ""
    rows = ""
    for c in checks:
        result = c.get("result", "SKIPPED")
        color = UPLIFT_RESULT_COLORS.get(result, "#6b7280")
        badge = _badge(result, color)
        detail = _e(c.get("detail", ""))
        check_name = _e(c.get("check", "").replace("_", " ").title())
        value_str = ""
        if c.get("value") is not None and c.get("threshold") is not None:
            value_str = f'<span style="color:#94a3b8;font-size:11px"> ({c["value"]} vs. threshold {c["threshold"]})</span>'
        rows += (
            f"<tr><td><strong style='color:#e2e8f0'>{check_name}</strong>{value_str}</td>"
            f"<td>{badge}</td>"
            f'<td style="color:#94a3b8;font-size:12px">{detail}</td></tr>'
        )
    return (
        '<div id="uplift" class="card">'
        '<h2>Commercial Uplift Checks</h2>'
        '<p style="color:#64748b;font-size:11px;margin-bottom:12px">Deterministic checks derived from public CRO research (Baymard, Google PageSpeed). No internal analytics required.</p>'
        '<div style="overflow-x:auto"><table><thead><tr>'
        '<th>Check</th><th>Result</th><th>Detail</th>'
        '</tr></thead>'
        f'<tbody>{rows}</tbody></table></div></div>'
    )


def generate_report(data: dict, output_path: str) -> str:
    """Generate a self-contained HTML conversion report and write to output_path."""
    product_name = data.get("product_name", "Unknown Product")
    url = data.get("url", "")
    market = data.get("market", "UK").upper()
    ts = data.get("run_timestamp", datetime.now(timezone.utc).isoformat())
    page_data = data.get("page_data", {})
    cat = data.get("catalogue_context") or {}
    compliance = data.get("compliance_result", {})
    dim_results = data.get("dimension_results", [])
    recs = data.get("routed_recommendations", [])
    consolidated_recs = _consolidate_recommendations(recs)
    commercial_recs, improvement_recs = _split_action_sections(consolidated_recs)
    visible_recs = commercial_recs + improvement_recs
    review_insights = data.get("review_insights") or {}

    critic_report = data.get("critic_report") or {}
    compliance_blocked = compliance.get("compliance_block", False)
    flags = compliance.get("flags", [])
    breach_flags = [f for f in flags if f.get("classification") in ("PROHIBITED", "POTENTIAL_BREACH", "WATCHLIST")]
    compliance_status = "BLOCKED" if compliance_blocked else ("WARNINGS" if breach_flags else "CLEAR")
    compliance_color = "#dc2626" if compliance_blocked else ("#ea580c" if breach_flags else "#16a34a")

    overall_score, verdict = _overall_score(dim_results)
    overall_color = "#16a34a" if overall_score >= 7 else "#d97706" if overall_score >= 4 else "#dc2626"

    scored_dims = sorted(
        [r for r in dim_results if r.get("confidence", 0) > 0 and r.get("score", 0) >= 0],
        key=lambda r: r.get("score", 0)
    )[:3]

    quick_wins = [r for r in visible_recs if r.get("priority") == "P1"]
    scorecard_html = "".join(_score_bar(r) for r in dim_results)
    compliance_rows = "".join(_compliance_row(f) for f in flags)
    commercial_rows = "".join(_rec_row(r) for r in commercial_recs)
    improvement_rows = "".join(_rec_row(r) for r in improvement_recs)
    filter_btns = "".join(
        f'<button class="filter-btn filter-btn-p" onclick="filterRecs(\'{p}\', this)">{p}</button>'
        for p in ["P1", "P2", "P3", "P4"]
    )
    commercial_owner_counts: dict[str, int] = {}
    for r in commercial_recs:
        source_owners = r.get("source_owners") or [DIMENSION_OWNER.get(r.get("dimension", ""), "Other")]
        o = source_owners[0] if source_owners else "Other"
        commercial_owner_counts[o] = commercial_owner_counts.get(o, 0) + 1
    improvement_owner_counts: dict[str, int] = {}
    for r in improvement_recs:
        source_owners = r.get("source_owners") or [DIMENSION_OWNER.get(r.get("dimension", ""), "Other")]
        o = source_owners[0] if source_owners else "Other"
        improvement_owner_counts[o] = improvement_owner_counts.get(o, 0) + 1
    owner_order = ["Analytics", "Brand Voice", "CRO / Product", "Tech"]
    owner_filter_btns = "".join(
        f'<button class="filter-btn filter-btn-o" onclick="filterOwner(\'{o}\', this)">{o} ({commercial_owner_counts.get(o, 0)})</button>'
        for o in owner_order if commercial_owner_counts.get(o, 0) > 0
    )
    improvement_owner_filter_btns = "".join(
        f'<button class="filter-btn filter-btn-oi" onclick="filterOwnerI(\'{o}\', this)">{o} ({improvement_owner_counts.get(o, 0)})</button>'
        for o in owner_order if improvement_owner_counts.get(o, 0) > 0
    )

    spf = cat.get("social_proof_flag")
    spf_badge = _badge(spf or "OK", FLAG_COLORS.get(spf, "#16a34a")) if spf else _badge("OK (200+ reviews)", "#16a34a")

    lowest_dims_html = "".join(
        f'<div style="display:flex;justify-content:space-between;padding:6px 0;border-bottom:1px solid #1e2a3a">'
        f'<span style="color:#94a3b8;font-size:12px">{_e(DIMENSION_NAMES.get(r["dimension"], r["dimension"]))}</span>'
        f'<span style="color:#dc2626;font-weight:700;font-size:12px">{r.get("score",0):.1f}/10</span>'
        f'</div>'
        for r in scored_dims
    )

    if compliance_blocked or breach_flags:
        compliance_panel = (
            f'<div id="compliance" class="card" style="border-left:4px solid {compliance_color}">'
            f'<h2>Compliance &mdash; {_e(compliance_status)}</h2>'
            f'<div style="display:flex;align-items:center;gap:16px;margin-bottom:16px">'
            f'<span style="font-size:20px;font-weight:700;color:{compliance_color}">{_e(compliance_status)}</span>'
            f'<span style="color:#94a3b8;font-size:13px">{len(flags)} claim(s) reviewed &nbsp;&middot;&nbsp; {len(breach_flags)} potential breach(es) flagged</span>'
            f'</div>'
            f'<div style="overflow-x:auto"><table><thead><tr><th>Claim</th><th>Classification</th><th>Note</th></tr></thead>'
            f'<tbody>{compliance_rows}</tbody></table></div></div>'
        )
    else:
        permitted_list = ", ".join(f'<em>{_e(f["claim"])}</em>' for f in flags if f.get("classification") == "PERMITTED")
        permitted_span = f'<span style="color:#475569;font-size:12px">Permitted: {permitted_list}</span>' if permitted_list else ""
        compliance_panel = (
            f'<div id="compliance" class="card"><div style="display:flex;align-items:center;justify-content:space-between">'
            f'<div style="display:flex;align-items:center;gap:12px">'
            f'<span style="font-size:18px;font-weight:700;color:#16a34a">&#10003; Compliance: CLEAR</span>'
            f'<span style="color:#475569;font-size:12px">{len(flags)} claim(s) reviewed</span>'
            f'</div>'
            f'{permitted_span}'
            f'</div></div>'
        )

    uplift_checks = data.get("uplift_checks") or []
    critic_panel_html = _critic_panel(critic_report)
    review_intelligence_html = _review_intelligence_section(review_insights)
    uplift_checks_html = _uplift_checks_panel(uplift_checks)

    cat_html = (
        f'<p class="meta">Rank <strong style="color:#f0c040;font-size:22px">#{cat.get("rank","?")}</strong> of {cat.get("total_products","?")} products</p>'
        f'<p class="meta" style="margin-top:8px">Wilson Score: <strong style="color:#e2e8f0">{cat.get("wilson_score",0):.3f}</strong> &nbsp;&middot;&nbsp; Top <strong style="color:#e2e8f0">{100-cat.get("percentile",0):.1f}%</strong></p>'
        f'<p class="meta" style="margin-top:8px">Social Proof: {spf_badge}</p>'
        f'<p style="color:#475569;font-size:11px;margin-top:8px">Wilson Score penalises small review samples &mdash; a product with 10 five-star reviews ranks lower than one with 200 four-star reviews. This reflects real buyer confidence, not raw rating.</p>'
        if cat else "<p style='color:#94a3b8;font-size:13px'>Run --catalogue to generate catalogue baseline.</p>"
    )

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PW PDP Report &mdash; {_e(product_name)}</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
html{{scroll-behavior:smooth}}
body{{background:#0a0f1e;color:#e2e8f0;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;line-height:1.6}}
.layout{{display:grid;grid-template-columns:210px minmax(0,1fr);gap:24px;max-width:1440px;margin:0 auto;padding:24px}}
.side-nav{{position:sticky;top:24px;height:calc(100vh - 48px);background:#111827;border:1px solid #1e2a3a;border-radius:8px;padding:18px;align-self:start}}
.side-nav-title{{color:#f0c040;font-size:11px;font-weight:800;text-transform:uppercase;letter-spacing:.09em;margin-bottom:12px}}
.side-nav a{{display:block;color:#94a3b8;font-size:12px;padding:7px 0;text-decoration:none;border-bottom:1px solid rgba(30,42,58,.7)}}
.side-nav a:hover{{color:#f0c040}}
.container{{max-width:1200px;margin:0 auto;padding:0;width:100%}}
.card{{background:#111827;border:1px solid #1e2a3a;border-radius:8px;padding:24px;margin-bottom:20px}}
h1{{color:#f0c040;font-size:24px;margin-bottom:6px}}
h2{{color:#f0c040;font-size:15px;margin-bottom:16px;border-bottom:1px solid #1e2a3a;padding-bottom:8px;text-transform:uppercase;letter-spacing:.05em}}
h3{{color:#e2e8f0;font-size:13px;margin-bottom:8px;font-weight:600}}
a{{color:#f0c040;text-decoration:none}}
table{{width:100%;border-collapse:collapse}}
th{{background:#0d1526;color:#64748b;font-size:11px;text-transform:uppercase;letter-spacing:.05em;padding:10px 12px;text-align:left;border-bottom:1px solid #1e2a3a}}
tr:nth-child(even){{background:#0d1526}}
.meta{{color:#94a3b8;font-size:12px;margin-bottom:3px}}
.grid2{{display:grid;grid-template-columns:1fr 1fr;gap:20px}}
.grid3{{display:grid;grid-template-columns:1fr 1fr 1fr;gap:16px}}
@media(max-width:900px){{.layout{{display:block;padding:16px}}.side-nav{{display:none}}.grid2,.grid3{{grid-template-columns:1fr}}}}
.filter-btn{{background:#1e2a3a;border:1px solid #2d3f55;color:#94a3b8;padding:5px 12px;border-radius:4px;cursor:pointer;font-size:12px;margin:0 4px 8px 0}}
.filter-btn.active{{background:#f0c040;color:#0a0f1e;border-color:#f0c040}}
.action-label{{color:#64748b;font-size:10px;text-transform:uppercase;letter-spacing:.08em;font-weight:800;margin-bottom:4px}}
.approval-box{{margin-top:14px;border:1px solid #2d3f55;border-left:3px solid #f0c040;background:#0a0f1e;border-radius:7px;padding:12px}}
.approval-box.compact{{margin-top:0;min-width:170px;padding:10px}}
.approval-title{{color:#f0c040;font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.08em;margin-bottom:8px}}
.approval-actions{{display:flex;flex-wrap:wrap;gap:8px;align-items:center}}
.approval-actions.secondary{{margin-top:10px}}
.approval-btn{{border:1px solid #2d3f55;background:#1e2a3a;color:#e2e8f0;border-radius:5px;padding:8px 12px;font-size:12px;font-weight:800;cursor:pointer;box-shadow:0 1px 0 rgba(255,255,255,.04) inset}}
.approval-box.compact .approval-btn{{padding:7px 10px;font-size:11px}}
.approval-btn:hover{{border-color:#f0c040;color:#f0c040}}
.approval-btn.approve,.approval-btn.post{{border-color:#22c55e;color:#bbf7d0;background:#0f3a20}}
.approval-btn.edit{{border-color:#f59e0b;color:#fde68a;background:#3a2608}}
.approval-btn.reject{{border-color:#ef4444;color:#fecaca;background:#3b1111}}
.approval-btn.save{{border-color:#334155;color:#cbd5e1;background:#111827}}
.approval-panel{{display:none;margin-top:10px;background:#0d1526;border:1px solid #2d3f55;border-radius:6px;padding:12px}}
.approval-panel p{{color:#cbd5e1;font-size:12px;margin-bottom:8px}}
.approval-box[data-state="approve"] .approve-panel,
.approval-box[data-state="edit"] .edit-panel,
.approval-box[data-state="reject"] .reject-panel{{display:block}}
.approval-textarea{{width:100%;min-height:62px;background:#0d1526;border:1px solid #2d3f55;border-radius:4px;color:#e2e8f0;padding:8px;font-family:inherit;font-size:12px;resize:vertical}}
.approval-note{{color:#64748b;font-size:10px;margin-top:9px}}
.approval-result{{display:none;margin-top:9px;color:#86efac;font-size:12px;font-weight:800}}
.approval-result.visible{{display:block}}
.stat-box{{background:#0d1526;border:1px solid #1e2a3a;border-radius:6px;padding:16px;text-align:center}}
.stat-num{{font-size:32px;font-weight:700;line-height:1}}
.stat-label{{color:#64748b;font-size:11px;text-transform:uppercase;letter-spacing:.05em;margin-top:4px}}
footer{{text-align:center;color:#475569;font-size:11px;padding:32px 0 16px}}
blockquote{{quotes:none;font-style:italic}}
details summary{{cursor:pointer;user-select:none}}
.more-context{{margin-top:6px}}
.more-context summary{{color:#64748b;font-size:11px;list-style:none}}
.more-context p{{margin-top:6px;color:#94a3b8;font-size:12px}}
</style>
</head>
<body>
<div class="layout">
<aside class="side-nav">
<div class="side-nav-title">Report</div>
<a href="#summary">Summary</a>
<a href="#compliance">Compliance</a>
<a href="#uplift">Uplift Checks</a>
<a href="#reviews">Review Intelligence</a>
<a href="#action-plan">Commercial Plan</a>
<a href="#improvement-plan">Improvement Backlog</a>
<a href="#scorecard">Scorecard</a>
</aside>
<div class="container">

<div id="summary" class="card">
<h1>{_e(product_name)}</h1>
<p class="meta"><a href="{_e(url)}">{_e(url)}</a> &nbsp;&middot;&nbsp; Market: {_badge(market, "#f0c040")} &nbsp;&middot;&nbsp; {_e(ts)}</p>
<p class="meta" style="margin-top:4px">
{page_data.get("word_count",0)} words &nbsp;&middot;&nbsp;
{page_data.get("image_count",0)} images &nbsp;&middot;&nbsp;
{page_data.get("review_count","&mdash;")} reviews ({page_data.get("star_rating","&mdash;")}&#9733;) &nbsp;&middot;&nbsp;
{"&#10003; Video" if page_data.get("has_video") else "&#10007; No video"} &nbsp;&middot;&nbsp;
{"&#10003; FAQ" if page_data.get("has_faq") else "&#10007; No FAQ"} &nbsp;&middot;&nbsp;
{"&#10003; Schema" if page_data.get("has_schema") else "&#10007; No schema"} &nbsp;&middot;&nbsp;
{"&#10003; Subscription" if page_data.get("subscription_available") else "&#10007; No subscription"}
</p>
</div>

<div class="card" style="border-left:4px solid {overall_color}">
<h2>Executive Summary</h2>
<div class="grid3" style="margin-bottom:20px">
<div class="stat-box">
<div class="stat-num" style="color:{overall_color}">{overall_score:.1f}<span style="font-size:16px;color:#475569">/10</span></div>
<div class="stat-label">Overall Score</div>
</div>
<div class="stat-box">
<div class="stat-num" style="color:{compliance_color}">{_e(compliance_status)}</div>
<div class="stat-label">Compliance</div>
</div>
<div class="stat-box">
<div class="stat-num" style="color:#f0c040">{len(visible_recs)}</div>
<div class="stat-label">Actions</div>
</div>
</div>
<div class="grid2">
<div>
<h3>Verdict</h3>
<p style="color:#94a3b8;font-size:13px;margin-bottom:12px">{_e(verdict)}</p>
<h3>Biggest gaps</h3>
{lowest_dims_html}
</div>
<div>
<h3>Benchmark context</h3>
<p style="color:#94a3b8;font-size:12px;margin-bottom:8px">
Average wellness PDP converts at <strong style="color:#e2e8f0">2.1%</strong>.
Top 10% DTC supplement pages: <strong style="color:#16a34a">6.8%</strong>.
The gap is explained by above-fold completeness, CTA clarity, subscription surfacing, and trust signal appropriateness.
</p>
<p style="color:#94a3b8;font-size:12px">73% of wellness purchases originate on mobile.
Social proof threshold: below 50 reviews, displaying the count reduces confidence rather than building it.</p>
<p style="color:#475569;font-size:11px;margin-top:8px">Source: Forge Digital, 1Center, Foundry CRO 2026. Scores derived from rubric criteria &mdash; expand any dimension below to see the full breakdown.</p>
</div>
</div>
</div>

{compliance_panel}

{uplift_checks_html}

{review_intelligence_html}

{critic_panel_html}

<div class="grid2">
<div id="scorecard" class="card">
<h2>Dimension Scorecard</h2>
<p style="color:#64748b;font-size:11px;margin-bottom:12px">Each criterion evaluated as MET / PARTIALLY_MET / NOT_MET with direct evidence quoted from the page. Expand any dimension to see the rubric breakdown.</p>
{scorecard_html}
</div>
<div>
<div class="card">
<h2>Catalogue Context</h2>
{cat_html}
</div>
<div class="card">
<h2>Measurement</h2>
<p style="color:#94a3b8;font-size:12px;margin-bottom:10px">Each recommendation carries a stable <code style="color:#f0c040">rec_id</code>. Test with matched-pair experiment: apply P1 recs to test group, control unchanged, minimum 2&ndash;4 weeks. Metrics: conversion rate, add-to-cart rate, AOV.</p>
<p style="color:#475569;font-size:11px"><strong>Honest note:</strong> Without GA4/Magento analytics, business outcomes are designed, not demonstrated. Before/after without a control group is not valid evidence.</p>
</div>
</div>
</div>

<div id="action-plan" class="card">
<h2>Commercial Action Plan ({len(commercial_recs)} actions)</h2>
<p style="color:#64748b;font-size:12px;margin-bottom:16px">Conversion-led queue consolidated from {len(recs)} audit findings. The backlog below keeps factual, governance, technical and nice-to-have improvements visible without crowding the main commercial plan.</p>
<div style="margin-bottom:8px">
<span style="color:#64748b;font-size:12px;margin-right:8px">Filter by priority:</span>
{filter_btns}
<button class="filter-btn filter-btn-p" onclick="clearPriorityFilter()">All</button>
</div>
<div style="margin-bottom:16px">
<span style="color:#64748b;font-size:12px;margin-right:8px">Filter by owner:</span>
{owner_filter_btns}
<button class="filter-btn filter-btn-o" onclick="clearOwnerFilter()">All owners</button>
</div>
<div style="overflow-x:auto">
<table><thead><tr>
<th>ID</th><th>Dimension</th><th>Recommendation &amp; Evidence</th><th>Commercial Rationale</th>
<th>Impact</th><th>Effort</th><th>Priority</th><th>Routing Note</th><th>Status</th><th>Approval</th>
</tr></thead>
<tbody id="commercial-tbody">{commercial_rows}</tbody>
</table>
</div>
</div>

<div id="improvement-plan" class="card">
<h2>Improvement Backlog ({len(improvement_recs)} actions)</h2>
<p style="color:#64748b;font-size:12px;margin-bottom:16px">Important fixes and useful ideas that are not the main commercial queue: factual corrections, claims governance, SEO/schema, product tiering, visual proof and lower-confidence enhancements.</p>
<div style="margin-bottom:16px">
<span style="color:#64748b;font-size:12px;margin-right:8px">Filter by owner:</span>
{improvement_owner_filter_btns}
<button class="filter-btn filter-btn-oi" onclick="clearOwnerFilterI()">All owners</button>
</div>
<div style="overflow-x:auto">
<table><thead><tr>
<th>ID</th><th>Dimension</th><th>Recommendation &amp; Evidence</th><th>Why It Matters</th>
<th>Impact</th><th>Effort</th><th>Priority</th><th>Routing Note</th><th>Status</th><th>Approval</th>
</tr></thead>
<tbody id="improvement-tbody">{improvement_rows}</tbody>
</table>
</div>
</div>

</div>
</div>
<footer>PW PDP Optimisation Agent v0.1 &nbsp;&middot;&nbsp; Evidence-based &middot; Rubric-derived &middot; Human-reviewed</footer>
<script>
let _pC = null, _oC = null, _oI = null;
function _applyC() {{
  document.querySelectorAll('#commercial-tbody .rec-row').forEach(row => {{
    row.style.display =
      (!_pC || row.dataset.priority === _pC) &&
      (!_oC || row.dataset.owner === _oC) ? '' : 'none';
  }});
}}
function _applyI() {{
  document.querySelectorAll('#improvement-tbody .rec-row').forEach(row => {{
    row.style.display = (!_oI || row.dataset.owner === _oI) ? '' : 'none';
  }});
}}
function filterRecs(priority, btn) {{
  _pC = priority;
  document.querySelectorAll('.filter-btn-p').forEach(b => b.classList.remove('active'));
  if (priority && btn) btn.classList.add('active');
  _applyC();
}}
function clearPriorityFilter() {{
  _pC = null;
  document.querySelectorAll('.filter-btn-p').forEach(b => b.classList.remove('active'));
  _applyC();
}}
function filterOwner(owner, btn) {{
  _oC = (_oC === owner) ? null : owner;
  document.querySelectorAll('.filter-btn-o').forEach(b => b.classList.remove('active'));
  if (_oC && btn) btn.classList.add('active');
  _applyC();
}}
function clearOwnerFilter() {{
  _oC = null;
  document.querySelectorAll('.filter-btn-o').forEach(b => b.classList.remove('active'));
  _applyC();
}}
function filterOwnerI(owner, btn) {{
  _oI = (_oI === owner) ? null : owner;
  document.querySelectorAll('.filter-btn-oi').forEach(b => b.classList.remove('active'));
  if (_oI && btn) btn.classList.add('active');
  _applyI();
}}
function clearOwnerFilterI() {{
  _oI = null;
  document.querySelectorAll('.filter-btn-oi').forEach(b => b.classList.remove('active'));
  _applyI();
}}
function setApprovalState(btn, state) {{
  const box = btn.closest('.approval-box');
  box.dataset.state = state;
  const result = box.querySelector('.approval-result');
  result.classList.remove('visible');
  result.textContent = '';
}}
function finishApprovalAction(btn, action) {{
  const box = btn.closest('.approval-box');
  const result = box.querySelector('.approval-result');
  const messages = {{
    post: 'Queued for posting to site. In v2 this would require final Magento/tech lead approval.',
    save: 'Saved for later. Thank you for your feedback.',
    reject: 'Reason logged. Thank you for your feedback.'
  }};
  result.textContent = messages[action] || 'Decision saved. Thank you for your feedback.';
  result.classList.add('visible');
}}
</script>
</body>
</html>"""

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(doc)
    logger.info("Report written to %s", output_path)
    return output_path
