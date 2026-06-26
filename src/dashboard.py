"""Generates output/dashboard.html - catalogue-level PDP performance dashboard."""

import json
import logging
from html import escape
from math import sqrt
from pathlib import Path

from src.dashboard_styles import _css, _js

logger = logging.getLogger(__name__)

QUADRANT_COLOURS = {
    "BRAND_HERO": "#22c55e",
    "HIDDEN_GEM": "#3b82f6",
    "TRAFFIC_WASTER": "#f59e0b",
    "DEAD_ZONE": "#ef4444",
    "NEW_LAUNCH": "#6b7280",
}
SOCIAL_PROOF_COLOURS = {
    "CRITICAL": "#ef4444",
    "LOW": "#f59e0b",
    "ADEQUATE": "#60a5fa",
    None: "#22c55e",
}

# Minimal stroke-based SVG icons for key gap indicators - 16x16 viewBox, no fill
_GAP_ICONS: dict[str, tuple[str, str]] = {
    "no_video": (
        '<svg class="gap-icon" viewBox="0 0 16 16">'
        '<rect x="1.5" y="4" width="9" height="8" rx="1.5"/>'
        '<path d="M10.5 6l4-2v8l-4-2V6z"/>'
        '</svg>',
        "No video",
    ),
    "no_faq": (
        '<svg class="gap-icon" viewBox="0 0 16 16">'
        '<circle cx="8" cy="8" r="6"/>'
        '<path d="M6 6.5a2 2 0 0 1 4 0c0 1.5-2 2-2 3" stroke-linecap="round"/>'
        '<circle cx="8" cy="12.5" r=".7" fill="currentColor" stroke="none"/>'
        '</svg>',
        "No FAQ",
    ),
    "no_schema": (
        '<svg class="gap-icon" viewBox="0 0 16 16">'
        '<path d="M5.5 3L1 8l4.5 5" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M10.5 3L15 8l-4.5 5" stroke-linecap="round" stroke-linejoin="round"/>'
        '</svg>',
        "No structured data",
    ),
    "no_subscription": (
        '<svg class="gap-icon" viewBox="0 0 16 16">'
        '<path d="M2 8a6 6 0 0 1 10.6-3.8" stroke-linecap="round"/>'
        '<path d="M14 8a6 6 0 0 1-10.6 3.8" stroke-linecap="round"/>'
        '<polyline points="13,2 14,5 11,5" stroke-linejoin="round"/>'
        '<polyline points="3,14 2,11 5,11" stroke-linejoin="round"/>'
        '</svg>',
        "No subscription",
    ),
    "no_dietary_badges": (
        '<svg class="gap-icon" viewBox="0 0 16 16">'
        '<path d="M8 14C4 11 1.5 8.5 1.5 5.5 1.5 3 4 1.5 8 1.5S14.5 3 14.5 5.5C14.5 8.5 12 11 8 14z"/>'
        '<line x1="8" y1="14" x2="8" y2="6" stroke-linecap="round"/>'
        '</svg>',
        "No dietary badges",
    ),
}

_GAP_CHECKS: list[tuple[str, str]] = [
    ("has_video", "no_video"),
    ("has_faq", "no_faq"),
    ("has_schema", "no_schema"),
    ("subscription_available", "no_subscription"),
    ("has_dietary_badges", "no_dietary_badges"),
]


def _badge(text: str, colour: str) -> str:
    return f'<span class="badge" style="background:{colour}22;color:{colour}">{text}</span>'


def _run_button(url: str) -> str:
    return f'<button type="button" class="run-product-btn" data-url="{escape(url, quote=True)}">Run</button>'


def _wilson_bar(w: float) -> str:
    pct = int(w * 100)
    return f'<span class="bar-wrap"><span class="bar" style="width:{pct}%"></span></span>{w:.3f}'


def _section_header(insights: dict) -> str:
    h = insights.get("health_summary", {})
    ts = insights.get("generated_at", "")[:10]
    n = h.get("total_products", 0)
    analyse_panel = (
        '<div class="analyse-bar">'
        '<div class="search-wrap">'
        '<input id="pdp-url" type="text" autocomplete="off" '
        'placeholder="Product name or URL... e.g. Whey Protein 360">'
        '<div id="suggestions" class="suggestions"></div>'
        '</div>'
        '<button id="analyse-btn" onclick="runAnalyse()">Analyse</button>'
        '<span id="srv-status" class="srv-status"></span>'
        '</div>'
        '<pre id="run-log" class="run-log" style="display:none"></pre>'
        '<div id="report-link" style="display:none;margin-bottom:12px">'
        '<a id="report-anchor" href="#" target="_blank" class="report-link-btn">Open report &rarr;</a>'
        '</div>'
    )
    return (
        f'<h1>PW PDP Performance Dashboard</h1>'
        f'<p class="sub">Generated {ts} &mdash; {n} products tracked &mdash; '
        f'Jesse Theron</p>'
        + analyse_panel
    )


