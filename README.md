# PW PDP Optimisation Agent

A Python CLI that scrapes Protein Works product pages, analyses them across 11 conversion dimensions using Claude, and produces self-contained HTML reports with prioritised, evidence-backed recommendations — plus a catalogue-level dashboard that scores every PW product and surfaces where to focus.

Built as a take-home interview submission. Design priorities: structured prompt chain, compliance as a hard gate, every recommendation quoting verifiable source text, honest measurement framework, catalogue intelligence without analytics access.

---

## What it does

**Single product report (`--url`)**
1. Scrapes a live PDP — 49+ structured fields including paginated review texts (Magento AJAX, up to 20 pages), dietary badges, BNPL signals, cross-sell count; runs deterministic pre-scoring of binary rubric criteria (no API call) and 3 standalone uplift checks (trust signal ceiling, return policy, PageSpeed mobile)
2. Analyses customer reviews for sentiment, recurring themes, and claim–review discrepancies (cached 7 days)
3. Loads brand context, brand voice profile, catalogue rank; injects category-relevant PDP standards from `data/pw_pdp_standards.json`
4. Runs a compliance gate — halts the pipeline if a prohibited claim is found
5. Fires 11 parallel Claude API calls (one per dimension), with verified facts pre-injected so Claude can't contradict the extractor; then runs a critic quality gate (fuzzy evidence check + contradiction/duplicate scan) as a 12th call
6. Routes each recommendation to a priority tier (P0 block → P4 backlog); critic flags force suspicious recs to P2; accepted/rejected decisions from previous runs are injected as few-shot examples to calibrate tone and specificity
7. Snapshots the page state, diffs against previous runs, annotates age and staleness; P4 high-impact recs open > 60 days are auto-promoted to P2
8. Outputs a self-contained HTML report: scorecard, compliance panel, review intelligence, uplift checks, critic quality report, recommendations table, measurement framework

**Catalogue dashboard (`--dashboard`)**
1. Discovers all PW product categories via sitemap (34 depth-3 subcategory pages across shakes, supplements, foods, accessories — parent pages skipped; ~103 unique products); scrapes each for feature presence and ranks by Wilson Score
2. Runs deterministic hygiene (H1, price, subscription — 3 pts) and optimisation (DTC benchmark) scores per product
3. Assigns each product to a quadrant: BRAND HERO / HIDDEN GEM / TRAFFIC WASTER / DEAD ZONE
4. Computes feature correlations — which page elements correlate with higher Wilson scores in PW's own catalogue
5. Starts a local server at `http://localhost:5050/` and opens the dashboard in your browser
6. In the dashboard: type a product name (3+ chars) and choose from the autocomplete dropdown, or paste a URL — click **Analyse** to run the full pipeline live; output streams in the page; a button to open the report appears when done

---

## Quickstart

```bash
# Install deps (Python 3.10+)
pip install -r requirements.txt

# Add your API key
cp .env.example .env
# edit .env → ANTHROPIC_API_KEY=sk-ant-...

# Run without any API key or URL (demo mode)
python run.py --demo

# Analyse a live page
python run.py --url https://www.theproteinworks.com/ai-greens

# With a comparator (enables dimension i — creative ideas)
python run.py --url https://www.theproteinworks.com/ai-greens \
              --compare https://www.theproteinworks.com/total-mass-matrix

# Build the full product catalogue baseline only
python run.py --catalogue

# Generate the catalogue dashboard — scrapes ~103 products, starts a local server,
# opens http://localhost:5050/ in your browser. Ctrl+C to stop.
python run.py --dashboard

# Log a marketer decision on a recommendation (accept / edit / reject)
python run.py --decide e-01 accept ''
python run.py --decide a-02 edit 'Revised headline copy here'
python run.py --decide b-01 reject 'Already A/B tested — no uplift seen'

# Print acceptance rate report from feedback log
python run.py --feedback

# Print assembled prompts before each API call (debug)
python run.py --url https://www.theproteinworks.com/ai-greens --verbose
```

