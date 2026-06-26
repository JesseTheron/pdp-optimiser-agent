"""Extracts and classifies health claims — hard gate before analysis."""

import json
import logging
import os
import re
from pathlib import Path
from typing import Any

import anthropic
from dotenv import load_dotenv

from src._json_repair import _repair_and_parse

load_dotenv()

logger = logging.getLogger(__name__)

COMPLIANCE_RULES_PATH = Path("data/compliance_rules.json")
MODEL = "claude-sonnet-4-6"
MAX_TOKENS = 4096

COMPLIANCE_PROMPT = """You are a food and health claims compliance checker for UK and EU supplement markets.

Market: {market}

TASK  two steps:

Step 1  Identify all health and nutrition claims from the page content below.
Extract every sentence or phrase that:
- Asserts a health benefit, physiological function, or disease-risk reduction
- Implies a comparative health advantage ("better", "superior", "more effective")
- References specific biological mechanisms, nutrients, or health outcomes
Do NOT include: customer review quotes (starting with I/We/My), navigation text,
or pure ingredient weights with no outcome stated (e.g. "Spinach 200mg" alone).

Pre-extracted candidate claims are provided as starting hints - these may be incomplete.
Add any additional claims you identify from the page content.

Step 2 - For every identified claim (pre-extracted + newly found), classify it as:
  PERMITTED        - a clear equivalent exists in the rules below
  CONDITIONAL      - permitted only if stated conditions are met (quote the condition)
  WATCHLIST        - non-blocking brand, ASA/CAP, or context-sensitive regulatory review
  POTENTIAL_BREACH - no clear permitted equivalent found, or the claim is ambiguous; flag for regulatory review
  PROHIBITED       - explicitly prohibited in the rules; pipeline must halt

Key instruction: if a claim is ambiguous or you cannot find a clear permitted equivalent,
classify as POTENTIAL_BREACH, not PERMITTED. False negatives on compliance are more
costly than false positives.

compliance_block must be true ONLY if a PROHIBITED classification is present.
POTENTIAL_BREACH and WATCHLIST claims appear in flags but do NOT set compliance_block.

If a matched rule includes risk_level, owner, action, suggested_rewrite, or evidence_required,
copy those fields into the returned flag.

RULES:
{rules_json}

PRE-EXTRACTED CLAIMS (hints  may be incomplete):
{claims_json}

PAGE CONTENT (first 4000 chars):
---
{body_text_excerpt}
---

Return structured JSON only. No commentary outside the JSON:
{{
  "claims_found": ["<claim text>", ...],
  "flags": [
    {{
      "claim": "<exact claim text>",
      "classification": "PERMITTED|CONDITIONAL|WATCHLIST|POTENTIAL_BREACH|PROHIBITED",
      "rule_matched": "<the rule pattern that matched, or 'no match found'>",
      "risk_level": "low|medium|high|critical|null",
      "owner": "regulatory|brand|marketing|null",
      "action": "<rule action or null>",
      "suggested_rewrite": "<rule rewrite or null>",
      "note": "<brief explanation>"
    }}
  ],
  "compliance_block": <true ONLY if any flag is PROHIBITED, else false>
}}"""


def _load_rules() -> list[dict]:
    """Load compliance rules from JSON file."""
    try:
        with open(COMPLIANCE_RULES_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data.get("rules", [])
    except Exception as exc:
        logger.warning("Could not load compliance rules: %s", exc)
        return []


def _classify_without_api(claims: list[str], rules: list[dict]) -> dict[str, Any]:
    """Simple keyword-based classification fallback when API is unavailable."""
    flags = []
    compliance_block = False
    for claim in claims:
        claim_lower = claim.lower()
        matched_rule = None
        matched_rule_data: dict[str, Any] = {}
        classification = "POTENTIAL_BREACH"
        note = "No API available - conservative classification applied"
        for rule in rules:
            pattern = rule.get("pattern", "").lower()
            if pattern and pattern in claim_lower:
                matched_rule = rule["pattern"]
                matched_rule_data = rule
                classification = rule["type"]
                note = rule.get("note") or rule.get("condition") or ""
                break
        if not matched_rule:
            matched_rule = "no match found"
        if classification == "PROHIBITED":
            compliance_block = True
        flags.append({
            "claim": claim,
            "classification": classification,
            "rule_matched": matched_rule,
            "risk_level": matched_rule_data.get("risk_level"),
            "owner": matched_rule_data.get("owner"),
            "action": matched_rule_data.get("action"),
            "suggested_rewrite": matched_rule_data.get("suggested_rewrite"),
            "note": note,
        })
    return {
        "claims_found": claims,
        "flags": flags,
        "compliance_block": compliance_block,
    }


BODY_TEXT_EXCERPT_LEN = 4000


def run_gate(page_data: dict[str, Any], market: str = "uk") -> dict[str, Any]:
    """Classify health claims from page data. Returns compliance result dict."""
    claims = page_data.get("claims", [])
    body_text = page_data.get("body_text") or ""
    # Gate still runs if either claims or body_text is available
    if not claims and not body_text:
        return {"claims_found": [], "flags": [], "compliance_block": False}

    rules = _load_rules()
    market_upper = market.upper()
    relevant_rules = [
        r for r in rules
        if not r.get("market") or market_upper in [m.upper() for m in r.get("market", [])]
    ]

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        logger.warning("ANTHROPIC_API_KEY not set — using keyword-based compliance fallback")
        # Fallback operates on pre-extracted claims list only
        result = _classify_without_api(claims or [], relevant_rules)
    else:
        try:
            client = anthropic.Anthropic(api_key=api_key)
            prompt = COMPLIANCE_PROMPT.format(
                market=market.upper(),
                rules_json=json.dumps(relevant_rules, indent=2),
                claims_json=json.dumps(claims, indent=2),
                body_text_excerpt=body_text[:BODY_TEXT_EXCERPT_LEN],
            )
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
                result = json.loads(raw)
            except json.JSONDecodeError:
                try:
                    result = _repair_and_parse(raw)
                except json.JSONDecodeError as parse_exc:
                    logger.warning(
                        "Compliance gate JSON parse failed after repair (%s) — using fallback",
                        parse_exc,
                    )
                    result = _classify_without_api(claims or [], relevant_rules)
        except Exception as exc:
            logger.warning("Compliance gate API call failed: %s — using fallback", exc)
            result = _classify_without_api(claims or [], relevant_rules)

    # Print alert if compliance block triggered
    if result.get("compliance_block"):
        blocked_claims = [
            f["claim"] for f in result.get("flags", [])
            if f.get("classification") == "PROHIBITED"
        ]
        print("\n*** COMPLIANCE BLOCK -- Pipeline halted. ***")
        for claim in blocked_claims[:3]:
            print(f'   Flagged claim: "{claim[:120]}"')
        print("   Action required: Do not publish. Escalate to regulatory team immediately.\n")

    return result