def _section_health(health: dict) -> str:
    n = health.get("total_products", 0)
    risk = health.get("social_proof_risk", 0)
    no_tier = health.get("no_tier", 0)
    dead = health.get("priority_products", 0)
    stale = health.get("stale_products", 0)
    gaps = health.get("cross_sell_gaps", 0)
    new_l = health.get("new_launches", 0)
    cards = [
        f'<div class="card"><div class="num">{n}</div><div class="lbl">Products tracked</div></div>',
        f'<div class="card {"danger" if risk>10 else "warn"}"><div class="num">{risk}</div>'
        f'<div class="lbl">Social proof risk (CRITICAL+LOW)</div></div>',
        f'<div class="card warn"><div class="num">{no_tier}</div>'
        f'<div class="lbl">Missing tier assignment</div></div>',
        f'<div class="card danger"><div class="num">{dead}</div>'
        f'<div class="lbl">Priority products (DEAD ZONE)</div></div>',
        f'<div class="card warn"><div class="num">{stale}</div>'
        f'<div class="lbl">Stale hero products (high Wilson, no recent reviews)</div></div>',
        f'<div class="card"><div class="num">{gaps}</div>'
        f'<div class="lbl">Cross-sell gaps</div></div>',
        f'<div class="card"><div class="num">{new_l}</div>'
        f'<div class="lbl">New launches (&lt;15 reviews)</div></div>',
    ]
    return f'<h2>Catalogue Health</h2><div class="cards">{"".join(cards)}</div>'


def _key_gaps(p: dict) -> str:
    """Return SVG line icons for each missing CRO feature."""
    gaps = ""
    for field, icon_key in _GAP_CHECKS:
        if not p.get(field):
            svg, label = _GAP_ICONS[icon_key]
            gaps += f'<span class="icon-gap" title="{label}">{svg}</span>'
    return gaps or '<span style="color:#4b5563">-</span>'


def _section_table(products: list) -> str:
    headers = [
        ("Name", False), ("Tier", False), ("Wilson ^", True),
        ("Reviews", True), ("Social Proof", False), ("Hygiene", True),
        ("Optimisation", True), ("Key Gaps", False), ("Quadrant", False), ("Run", False),
    ]
    ths = "".join(
        f'<th onclick="sortTable(\'pt\',{i},{str(num).lower()})">{lbl}</th>'
        for i, (lbl, num) in enumerate(headers)
    )
    rows = []
    for idx, p in enumerate(sorted(products, key=lambda x: x.get("wilson_score", 0), reverse=True)):
        w = p.get("wilson_score", 0)
        sp = p.get("social_proof_flag")
        sp_colour = SOCIAL_PROOF_COLOURS.get(sp, "#94a3b8")
        sp_text = sp or "OK"
        qt = p.get("opportunity_tier", "")
        qt_colour = QUADRANT_COLOURS.get(qt, "#6b7280")
        hy = p.get("hygiene_score", 0)
        opt = p.get("optimisation_score", 0)
        opt_max = p.get("optimisation_max", 1) or 1
        url = p.get("url", "")
        tier = p.get("tier") or "<span class='dim'>none</span>"
        extra_class = ' class="collapsed-extra"' if idx >= 10 else ""
        rows.append(
            f'<tr{extra_class}>'
            f'<td><a href="{p.get("url","")}" target="_blank">{p.get("name","")}</a></td>'
            f'<td>{tier}</td>'
            f'<td data-val="{w}">{_wilson_bar(w)}</td>'
            f'<td data-val="{p.get("review_count",0)}">{p.get("review_count",0)}</td>'
            f'<td>{_badge(sp_text, sp_colour)}</td>'
            f'<td data-val="{hy}">{hy}/3</td>'
            f'<td data-val="{opt}">{opt}/{opt_max}</td>'
            f'<td>{_key_gaps(p)}</td>'
            f'<td>{_badge(qt, qt_colour)}</td>'
            f'<td>{_run_button(url)}</td>'
            f'</tr>'
        )
    return (
        f'<h2>Product Rankings</h2>'
        f'<table id="pt" class="rankings-collapsed" data-col="-1" data-dir="asc" data-collapsed="true">'
        f'<thead><tr>{ths}</tr></thead><tbody>{"".join(rows)}</tbody></table>'
        f'<button type="button" id="rankings-toggle" class="rankings-toggle" onclick="toggleRankings()">'
        f'Show all {len(rows)} products</button>'
    )


