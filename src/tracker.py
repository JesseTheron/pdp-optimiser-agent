"""Saves baseline snapshots, diffs recommendations, and tracks marketer feedback for few-shot injection."""

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

FEEDBACK_LOG_PATH = Path("output/feedback_log.json")

_CATEGORY_KEYWORDS: dict[str, str] = {
    "greens": "greens", "superfood": "greens",
    "whey": "protein", "protein": "protein", "casein": "protein",
    "creatine": "creatine",
    "vitamin": "vitamins", "mineral": "vitamins", "omega": "omega",
    "weight": "weight-management", "fat": "weight-management",
    "amino": "amino-acids", "bcaa": "amino-acids", "eaa": "amino-acids",
    "pre-workout": "pre-workout", "preworkout": "pre-workout",
    "collagen": "collagen",
    "sleep": "sleep", "recovery": "recovery",
}

STALE_DAYS: dict[str, int] = {
    "P1": 7,    # should auto-implement within a week
    "P2": 5,    # 48h SLA — flag at 5 days as overdue
    "P3": 2,    # 4h SLA — flag at 2 days as critically overdue
    "P4": 60,   # long-term backlog — promote high-impact items after 60 days
}

logger = logging.getLogger(__name__)

SNAPSHOTS_DIR = Path("output/snapshots")
LOG_PATH = Path("output/recommendations_log.json")


def _url_to_slug(url: str) -> str:
    """Convert a URL to a filesystem-safe slug."""
    path = re.sub(r"^https?://[^/]+", "", url).strip("/")
    slug = re.sub(r"[^a-z0-9]", "-", path.lower()).strip("-")
    return slug or "root"


def _extract_category(url: str) -> str:
    """Extract product category from URL slug using keyword mapping."""
    slug = _url_to_slug(url).lower()
    for keyword, category in _CATEGORY_KEYWORDS.items():
        if keyword in slug:
            return category
    return "general"