Output lands in `output/` — reports as `report_{slug}_{timestamp}.html`, dashboard as `dashboard.html`.

---

## Demo report

`python run.py --demo` generates `output/report_demo.html` with no API key, no network calls, and no scraping. It uses hardcoded MOCK_DATA for the AI Greens PDP.

**What the demo report contains:**
- All 11 dimensions scored with criteria-level rubric breakdowns (a–k)
- Compliance panel: 3× POTENTIAL_BREACH flags (aggregate health count, "boosts gut health", immune claim wording) + 1× PERMITTED (Vitamin C immune function)
- Review intelligence: mixed sentiment, top praise (energy, gut health), top complaint (earthy flavour), and a claim–review gap on the taste copy
- Uplift checks: trust signal ceiling WARNING (5 types vs 3 threshold), return policy FAIL, PageSpeed mobile WARNING (score 62)
- Critic quality report: a fuzzy flag on the taste evidence quote, and a noted coordination requirement between the H1 and SEO dimension recommendations
- 7 routed recommendations (P1–P3) including one with `stale_flag: CRITICAL_OVERDUE` to show the age-tracking behaviour
- Catalogue context showing rank 12/57 (illustrative — real catalogue is ~103 products)

The demo is designed to show an interviewer every report section without running the pipeline. All findings are realistic and PW-specific.

---

## Architecture

```
URL / cron / webhook
        │
   extractor.py           requests + BeautifulSoup → 49+ field page dict
        │                 review_texts, dietary_badges, bnpl_mentioned,
        │                 flavour_count, cross_sell_count, latest_review_date
        │
   deterministic_scorer.py  rule-based pre-scoring of binary rubric criteria
        │                 (no API call); also runs 3 uplift checks:
        │                 trust signal ceiling, return policy on PDP, PageSpeed mobile
        │
   review_analyser.py     Claude NLP on review text — sentiment, themes,
        │                 claim–review gaps (cached 7 days per product)
        │
   brand_context.py       static PW facts injected into every prompt
   brand_voice.py         live-scraped PW tone profile (cached 7 days)
   catalogue.py           Wilson Score baseline across all live PDPs
   catalogue_insights.py  feature correlations, hygiene/optimisation scores,
                          BRAND_HERO / HIDDEN_GEM / TRAFFIC_WASTER / DEAD_ZONE quadrants
        │
   compliance_gate.py     claim extraction + PERMITTED/CONDITIONAL/PROHIBITED
        │ (halt if block)
   analyser.py            11 parallel Claude calls, one per dimension
        │
   critic.py              post-analysis quality gate: fuzzy evidence check
        │                 (difflib) + Claude contradiction/duplicate scan
        │
   router.py              P0–P4 routing by confidence × impact × evidence
        │                 (critic flags force suspicious recs to P2)
        │
   tracker.py             snapshot diff, stable rec IDs
        │
   report.py              self-contained HTML report (with Review Intelligence section)
   dashboard.py           self-contained HTML catalogue dashboard
```

### The 11 dimensions

| ID | Name | What it checks |
|----|------|----------------|
| a | Headline clarity | Benefit legible in <5 seconds; no jargon |
| b | Benefit hierarchy | Outcomes first, not ingredient lists |
| c | Product positioning | Why PW, not Amazon or a competitor |
| d | Customer objections | Taste, price, efficacy — anticipated and answered |
| e | Trust signals | Review count thresholds, certifications, specificity |
| f | SEO & AEO | Title, schema, FAQ markup, AI-answer readiness |
| g | Visual messaging | Gallery as a second content track, not packaging shots |
| h | DTC benchmark | vs AG1/Ritual: above-fold, CTA, subscription, mobile |
| i | Creative ideas | Specific adoptable gaps vs a comparator page |
| j | Channel comparison | PW PDP vs own Amazon listing — social proof gap, price gap |
| k | Brand voice | Copy consistency against scraped PW voice profile |

Compliance runs separately, before these, and can block the whole pipeline.

### Routing tiers