def _section_correlations(correlations: list) -> str:
    note = (
        '<p class="note">Prototype view: scores are currently driven by catalogue-observable '
        'signals and Wilson Score, not GA4 conversion. Features present on every product or '
        'missing from every product are excluded below because they create false lift. In '
        'production this section is replaced by GA4 conversion, add-to-cart, scroll depth, '
        'and the Bayesian Beta-Binomial model with Thompson Sampling.</p>'
    )
    driver_cards = (
        '<div class="cards">'
        '<div class="card"><div class="num">1</div><div class="lbl">Review confidence: Wilson Score blends rating + volume, so mature proof outranks tiny perfect ratings.</div></div>'
        '<div class="card"><div class="num">2</div><div class="lbl">Page hygiene: schema, video, subscription, cross-sell and tier gaps define optimisation headroom.</div></div>'
        '<div class="card"><div class="num">3</div><div class="lbl">PDP voice: report prompts now use public-site-derived PDP voice and category patterns.</div></div>'
        '<div class="card placeholder"><div class="num">4</div><div class="lbl">Production driver: GA4/Hotjar/Richpanel will quantify real conversion impact.</div></div>'
        '</div>'
    )
    filtered = [
        c for c in correlations
        if c.get("products_with", 0) >= 10
        and c.get("products_without", 0) >= 10
        and abs(c.get("wilson_lift", 0)) >= 0.02
    ]
    if not filtered:
        return (
            f'<h2>What\'s Driving Scores</h2>{note}{driver_cards}'
            '<p class="dim">No mixed-coverage feature currently shows Wilson lift &gt;= 0.02. '
            'The scrape found many features that are either universal or universally missing, '
            'so they are treated as hygiene gaps rather than score drivers.</p>'
        )
    rows = []
    for c in filtered:
        lift = c["wilson_lift"]
        colour = "#22c55e" if lift > 0 else "#ef4444"
        sign = "+" if lift >= 0 else ""
        rows.append(
            f'<tr><td>{c["feature"].replace("_"," ")}</td>'
            f'<td>{c["products_with"]}</td><td>{c["mean_wilson_with"]:.3f}</td>'
            f'<td>{c["products_without"]}</td><td>{c["mean_wilson_without"]:.3f}</td>'
            f'<td style="color:{colour};font-weight:600">{sign}{lift:.3f}</td></tr>'
        )
    ths = "".join(
        f'<th>{h}</th>' for h in
        ["Feature", "With (n)", "Mean Wilson (with)", "Without (n)", "Mean Wilson (without)", "Lift"]
    )
    return (
        f'<h2>What\'s Driving Scores</h2>{note}{driver_cards}'
        f'<table><thead><tr>{ths}</tr></thead><tbody>{"".join(rows)}</tbody></table>'
    )

