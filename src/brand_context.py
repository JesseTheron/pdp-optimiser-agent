"""Returns static PW brand facts injected into every system prompt."""

from typing import Any


def get_brand_context() -> dict[str, Any]:
    """Return a dict of static Protein Works brand facts for prompt injection."""
    return {
        "company": "The Protein Works (PW)",
        "founded": 2012,
        "hq": "Liverpool, UK (PW Campus — £10m custom-built, vertically integrated facility)",
        "model": "D2C-first, own-brand only, no third-party products",
        "manufacturing": (
            "Fully in-house at the PW Campus, Liverpool. "
            "PW designs, manufactures, brands, retails, and fulfils all products under one roof. "
            "No contract manufacturing. No white-label. Full supply chain traceability. "
            "Raw ingredients are tested before production. Quality monitored throughout manufacturing. "
            "A manufacturing facility walkthrough video exists on /about-us — it is compelling, "
            "authentic, and unused on any product page."
        ),
        "markets": ["UK", "DE", "FR", "IE"],
        "regulatory": (
            "UK (post-Brexit FSA register) + EU (EFSA) dual compliance required. "
            "Market parameter must be applied per run — UK and EU rules have diverged post-Brexit. "
            "German-market pages must use EFSA Article 13 authorised claim list. "
            "UK pages use UK FSA register. The same copy running across both markets is a compliance risk."
        ),
        "scale_signals": {
            "shakes_sold": "500 million shakes sold worldwide (confirmed on About page, Awards page, Testimonials banner)",
            "shakes_sold_note": (
                "The AI Greens PDP banner says '450 million shakes sold' — this is stale and inconsistent "
                "with the 500m figure used everywhere else on the site. Flag this inconsistency on any page "
                "showing the lower figure."
            ),
            "customers": "2.5 million customers globally",
            "trustpilot": "50,000+ Trustpilot reviews, rated Excellent",
            "awards": "50+ industry awards since 2014 (selected highlights below)",
            "revenue": "Revenues past £50m, 5 consecutive years of double-digit growth (CEO Laura Keir)",
        },
        "awards_selected": [
            "2014: National Business Awards — Business of the Year (winner)",
            "2023: Growing Business Awards — Santander Growing Business of the Year (gold)",
            "2023: UK Ecommerce Awards — UK Ecommerce Website of the Year (silver)",
            "2024: Business Elite Awards — Best Functional Foods Brand (winner)",
            "2024: Men's Health — Best Added Benefits Whey Protein Powder (winner)",
            "2024: Health & Wellbeing Awards — Multi-vitamins category — Super Greens GOLD (winner)",
            "2024: Health & Wellbeing Awards — Sleep Deep, Endless Nootropic (winners)",
        ],
        "tier_system": {
            "description": (
                "PW uses a three-tier product quality framework. Tier designation is a conversion signal "
                "— it tells the buyer where this product sits in PW's quality hierarchy. "
                "Products without a tier assignment are missing this positioning lever."
            ),
            "BLACK": "BLACK Innovation — Classic formulas, proven ingredients, affordable, core flavour range",
            "GOLD": "GOLD Innovation — Advanced formulation, higher nutritional content, elevated health benefits, wider flavours",
            "PLATINUM": "PLATINUM Innovation — Signature formulations, cutting-edge nutritionals, highest health benefits, full flavour range",
            "tier_check_instruction": (
                "Always check whether the product under review has a tier designation. "
                "AI Greens has NO tier — it sits outside the framework entirely. "
                "Flag tier absence as a positioning gap."
            ),
        },
        "team": {
            "kyle_crowley": {
                "title": "Chief Product Officer (CPO)",
                "correct_title_note": (
                    "The AI Greens PDP calls Kyle Crowley 'lead nutritionist' — this is factually wrong "
                    "and an undersell. His actual title is CPO. He spearheaded the £2m investment in "
                    "powder blending technology and research labs at PW Campus, and created the "
                    "'360 Innovation framework' (ingredient quality, bioavailability, taste, and real-life use). "
                    "His quote 'Nothing is added into our products unless the data is there to support it' "
                    "is a strong credibility signal. Flag any PDP that refers to him inaccurately."
                ),
            },
            "amber_woodhouse": {
                "title": "Registered Dietitian (RD)",
                "note": (
                    "'Registered Dietitian' is a regulated UK title — cannot be used without qualification. "
                    "This is a meaningful, verifiable credential. It appears on Locker Room content. "
                    "It appears on zero PDPs. Health and wellness PDPs should reference the RD or RN "
                    "who reviewed the product."
                ),
            },
            "rob_hobson": {
                "title": "Registered Nutritionist (RN)",
                "note": "'Registered Nutritionist' is also a regulated UK title. Same gap as Amber Woodhouse.",
            },
            "anna_sward": {
                "title": "Brand Director",
                "note": (
                    "Founder of Protein Pow — one of the most influential healthy recipe platforms globally. "
                    "Author of multiple internationally published protein cookbooks. Millions of followers. "
                    "A genuine authority figure in functional nutrition who is completely absent from any PDP."
                ),
            },
            "laura_keir": {
                "title": "CEO",
                "note": "5 consecutive years of double-digit growth, revenues past £50m. BBC Radio appearances. Named one of best places to work by The Times, 2025.",
            },
            "mark_coxhead": {
                "title": "Founder",
                "note": (
                    "Founder's stated differentiator: 'Building a vertically integrated business that did "
                    "everything in-house, rather than taking the easier route of outsourcing manufacturing.' "
                    "This is the single most important positioning statement PW has. It appears on the team page. "
                    "It appears on zero PDPs."
                ),
            },
        },
        "channels": {
            "primary": "theproteinworks.com (Magento, server-rendered)",
            "secondary": [
                "Amazon UK (official brand store: amazon.co.uk/stores/ProteinWorks)",
                "Holland & Barrett (select products — e.g. Protein Granola Super Berry confirmed)",
                "eBay UK",
            ],
            "review_lag_note": (
                "PW publishes reviews on a rolling basis with a manual moderation process. "
                "Stated SLA: up to 3 months from receipt to publication. "
                "This directly explains why newer products show very low on-page review counts "
                "despite active sales. Amazon review counts frequently exceed PW site counts "
                "partly because of this lag. Account for this when assessing trust signal gaps."
            ),
        },
        "key_differentiator": (
            "PW is simultaneously brand, manufacturer, retailer, and fulfilment provider — all in-house, "
            "all under one roof at the PW Campus in Liverpool. "
            "No competitor in this category can say this: AG1 outsources manufacturing, "
            "Ritual outsources manufacturing, every Holland & Barrett own-label product outsources manufacturing. "
            "From the founder: 'Building a vertically integrated business that did everything in-house, "
            "rather than taking the easier route of outsourcing manufacturing.' "
            "This differentiator should be visible on every PDP. It is currently absent from most of them."
        ),
        "hidden_assets": {
            "manufacturing_video": (
                "A full facility walkthrough video exists on /welcome-to-tpw showing the PW Campus floor — "
                "staff in lab coats, blending equipment, the actual production environment. "
                "It is compelling, authentic, and un-copyable by any white-label competitor. "
                "It appears on zero PDPs. A clip or still from this video on any product page would do "
                "more for trust than copy rewriting alone."
            ),
            "why_protein_works_page": (
                "The /why-protein-works page contains PW's clearest differentiator copy: "
                "'Unlike so many brands these days, we love keeping things close and doing everything in-house. "
                "No third-party this or faceless that.' This is excellent, specific, conversion-relevant copy "
                "that lives on a page most visitors never reach."
            ),
            "product_quiz": (
                "A product recommendation quiz exists (Typeform: 'Find Your Perfect Protein Works Shake') "
                "but is off-site (noindex/nofollow), not on any PDP, and framed only around shakes. "
                "Bringing this on-page is a Phase 2 opportunity."
            ),
        },
        "known_page_errors": {
            "ai_greens_shake_count": (
                "AI Greens PDP banner says '450 million shakes sold'. "
                "Correct figure is 500 million. Flag this on any run against this product."
            ),
            "ai_greens_kyle_title": (
                "AI Greens PDP calls Kyle Crowley 'lead nutritionist'. "
                "His actual title is Chief Product Officer (CPO). Flag as factual error."
            ),
            "ai_greens_no_tier": (
                "AI Greens has no BLACK/GOLD/PLATINUM tier designation. "
                "This is a positioning gap — the tier system is one of PW's strongest product "
                "differentiation tools and AI Greens doesn't use it."
            ),
        },
        "social_proof_strategy": {
            "threshold_logic": (
                "Amazon-style social proof mechanics only work at Amazon-scale review volumes. "
                "Applied at low volume, they actively erode confidence. "
                "When on-page review count is below 50, the correct move is NOT to show the count — "
                "it is to substitute site-wide proof: 500m shakes sold, 50k Trustpilot reviews, "
                "2.5m customers. AG1 shows no user ratings on certain pages by deliberate design."
            ),
            "review_count_risk_thresholds": {
                "0": "Flag missing reviews; recommend urgent review collection",
                "1-15": "Flag as likely negative signal; recommend hiding count, use site-wide metrics instead",
                "16-49": "Marginal; flag recency and quality, recommend collection push",
                "50+": "Social proof working; assess quality, recency, outcome-specificity",
            },
        },
        "competitor_context": {
            "ag1": (
                "AG1 (formerly Athletic Greens): the premium greens benchmark. "
                "Outsources manufacturing. No user ratings on product page — uses institutional credibility instead "
                "(clinical advisory board, NSF certification, media coverage). "
                "Content hierarchy: product → value for user → how to use → recommendations → "
                "formulation story → proof → FAQs → benefits."
            ),
            "ritual": (
                "Ritual: radical ingredient transparency — every ingredient sourced, every supplier named, "
                "every dosage explained with a 'why this amount' rationale. "
                "Leans into 'what you won't find in here' clean-label messaging."
            ),
            "myprotein_bulk": "Primary UK price competitors. Compare pricing when available.",
        },
    }
