"""Entry point for the PW PDP Optimisation Agent."""

import argparse
import sys


def main() -> None:
    """Parse CLI arguments and dispatch to the appropriate pipeline."""
    parser = argparse.ArgumentParser(description="PW PDP Optimisation Agent")
    parser.add_argument("--url", help="PDP URL to analyse")
    parser.add_argument("--market", default="uk", choices=["uk", "de", "fr", "ie", "es", "pl"])
    parser.add_argument("--compare", help="Comparator product URL (enables dimension i)")
    parser.add_argument("--catalogue", action="store_true", help="Build catalogue baseline and exit")
    parser.add_argument("--dashboard", action="store_true", help="Generate catalogue dashboard")
    parser.add_argument("--demo", action="store_true", help="Generate demo report (no API key needed)")
    parser.add_argument("--decide", nargs=3, metavar=("REC_ID", "DECISION", "TEXT"),
                        help="Log a marketer decision: accept/edit/reject. E.g. --decide e-01 accept ''")
    parser.add_argument("--feedback", action="store_true", help="Print acceptance rate report from feedback log")
    parser.add_argument("--verbose", action="store_true", help="Print assembled prompts before each API call")
    args = parser.parse_args()

    if args.catalogue:
        from src.catalogue import build_catalogue
        build_catalogue()
        sys.exit(0)

    if args.dashboard:
        import webbrowser
        from pathlib import Path
        from src.catalogue import build_catalogue
        from src.catalogue_insights import build_catalogue_insights
        from src.dashboard import generate_dashboard
        from src.server import create_server, PORT

        print("Building catalogue baseline...")
        build_catalogue()

        print("Computing catalogue insights...")
        insights = build_catalogue_insights(refresh=True)

        print("Generating dashboard...")
        Path("output").mkdir(exist_ok=True)
        generate_dashboard(insights)

        server = create_server()
        url = f"http://localhost:{PORT}/"
        print(f"Dashboard running at {url}")
        print("Paste a product URL in the browser to run analysis. Press Ctrl+C to stop.")
        webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nServer stopped.")
        sys.exit(0)

    if args.demo:
        from src.report import MOCK_DATA, generate_report
        import os
        from pathlib import Path
        Path("output").mkdir(exist_ok=True)
        out_path = os.path.join("output", "report_demo.html")
        generate_report(MOCK_DATA, out_path)
        print(f"Report saved to {out_path}")
        sys.exit(0)

    if args.decide:
        rec_id, decision, text = args.decide
        from src.tracker import log_decision
        if decision == "accept":
            log_decision(rec_id, "accept")
        elif decision == "edit":
            log_decision(rec_id, "edit", edited_version=text or None)
        elif decision == "reject":
            log_decision(rec_id, "reject", reject_reason=text or None)
        else:
            print(f"Unknown decision '{decision}'. Use: accept, edit, reject")
            sys.exit(1)
        print(f"Decision logged: {rec_id} → {decision}")
        sys.exit(0)

    if args.feedback:
        import json as _json
        from src.tracker import acceptance_rate_report
        report = acceptance_rate_report()
        print(_json.dumps(report, indent=2))
        sys.exit(0)

    if not args.url:
        parser.error("--url is required unless --catalogue, --demo, --decide, or --feedback is specified")

    _run_pipeline(args.url, args.market, args.compare, verbose=args.verbose)


def _run_pipeline(url: str, market: str, compare_url: str | None, verbose: bool = False) -> None:
    """Run the full analysis pipeline for a single PDP URL."""
    import re
    from pathlib import Path
    from src.extractor import extract
    from src.brand_context import get_brand_context
    from src.brand_voice import get_brand_voice
    from src.catalogue import get_catalogue_context
    from src.compliance_gate import run_gate
    from src.analyser import run_all_dimensions
    from src.router import route_recommendations
    from src.tracker import track
    from src.report import generate_report
    from src.deterministic_scorer import run_checks

    print(f"Analysing: {url}")
    from src.review_analyser import analyse_reviews

    print("  [1/10] Extracting page data...")
    page_data = extract(url)
    uplift_checks = run_checks(page_data)

    print("  [2/10] Analysing reviews...")
    review_insights = analyse_reviews(page_data)

    print("  [3/10] Loading brand context...")
    brand_context = get_brand_context()

    print("  [4/10] Loading brand voice...")
    brand_voice = get_brand_voice()

    print("  [5/10] Checking catalogue context...")
    catalogue_context = get_catalogue_context(url)

    print("  [6/10] Running compliance gate...")
    gate_result = run_gate(page_data, market)
    if gate_result.get("compliance_block"):
        sys.exit(1)

    print("  [7/10] Running 11-dimension analysis (parallel)...")
    comparator_data = extract(compare_url) if compare_url else None
    dimension_results, critic_report = run_all_dimensions(page_data, brand_context, brand_voice, comparator_data, verbose=verbose)

    print("  [8/10] Routing recommendations...")
    routed_recs = route_recommendations(dimension_results, critic_report)

    print("  [9/10] Tracking snapshot...")
    tracked_recs = track(url, routed_recs, page_data=page_data)

    print("  [10/10] Generating report...")
    slug = re.sub(r"[^a-z0-9]", "-", url.lower().split("//")[-1]).strip("-")
    from datetime import datetime, timezone
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    Path("output").mkdir(exist_ok=True)
    out_path = f"output/report_{slug}_{ts}.html"

    report_data = {
        "product_name": page_data.get("product_name", "Unknown Product"),
        "url": url,
        "market": market,
        "run_timestamp": ts,
        "page_data": page_data,
        "catalogue_context": catalogue_context,
        "compliance_result": gate_result,
        "dimension_results": dimension_results,
        "routed_recommendations": tracked_recs,
        "critic_report": critic_report,
        "review_insights": review_insights,
        "uplift_checks": uplift_checks,
    }
    generate_report(report_data, out_path)
    print(f"Report saved to {out_path}")


if __name__ == "__main__":
    main()