def _load_latest_snapshot(slug: str) -> Optional[dict]:
    """Load the most recent snapshot for a URL slug, or None if first run."""
    SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    pattern = f"{slug}_*.json"
    files = sorted(SNAPSHOTS_DIR.glob(pattern))
    if not files:
        return None
    try:
        with open(files[-1], encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        logger.warning("Could not read snapshot %s: %s", files[-1], exc)
        return None


def _save_snapshot(slug: str, timestamp: str, recommendations: list[dict], url: str = "", context: Optional[dict] = None) -> None:
    """Save a timestamped snapshot of the current recommendation set."""
    SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    path = SNAPSHOTS_DIR / f"{slug}_{timestamp}.json"
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({
                "url": url,
                "timestamp": timestamp,
                "context": context or {},
                "recommendations": recommendations,
            }, f, indent=2)
    except Exception as exc:
        logger.warning("Could not save snapshot: %s", exc)


def _append_to_log(url: str, timestamp: str, recommendations: list[dict]) -> None:
    """Append this run's recommendations to the append-only log file."""
    entry = {
        "url": url,
        "timestamp": timestamp,
        "recommendation_count": len(recommendations),
        "recommendations": recommendations,
    }
    existing = []
    if LOG_PATH.exists():
        try:
            with open(LOG_PATH, encoding="utf-8") as f:
                existing = json.load(f)
        except Exception:
            existing = []
    existing.append(entry)
    try:
        with open(LOG_PATH, "w", encoding="utf-8") as f:
            json.dump(existing, f, indent=2)
    except Exception as exc:
        logger.warning("Could not write recommendations log: %s", exc)


def _parse_ts(ts_str: str) -> Optional[datetime]:
    """Parse a timestamp string to a UTC-aware datetime."""
    try:
        clean = ts_str.rstrip("Z").replace("T", "T")
        return datetime.fromisoformat(clean).replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _add_age_flags(recommendations: list[dict[str, Any]], now_ts: str) -> list[dict[str, Any]]:
    """Annotate each recommendation with days_open and stale_flag."""
    now = _parse_ts(now_ts) or datetime.now(timezone.utc)
    updated = []
    for rec in recommendations:
        rec = dict(rec)
        status = rec.get("status", "new")
        first_seen = rec.get("first_seen", now_ts)
        if status == "existing":
            parsed = _parse_ts(first_seen)
            days_open = (now - parsed).days if parsed else 0
        else:
            days_open = 0
        rec["days_open"] = days_open
        priority = rec.get("priority", "P4")
        stale_flag = None
        if days_open > 0:
            threshold = STALE_DAYS.get(priority)
            if threshold and days_open > threshold:
                if priority == "P3":
                    stale_flag = "CRITICAL_OVERDUE"
                elif priority in ("P2", "P1"):
                    stale_flag = "OVERDUE"
                elif priority == "P4" and rec.get("impact", "low") == "high":
                    rec["priority"] = "P2"
                    rec["routing_note"] = (
                        f"Promoted from P4 backlog: high-impact recommendation open {days_open} days "
                        f"(threshold: {threshold}d)"
                    )
                    stale_flag = "PROMOTED_FROM_BACKLOG"
        rec["stale_flag"] = stale_flag
        updated.append(rec)
    return updated


def _diff_recommendations(
    previous: list[dict], current: list[dict]
) -> dict[str, list[str]]:
    """Return sets of new, resolved, and unchanged rec_ids."""
    prev_ids = {r["rec_id"] for r in previous}
    curr_ids = {r["rec_id"] for r in current}
    return {
        "new": sorted(curr_ids - prev_ids),
        "resolved": sorted(prev_ids - curr_ids),
        "unchanged": sorted(prev_ids & curr_ids),
    }


def track(url: str, routed_recommendations: list[dict[str, Any]], page_data: Optional[dict] = None) -> list[dict[str, Any]]:
    """Annotate recommendations with tracking status and save snapshot + log entry."""
    slug = _url_to_slug(url)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    previous_snapshot = _load_latest_snapshot(slug)

    if previous_snapshot:
        prev_recs = previous_snapshot.get("recommendations", [])
        diff = _diff_recommendations(prev_recs, routed_recommendations)
        prev_first_seen = {r["rec_id"]: r.get("first_seen", timestamp) for r in prev_recs}
    else:
        diff = {"new": [r["rec_id"] for r in routed_recommendations], "resolved": [], "unchanged": []}
        prev_first_seen = {}

    tracked = []
    for rec in routed_recommendations:
        rec_id = rec["rec_id"]
        if rec_id in diff["new"]:
            status = "new"
            first_seen = timestamp
        elif rec_id in diff["unchanged"]:
            status = "existing"
            first_seen = prev_first_seen.get(rec_id, timestamp)
        else:
            status = "new"
            first_seen = timestamp
        tracked.append({**rec, "status": status, "first_seen": first_seen})

    tracked = _add_age_flags(tracked, timestamp)

    pd = page_data or {}
    context = {
        "tier": pd.get("tier"),
        "review_count": pd.get("review_count"),
        "product_category": _extract_category(url),
    }
    _save_snapshot(slug, timestamp, tracked, url=url, context=context)
    _append_to_log(url, timestamp, tracked)
    return tracked


def _find_latest_snapshot_for_rec(rec_id: str) -> Optional[tuple[dict, dict]]:
    """Scan all snapshots newest-first; return (snapshot_root, rec_dict) for first match."""
    SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(SNAPSHOTS_DIR.glob("*.json"), reverse=True)
    for fpath in files:
        try:
            with open(fpath, encoding="utf-8") as f:
                snap = json.load(f)
            for rec in snap.get("recommendations", []):
                if rec.get("rec_id") == rec_id:
                    return snap, rec
        except Exception:
            continue
    return None


def log_decision(
    rec_id: str,
    decision: str,
    edited_version: Optional[str] = None,
    reject_reason: Optional[str] = None,
    page_data: Optional[dict] = None,
) -> None:
    """Append a marketer accept/edit/reject decision to the feedback log."""
    found = _find_latest_snapshot_for_rec(rec_id)
    snap_root, rec = (found if found else ({}, {}))

    ctx = snap_root.get("context", {})
    product_url = snap_root.get("url", "")
    pd = page_data or {}
    tier = pd.get("tier") or ctx.get("tier")
    review_count = pd.get("review_count") or ctx.get("review_count")
    product_category = (
        _extract_category(pd.get("url", "") or product_url)
        or ctx.get("product_category", "general")
    )

    entry: dict[str, Any] = {
        "rec_id": rec_id,
        "dimension": rec.get("dimension", rec_id.split("-")[0] if "-" in rec_id else ""),
        "product_url": product_url,
        "product_category": product_category,
        "tier": tier,
        "review_count": review_count,
        "original_recommendation": rec.get("detail", rec.get("title", "")),
        "evidence": rec.get("evidence", ""),
        "decision": decision,
        "edited_version": edited_version,
        "reject_reason": reject_reason,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    existing: list[dict] = []
    if FEEDBACK_LOG_PATH.exists():
        try:
            with open(FEEDBACK_LOG_PATH, encoding="utf-8") as f:
                existing = json.load(f)
        except Exception:
            existing = []
    existing.append(entry)
    try:
        with open(FEEDBACK_LOG_PATH, "w", encoding="utf-8") as f:
            json.dump(existing, f, indent=2)
    except Exception as exc:
        logger.warning("Could not write feedback log: %s", exc)


def get_few_shot_examples(dimension: str, product_category: str, n: int = 3) -> dict[str, list]:
    """Return n most-recent accepted and rejected examples for a dimension + category pair."""
    if not FEEDBACK_LOG_PATH.exists():
        return {"accepted": [], "rejected": []}
    try:
        with open(FEEDBACK_LOG_PATH, encoding="utf-8") as f:
            log: list[dict] = json.load(f)
    except Exception:
        return {"accepted": [], "rejected": []}

    relevant = [
        e for e in log
        if e.get("dimension") == dimension and e.get("product_category") == product_category
    ]
    relevant_sorted = sorted(relevant, key=lambda e: e.get("timestamp", ""), reverse=True)
    accepted = [e for e in relevant_sorted if e.get("decision") in ("accept", "edit")][:n]
    rejected = [e for e in relevant_sorted if e.get("decision") == "reject"][:n]
    return {"accepted": accepted, "rejected": rejected}


def acceptance_rate_report() -> dict[str, Any]:
    """Read full feedback log and return acceptance rate stats per dimension and overall."""
    if not FEEDBACK_LOG_PATH.exists():
        return {"overall": {"accepted": 0, "edited": 0, "rejected": 0, "total": 0}, "by_dimension": {}}
    try:
        with open(FEEDBACK_LOG_PATH, encoding="utf-8") as f:
            log: list[dict] = json.load(f)
    except Exception:
        return {"overall": {"accepted": 0, "edited": 0, "rejected": 0, "total": 0}, "by_dimension": {}}

    overall: dict[str, int] = {"accepted": 0, "edited": 0, "rejected": 0, "total": 0}
    by_dim: dict[str, dict[str, Any]] = {}

    for entry in log:
        decision = entry.get("decision", "")
        dim = entry.get("dimension", "?")
        overall["total"] += 1
        if decision in ("accept", "edit"):
            overall["accepted" if decision == "accept" else "edited"] += 1
        elif decision == "reject":
            overall["rejected"] += 1

        if dim not in by_dim:
            by_dim[dim] = {"accepted": 0, "edited": 0, "rejected": 0, "total": 0}
        by_dim[dim]["total"] += 1
        if decision in ("accept", "edit"):
            by_dim[dim]["accepted" if decision == "accept" else "edited"] += 1
        elif decision == "reject":
            by_dim[dim]["rejected"] += 1

    total = overall["total"] or 1
    overall_rate = (overall["accepted"] + overall["edited"]) / total

    by_dim_out: dict[str, Any] = {}
    for dim, counts in by_dim.items():
        dim_total = counts["total"] or 1
        accept_rate = (counts["accepted"] + counts["edited"]) / dim_total
        flag = None
        if accept_rate > 0.80:
            flag = "consider P1 elevation"
        elif accept_rate < 0.35:
            flag = "investigate — low acceptance"
        by_dim_out[dim] = {
            "accepted": round(accept_rate, 2),
            "total": counts["total"],
            "flag": flag,
        }

    return {
        "overall": {
            "accepted": round(overall_rate, 2),
            "edited": round(overall["edited"] / total, 2),
            "rejected": round(overall["rejected"] / total, 2),
            "total": overall["total"],
        },
        "by_dimension": by_dim_out,
    }
