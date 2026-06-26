"""Routes recommendations to P0-P4 priority queues."""

import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

NOT_FOUND_SENTINEL = "[not found on page]"


def _route_single(rec: dict[str, Any], dimension_confidence: float) -> tuple[str, str]:
    """Return (priority, routing_note) for one recommendation.

    Routing logic:
      P3 ESCALATE  - confidence < 0.6 AND impact = high
      P2 REVIEW    - confidence < 0.85 OR impact = high
      P1 AUTO      - confidence >= 0.85 AND impact in [low, medium] AND effort = low
      P4 BACKLOG   - otherwise

    Override: evidence == NOT_FOUND_SENTINEL -> force P2 regardless of confidence.
    """
    confidence = rec.get("confidence", dimension_confidence)
    impact = rec.get("impact", "medium").lower()
    effort = rec.get("effort", "medium").lower()
    evidence = rec.get("evidence", "")

    # Evidence override - unverifiable evidence always needs human check
    if NOT_FOUND_SENTINEL in evidence:
        return "P2", "Evidence not found on page - human verification required before action"

    # P3 ESCALATE
    if confidence < 0.6 and impact == "high":
        return "P3", f"Low confidence ({confidence:.2f}) + high impact - senior review, 4h SLA"

    # P2 REVIEW
    if confidence < 0.85 or impact == "high":
        reasons = []
        if confidence < 0.85:
            reasons.append(f"confidence {confidence:.2f} < 0.85")
        if impact == "high":
            reasons.append("high impact requires human approval")
        return "P2", f"Human review, 48h SLA - {'; '.join(reasons)}"

    # P1 AUTO
    if confidence >= 0.85 and impact in ("low", "medium") and effort == "low":
        return "P1", "High confidence, low/medium impact, low effort - queued for auto-implementation"

    # P4 BACKLOG
    return "P4", "Low gap or low confidence+impact combination - logged, not immediately actioned"


def route_recommendations(
    dimension_results: list[dict[str, Any]],
    critic_report: Optional[dict[str, Any]] = None,
) -> list[dict[str, Any]]:
    """Flatten dimension results into a prioritised recommendation list.

    critic_report is optional; if provided, fuzzy-flagged recs are forced to P2.
    """
    fuzzy_flagged_ids: set[str] = set()
    critic_review_ids: set[str] = set()
    if critic_report:
        fuzzy_flagged_ids = {f["rec_id"] for f in critic_report.get("fuzzy_flags", [])}
        flags = critic_report.get("critic_flags", {}) or {}
        for item in flags.get("contradictions", []) + flags.get("suspicious_evidence", []):
            ids = item.get("rec_ids") or [item.get("rec_id")]
            critic_review_ids.update(i for i in ids if i)

    routed: list[dict[str, Any]] = []

    for dim_result in dimension_results:
        dim_id = dim_result.get("dimension", "?")
        dim_confidence = dim_result.get("confidence", 0.5)
        dim_name = dim_result.get("dimension", dim_id)

        for rec in dim_result.get("recommendations", []):
            rec_confidence = rec.get("confidence", dim_confidence)
            priority, routing_note = _route_single(
                {**rec, "confidence": rec_confidence},
                dim_confidence,
            )
            rec_id = rec.get("rec_id", f"{dim_id}-??")
            # Fuzzy evidence match failure forces P2 (same treatment as [not found on page])
            if rec_id in fuzzy_flagged_ids and priority not in ("P0", "P2", "P3"):
                priority = "P2"
                routing_note = "Evidence quote failed fuzzy match against page source - human verification required"
            if rec_id in critic_review_ids and priority not in ("P0", "P2", "P3"):
                priority = "P2"
                routing_note = "Critic flagged contradiction or suspicious evidence - human verification required"
            routed.append({
                "rec_id": rec_id,
                "dimension": dim_name,
                "title": rec.get("title", ""),
                "detail": rec.get("detail", ""),
                "evidence": rec.get("evidence", ""),
                "impact": rec.get("impact", "medium"),
                "effort": rec.get("effort", "medium"),
                "confidence": rec_confidence,
                "priority": priority,
                "routing_note": routing_note,
            })

    # Sort: P0 -> P4, then by impact (high first)
    impact_order = {"high": 0, "medium": 1, "low": 2}
    priority_order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3, "P4": 4}
    routed.sort(key=lambda r: (
        priority_order.get(r["priority"], 9),
        impact_order.get(r["impact"], 9),
    ))
    return routed