| Priority | Trigger | Action |
|----------|---------|--------|
| P0 | Prohibited claim detected | Halt + alert |
| P1 | confidence ≥ 0.85, low/medium impact, low effort | Implementation queue |
| P2 | confidence < 0.85 OR high impact | Human review, 48h SLA |
| P3 | confidence < 0.6 AND high impact | Urgent review, 4h SLA |
| P4 | Low gap, low confidence, low impact | Backlog |

Override: any recommendation with `evidence: [not found on page]`, or flagged by the critic as suspicious/contradictory, is forced to P2 regardless of confidence score.

**Age-based escalation (tracker):** every recommendation is annotated with `days_open` and `stale_flag` on each run. SLA thresholds: P1 → 7 days, P2 → 5 days, P3 → 2 days, P4 → 60 days. P4 recs that are high-impact and have been open >60 days are automatically promoted to P2 with an updated routing note.

---

## Feedback loop

Every `--decide` call appends to `output/feedback_log.json` with the decision, the original recommendation, the evidence, and the product context (category, tier, review count).

On the next analysis run for any product in the same category, `analyser.py` fetches the 3 most recent accepted and 3 most recent rejected examples for each dimension and injects them into the Claude prompt as a "PRIOR EXAMPLES" block. This calibrates tone, specificity, and what the team considers actionable — without any fine-tuning or model change.

`python run.py --feedback` prints acceptance rates by dimension. Dimensions with >80% acceptance are flagged "consider P1 elevation"; <35% are flagged "investigate — low acceptance".

---

## Dashboard — catalogue intelligence

`python run.py --dashboard` generates `output/dashboard.html`:

**Catalogue Health** — six headline numbers: total products, social proof risk (CRITICAL + LOW review count), missing tier assignments, dead zone products, stale hero products (high Wilson, no recent reviews), cross-sell gaps.

**Product Rankings** — sortable table for all products. Columns: name, tier, Wilson Score (bar), review count, social proof flag, hygiene score (N/3), optimisation score (N/M), key gap icons, quadrant badge, copy-paste analysis command.

**What's Driving Scores** — feature correlation table. For each of 10 page features, shows mean Wilson Score with vs. without that feature across the catalogue. Filtered to features with mixed coverage (≥ 10 products each way) and abs(lift) ≥ 0.02. Framed explicitly as correlation, not causation.

**Opportunity Matrix** — inline SVG 2×2 quadrant chart. X-axis: optimisation score %. Y-axis: Wilson Score. Each product is a dot sized by review count. Hover for name and scores.

**Priority Products** — bottom-quartile products (excluding new launches) with specific gap badges and analysis commands.

**Analyse from the browser** — type 3+ letters of a product name to get an autocomplete dropdown, or paste a URL directly. Click **Analyse** to run the pipeline live; output streams into a log panel. An **Open report** button appears when done, linking directly to the HTML report.

**Quadrant definitions:**

| Quadrant | Condition | Recommended action |
|----------|-----------|--------------------|
| BRAND HERO | Wilson ≥ 0.6, optimisation ≥ 60% | Safeguard. Basis for A/B tests. |
| HIDDEN GEM | Wilson ≥ 0.6, optimisation < 60% | Quick wins — page is letting a good product down |
| TRAFFIC WASTER | Wilson < 0.6, optimisation ≥ 60% | Page is solid. Investigate price, formulation, positioning |
| DEAD ZONE | Wilson < 0.6, optimisation < 60% | Structural failure. Prioritise for full analysis |
| NEW LAUNCH | review_count < 15 | Excluded from quadrant. Insufficient data. |

---

## Review Intelligence

Every `--url` run now includes a Review Intelligence section in the HTML report:

- **Sentiment** badge (positive / mixed / negative)
- **Top praise** and **top complaints** extracted from up to 20 review bodies
- **Claim–review gaps table** — each page claim checked against what reviewers actually say. Flags genuine discrepancies (e.g. "clean and fresh taste" vs. "earthy, strong flavour" on AI Greens)
- **Review velocity note** — whether reviews are concentrated in one period or spread over time