def _section_matrix(products: list) -> str:
    W, H, M = 560, 420, 50
    pw, ph = W - 2 * M, H - 2 * M
    # Divider lines at wilson=0.6 (y) and opt_ratio=0.6 (x)
    dx = M + int(0.6 * pw)
    dy = M + int((1 - 0.6) * ph)
    circles = []
    for p in products:
        if p.get("new_launch_flag"):
            continue
        w = p.get("wilson_score", 0)
        opt = p.get("optimisation_score", 0)
        opt_max = p.get("optimisation_max", 1) or 1
        opt_r = opt / opt_max
        cx = M + int(opt_r * pw)
        cy = M + int((1 - w) * ph)
        r = max(5, min(18, int(5 + sqrt(p.get("review_count", 0)) * 0.6)))
        colour = QUADRANT_COLOURS.get(p.get("opportunity_tier", ""), "#6b7280")
        name = p.get("name", "")
        tip = f'{name} | Wilson: {w:.3f} | Opt: {opt}/{opt_max}'
        circles.append(
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{colour}" '
            f'fill-opacity=".7" stroke="{colour}" stroke-width="1">'
            f'<title>{tip}</title></circle>'
        )
    labels = [
        (M + pw // 4, M + ph // 4, "BRAND HEROES", "Safeguard these. Basis for A/B tests."),
        (M + pw // 4, M + 3 * ph // 4, "HIDDEN GEMS", "Great product, page letting it down."),
        (M + 3 * pw // 4, M + ph // 4, "TRAFFIC WASTERS", "Page solid. Check price/formulation."),
        (M + 3 * pw // 4, M + 3 * ph // 4, "DEAD ZONES", "Structural failure. Prioritise."),
    ]
    label_svg = "".join(
        f'<text x="{x}" y="{y}" text-anchor="middle" fill="#94a3b8" '
        f'font-size="11" font-weight="600">{lbl}</text>'
        f'<text x="{x}" y="{y+14}" text-anchor="middle" fill="#64748b" font-size="9">{sub}</text>'
        for x, y, lbl, sub in labels
    )
    axis_labels = (
        f'<text x="{W//2}" y="{H-6}" text-anchor="middle" fill="#94a3b8" font-size="11">'
        f'Optimisation Score %</text>'
        f'<text x="14" y="{H//2}" text-anchor="middle" fill="#94a3b8" font-size="11" '
        f'transform="rotate(-90,14,{H//2})">Wilson Score</text>'
    )
    svg = (
        f'<svg width="{W}" height="{H}" xmlns="http://www.w3.org/2000/svg">'
        f'<rect width="{W}" height="{H}" fill="#111827" rx="8"/>'
        f'<line x1="{dx}" y1="{M}" x2="{dx}" y2="{M+ph}" stroke="#2d3f55" stroke-width="1.5" stroke-dasharray="4"/>'
        f'<line x1="{M}" y1="{dy}" x2="{M+pw}" y2="{dy}" stroke="#2d3f55" stroke-width="1.5" stroke-dasharray="4"/>'
        f'{label_svg}{axis_labels}'
        f'{"".join(circles)}'
        f'</svg>'
    )
    return f'<h2>Opportunity Matrix</h2><div class="svgwrap">{svg}</div>'


def _section_priority(products: list) -> str:
    non_new = [p for p in products if not p.get("new_launch_flag")]
    if not non_new:
        return ""
    cutoff = sorted(p.get("wilson_score", 0) for p in non_new)[len(non_new) // 4]
    priority = [p for p in non_new if p.get("wilson_score", 0) <= cutoff]
    priority.sort(key=lambda x: x.get("wilson_score", 0))
    rows = []
    for p in priority[:20]:
        url = p.get("url", "")
        sp = p.get("social_proof_flag")
        sp_colour = SOCIAL_PROOF_COLOURS.get(sp, "#94a3b8")
        rows.append(
            f'<tr><td><a href="{url}" target="_blank">{p.get("name","")}</a></td>'
            f'<td>{p.get("wilson_score",0):.3f}</td>'
            f'<td>{_badge(sp or "OK", sp_colour)}</td>'
            f'<td>{_key_gaps(p)}</td>'
            f'<td>{_run_button(url)}</td></tr>'
        )
    ths = "".join(f'<th>{h}</th>' for h in ["Name", "Wilson", "Social Proof", "Top Gaps", "Run"])
    return (
        f'<h2>Priority Products (bottom quartile, excl. new launches)</h2>'
        f'<table><thead><tr>{ths}</tr></thead><tbody>{"".join(rows)}</tbody></table>'
    )


def _section_placeholders() -> str:
    items = [
        ("Conversion Rate", "Requires GA4. Currently showing Wilson Score as proxy."),
        ("Add to Cart %", "Requires GA4."),
        ("Scroll Depth", "Requires Hotjar."),
    ]
    cards = "".join(
        f'<div class="card placeholder"><div class="num">-</div>'
        f'<div class="lbl">{lbl}</div><div class="ph-lbl">{note}</div></div>'
        for lbl, note in items
    )
    note = (
        '<p class="note">When analytics are connected, Wilson Score proxy is replaced with '
        'actual conversion data and recommendations gain quantified lift.</p>'
    )
    return f'<h2>Analytics (Placeholder)</h2><div class="cards">{cards}</div>{note}'


def generate_dashboard(insights: dict, output_path: str = "output/dashboard.html") -> str:
    """Generate catalogue-level PDP performance dashboard. Returns output_path."""
    products = insights.get("products", [])
    health = insights.get("health_summary", {})
    correlations = insights.get("feature_correlations", [])
    body = "\n".join([
        _section_header(insights),
        '<div class="section">', _section_health(health), '</div>',
        '<div class="section">', _section_table(products), '</div>',
        '<div class="section">', _section_matrix(products), '</div>',
        '<div class="section">', _section_correlations(correlations), '</div>',
        '<div class="section">', _section_priority(products), '</div>',
        '<div class="section">', _section_placeholders(), '</div>',
    ])
    # Products list for autocomplete - name + url only
    products_data = [{"name": p.get("name", ""), "url": p.get("url", "")} for p in products]
    products_script = f"<script>const PRODUCTS={json.dumps(products_data, ensure_ascii=False)};</script>"

    html = (
        "<!DOCTYPE html><html lang='en'><head><meta charset='UTF-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>PW PDP Dashboard</title>"
        + _css()
        + "</head><body>"
        + body
        + "<footer style='margin-top:40px;color:#4b5563;font-size:.75rem;'>"
        "Generated by PW PDP Optimisation Agent v0.1</footer>"
        + products_script
        + _js()
        + "</body></html>"
    )
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)
    logger.info("Dashboard saved to %s", output_path)
    return output_path

