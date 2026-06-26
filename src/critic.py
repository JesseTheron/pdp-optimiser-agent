"""Post-analysis quality check: fuzzy evidence verification + Claude contradiction scan."""

import difflib
import json
import logging
import os
import re
from typing import Any

import anthropic
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

MODEL = "claude-sonnet-4-6"
MAX_TOKENS = 2048
NOT_FOUND_SENTINEL = "[not found on page]"
FUZZY_THRESHOLD = 0.75
BODY_TEXT_EXCERPT_LEN = 2000

CRITIC_PROMPT = """You are reviewing multi-dimension product page analysis output for quality.

PAGE CONTENT EXCERPT (first {excerpt_len} chars):
---
{body_text_excerpt}
---

RECOMMENDATIONS TO REVIEW:
{recs_summary_json}

Flag only genuine issues — do not invent problems that aren't clearly present:
1. Contradictions: recommendations from different dimensions that directly conflict with each other
   (e.g. dimension a claims "benefit is stated in headline" but dimension b claims "no benefit above fold")
2. Suspicious evidence: evidence quotes that appear paraphrased or invented rather than verbatim
   from the page excerpt above
3. Duplicate recommendations: different rec_ids proposing the same change in different words

Return JSON only. No commentary outside the JSON.
{{
  "contradictions": [{{"rec_ids": ["a-01", "b-02"], "note": "..."}}],
  "suspicious_evidence": [{{"rec_id": "...", "note": "..."}}],
  "duplicates": [{{"rec_ids": ["...", "..."], "note": "..."}}],
  "overall_quality": "high|medium|low"
}}

If no issues found: return empty lists and overall_quality "high"."""


def _fuzzy_check(evidence: str, body_text: str) -> float:
    """Return best SequenceMatcher ratio for evidence string against body_text windows."""
    if not evidence or evidence.strip() == NOT_FOUND_SENTINEL:
        return 1.0  # sentinel is not a hallucination — skip check
    evidence_clean = evidence.strip().strip('"').strip("'")
    if len(evidence_clean) < 10:
        return 1.0  # too short to meaningfully match
    # Slide a window over body_text to find the best local match
    window = len(evidence_clean) + 40
    best_ratio = 0.0
    for start in range(0, max(1, len(body_text) - window + 1), max(1, window // 2)):
        chunk = body_text[start : start + window]
        ratio = difflib.SequenceMatcher(None, evidence_clean.lower(), chunk.lower()).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
        if best_ratio >= FUZZY_THRESHOLD:
            break
    return best_ratio


def _collect_recs(dimension_results: list[dict]) -> list[dict]:
    """Flatten all recommendations from all dimension results."""
    recs = []
    for dim in dimension_results:
        for rec in dim.get("recommendations", []):
            recs.append({
                "rec_id": rec.get("rec_id", "?"),
                "dimension": dim.get("dimension", "?"),
                "title": rec.get("title", ""),
                "evidence": rec.get("evidence", ""),
            })
    return recs


def run_critic(page_data: dict[str, Any], dimension_results: list[dict[str, Any]]) -> dict[str, Any]:
    """Two-layer quality check: fuzzy evidence match + Claude contradiction scan."""
    body_text = page_data.get("body_text") or ""
    all_recs = _collect_recs(dimension_results)

    # Layer 1 — code-based fuzzy match (no API call)
    fuzzy_flags: list[dict] = []
    for rec in all_recs:
        evidence = rec.get("evidence", "")
        if evidence and evidence != NOT_FOUND_SENTINEL:
            ratio = _fuzzy_check(evidence, body_text)
            if ratio < FUZZY_THRESHOLD:
                fuzzy_flags.append({
                    "rec_id": rec["rec_id"],
                    "ratio": round(ratio, 3),
                    "evidence_snippet": evidence[:100],
                })

    # Layer 2 — Claude critic call
    critic_flags: dict[str, Any] = {
        "contradictions": [],
        "suspicious_evidence": [],
        "duplicates": [],
        "overall_quality": "high",
    }
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if api_key and all_recs:
        try:
            recs_summary = json.dumps(all_recs, indent=2)
            body_excerpt = body_text[:BODY_TEXT_EXCERPT_LEN]
            prompt = CRITIC_PROMPT.format(
                excerpt_len=BODY_TEXT_EXCERPT_LEN,
                body_text_excerpt=body_excerpt,
                recs_summary_json=recs_summary,
            )
            client = anthropic.Anthropic(api_key=api_key)
            message = client.messages.create(
                model=MODEL,
                max_tokens=MAX_TOKENS,
                messages=[{"role": "user", "content": prompt}],
            )
            raw = message.content[0].text.strip()
            json_match = re.search(r"\{[\s\S]*\}", raw)
            if json_match:
                critic_flags = json.loads(json_match.group(0))
        except Exception as exc:
            logger.warning("Critic API call failed: %s — skipping layer 2", exc)

    return {
        "fuzzy_flags": fuzzy_flags,
        "critic_flags": critic_flags,
    }