Review texts come from the Magento AJAX pagination endpoint (`/review/product/listAjax/id/{id}/?p={n}`), which returns the full review corpus — AI Greens returns 217 reviews across multiple pages, vs. the ~5 visible in the static HTML. Fields added to the page dict: `reviews`, `reviews_scraped`, `reviews_paginated`, `reviews_source`.

The catalogue dashboard (`--dashboard`) uses lightweight scraping (no AJAX pagination) to keep build time reasonable across 103 products. Full per-product review pagination for the dashboard is a TODO — the right fix in production is either a per-product cache or a direct Magento/analytics API feed (see `src/catalogue_insights.py`).

Results cached per product for 7 days in `output/review_cache/`.

---

## Data files

| File | Purpose |
|------|---------|
| `data/compliance_rules.json` | Curated EFSA/UK FSA claim patterns (PERMITTED / CONDITIONAL / PROHIBITED / WATCHLIST) |
| `data/rubrics/a–k.json` | One rubric per dimension — criteria, weights, PW-specific context |
| `data/benchmarks/dtc_supplement.json` | Conversion benchmarks (Baymard, Yotpo, Forge Digital) |
| `data/pw_pdp_standards.json` | Cross-page audit of live PW site — used for context injection |
| `output/catalogue_baseline.json` | Wilson Score-ranked product list (auto-generated by `--catalogue`) |
| `output/catalogue_insights.json` | Feature correlations and opportunity scores (auto-generated by `--dashboard`) |
| `output/brand_voice_cache.json` | Scraped PW tone profile (7-day TTL) |
| `output/review_cache/{slug}.json` | Per-product review analysis (7-day TTL) |

The compliance list is intentionally human-curated. The agent retrieves from this list — it never interprets raw legislation.

---

## Extending it

### Add or edit a dimension rubric
Edit the relevant `data/rubrics/{id}.json`. The analyser loads rubrics at runtime — no code change needed.

### Add compliance rules
Append to `data/compliance_rules.json`. Follow the existing schema: `pattern`, `type`, `market`, optional `condition` or `note`.

### Swap the model
`analyser.py`, `review_analyser.py`, `compliance_gate.py`, and `critic.py` all use `claude-sonnet-4-6`. Change the `MODEL` constant at the top of each file.

### Trigger via webhook
The pipeline is a plain Python function (`_run_pipeline` in `run.py`). Wrap it in a Flask route or an n8n HTTP node to trigger on Magento publish events.

### Connect to Airtable / Slack
`router.py` returns a list of dicts. Post P0/P3 items to a Slack webhook; write all routed recs to an Airtable base via its REST API. The recommendation schema (`rec_id`, `priority`, `routing_note`, etc.) maps directly to Airtable fields.

### Close the measurement loop
Each recommendation gets a stable `rec_id` and an `implementation_date` once applied. When GA4 or Magento analytics access is available, join on `rec_id` + implementation date to run matched-pair conversion experiments. `tracker.py` already logs the append-only record needed for this.

### Refresh the dashboard
```bash
python run.py --dashboard   # re-scrapes all products, regenerates dashboard.html
```
Run on a schedule (cron, n8n, GitHub Actions) to keep the catalogue view current.

---


## Known limitations (v1)

- **No analytics access** — measurement framework is designed; business outcome claims are hypothetical until GA4/Magento is connected. Dashboard uses Wilson Score as a conversion proxy — labelled as such throughout.
- **Visual assessment** — image count and video presence are detected from HTML; above-fold composition requires a headless browser (Firecrawl in production).
- **Review lag** — PW publishes reviews on a ~3-month rolling cycle. The extractor captures `latest_review_date` and flags stale products in the dashboard. Review Intelligence is based on published reviews only.
- **Flavour/size dropdowns** — PW renders variant selectors via JavaScript. `flavour_count` and `size_variant_count` return 0 for most products from static HTML; this requires a JS-capable scraper in production.
- **UK market only** — UK/EU compliance divergence is handled in design; the prototype demonstrates the UK path.

See `docs/architecture.md` for the full v2 data enrichment map and the complete measurement framework design (not tracked in repo — local only).
