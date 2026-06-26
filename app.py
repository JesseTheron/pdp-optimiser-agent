"""Flask web wrapper for the PW PDP Optimisation CLI."""

import os
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, Response, abort, jsonify, redirect, render_template_string, request, send_file, stream_with_context, url_for

load_dotenv()

app = Flask(__name__)
OUTPUT_DIR = Path("output")
OUTPUT_DIR.mkdir(exist_ok=True)

jobs: dict[str, dict] = {}

# ---------------------------------------------------------------------------
# Shared CSS
# ---------------------------------------------------------------------------

_BASE_STYLE = """
* { box-sizing: border-box; margin: 0; padding: 0; }
body {
  background: #0a0f1e;
  color: #e8eaf0;
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  min-height: 100vh;
  padding: 2rem 1rem;
}
a { color: #f0c040; text-decoration: none; }
a:hover { text-decoration: underline; }
h1 { color: #f0c040; font-size: 1.6rem; margin-bottom: 0.25rem; }
h2 { color: #f0c040; font-size: 1.1rem; margin-bottom: 1rem; }
.container { max-width: 860px; margin: 0 auto; }
.subtitle { color: #8892a4; font-size: 0.9rem; margin-bottom: 2rem; }
.card {
  background: #111827;
  border: 1px solid #1e2d4a;
  border-radius: 8px;
  padding: 1.5rem;
  margin-bottom: 1.5rem;
}
label { display: block; color: #8892a4; font-size: 0.85rem; margin-bottom: 0.4rem; }
input[type=text], select {
  width: 100%;
  background: #0a0f1e;
  border: 1px solid #2a3a5c;
  border-radius: 5px;
  color: #e8eaf0;
  font-size: 1rem;
  padding: 0.55rem 0.75rem;
  margin-bottom: 1rem;
}
input[type=text]:focus, select:focus {
  outline: none;
  border-color: #f0c040;
}
.btn {
  background: #f0c040;
  border: none;
  border-radius: 5px;
  color: #0a0f1e;
  cursor: pointer;
  font-size: 0.95rem;
  font-weight: 700;
  padding: 0.6rem 1.4rem;
}
.btn:hover { background: #ffd060; }
.btn-ghost {
  background: transparent;
  border: 1px solid #f0c040;
  color: #f0c040;
  border-radius: 5px;
  font-size: 0.9rem;
  padding: 0.5rem 1.1rem;
  cursor: pointer;
  display: inline-block;
  margin-top: 0.75rem;
}
.btn-ghost:hover { background: #f0c04015; text-decoration: none; }
table { width: 100%; border-collapse: collapse; font-size: 0.9rem; }
th { color: #8892a4; text-align: left; padding: 0.5rem 0.75rem; border-bottom: 1px solid #1e2d4a; }
td { padding: 0.55rem 0.75rem; border-bottom: 1px solid #1a2235; }
tr:last-child td { border-bottom: none; }
.badge {
  display: inline-block;
  border-radius: 4px;
  padding: 0.15rem 0.5rem;
  font-size: 0.75rem;
  font-weight: 600;
}
.badge-running { background: #1a3a5c; color: #60b4ff; }
.badge-done    { background: #0f3020; color: #4ade80; }
.badge-error   { background: #3a0f1a; color: #f87171; }
.log-box {
  background: #060a12;
  border: 1px solid #1e2d4a;
  border-radius: 5px;
  color: #8892a4;
  font-family: 'Courier New', monospace;
  font-size: 0.8rem;
  max-height: 220px;
  overflow-y: auto;
  padding: 0.75rem 1rem;
  white-space: pre-wrap;
  word-break: break-all;
  margin-top: 1rem;
}
.spinner {
  display: inline-block;
  width: 18px; height: 18px;
  border: 3px solid #1e2d4a;
  border-top-color: #f0c040;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
  vertical-align: middle;
  margin-right: 0.5rem;
}
@keyframes spin { to { transform: rotate(360deg); } }
.row { display: flex; gap: 1rem; align-items: flex-end; }
.row .grow { flex: 1; }
.row .shrink { flex-shrink: 0; }
"""

# ---------------------------------------------------------------------------
# Background worker
# ---------------------------------------------------------------------------

def _run_pipeline(job_id: str, cmd: list[str]) -> None:
    """Run the CLI pipeline in a background thread, streaming log lines into jobs dict."""
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            cwd=Path(__file__).parent,
        )
        log_lines: list[str] = []
        assert proc.stdout is not None
        for line in proc.stdout:
            line = line.rstrip()
            log_lines.append(line)
            jobs[job_id]["log_lines"] = log_lines[:]
        proc.wait(timeout=300)
        log = "\n".join(log_lines)
        match = re.search(r"Report saved to (output/\S+\.html)", log)
        rc = proc.returncode
        if match and Path(match.group(1)).exists():
            jobs[job_id].update(status="done", output_path=match.group(1), log=log, returncode=rc)
        else:
            error_msg = f"Process exited with code {rc}." if rc != 0 else "Report path not found."
            jobs[job_id].update(status="error", error=error_msg, log=log, returncode=rc)
    except subprocess.TimeoutExpired:
        jobs[job_id].update(status="error", error="Pipeline timed out after 300 seconds.", log="", returncode=1)
    except Exception as exc:
        jobs[job_id].update(status="error", error=str(exc), log="", returncode=1)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _list_reports() -> list[dict]:
    """Return existing output reports sorted newest first."""
    reports = []
    for p in OUTPUT_DIR.glob("report_*.html"):
        reports.append({
            "filename": p.name,
            "mtime": p.stat().st_mtime,
            "mtime_str": time.strftime("%Y-%m-%d %H:%M", time.localtime(p.stat().st_mtime)),
        })
    reports.sort(key=lambda r: r["mtime"], reverse=True)
    return reports


def _python() -> str:
    """Return the current Python executable path."""
    return sys.executable


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/form")
def index():
    reports = _list_reports()
    rows = ""
    for r in reports:
        label = r["filename"].replace("report_", "").replace(".html", "")
        rows += (
            f'<tr>'
            f'<td><a href="/reports/{r["filename"]}">{label}</a></td>'
            f'<td style="color:#8892a4">{r["mtime_str"]}</td>'
            f'</tr>'
        )
    table_section = ""
    if rows:
        table_section = f"""
        <div class="card">
          <h2>Previous Reports</h2>
          <table>
            <thead><tr><th>Report</th><th>Generated</th></tr></thead>
            <tbody>{rows}</tbody>
          </table>
        </div>"""

    return render_template_string(f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>PW PDP Optimiser</title>
  <style>{_BASE_STYLE}</style>
</head>
<body>
<div class="container">
  <h1>PW PDP Optimiser</h1>
  <p class="subtitle">Analyse a Protein Works product page across 11 conversion dimensions. &nbsp;<a href="/dashboard" style="font-weight:700;">View catalogue dashboard &rarr;</a></p>

  <div class="card">
    <h2>New Analysis</h2>
    <form method="POST" action="/analyse">
      <div class="row">
        <div class="grow">
          <label for="url">Product page URL</label>
          <input type="text" id="url" name="url"
                 placeholder="https://www.theproteinworks.com/ai-greens" required>
        </div>
        <div class="shrink" style="padding-bottom:1rem">
          <label for="market">Market</label>
          <select id="market" name="market" style="width:auto">
            <option value="uk" selected>UK</option>
            <option value="de">DE</option>
            <option value="fr">FR</option>
            <option value="ie">IE</option>
            <option value="es">ES</option>
            <option value="pl">PL</option>
          </select>
        </div>
      </div>
      <button type="submit" class="btn">Analyse</button>
      <a href="/demo" class="btn-ghost">Run demo (no API key needed)</a>
    </form>
  </div>

  {table_section}
</div>
</body>
</html>""")


@app.post("/analyse")
def analyse():
    url = request.form.get("url", "").strip()
    market = request.form.get("market", "uk").strip()
    if not url:
        return redirect(url_for("index"))

    job_id = str(uuid.uuid4())
    jobs[job_id] = {
        "status": "running",
        "url": url,
        "market": market,
        "output_path": None,
        "log": "",
        "log_lines": [],
        "error": None,
        "returncode": None,
        "started_at": time.time(),
    }
    cmd = [_python(), "run.py", "--url", url, "--market", market]
    thread = threading.Thread(target=_run_pipeline, args=(job_id, cmd), daemon=True)
    thread.start()
    return redirect(url_for("status", job_id=job_id))


@app.get("/status/<job_id>")
def status(job_id: str):
    job = jobs.get(job_id)
    if not job:
        abort(404)

    if job["status"] == "done":
        return redirect(url_for("report", job_id=job_id))

    elapsed = int(time.time() - job["started_at"])
    elapsed_str = f"{elapsed // 60}m {elapsed % 60}s" if elapsed >= 60 else f"{elapsed}s"

    if job["status"] == "error":
        log_tail = (job.get("log") or "")[-600:]
        return render_template_string(f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Analysis failed</title>
  <style>{_BASE_STYLE}</style>
</head>
<body>
<div class="container">
  <h1>Analysis failed</h1>
  <div class="card">
    <p style="color:#f87171;margin-bottom:0.75rem">&#x2717; {job.get("error", "Unknown error")}</p>
    <p style="color:#8892a4;font-size:0.85rem">URL: {job["url"]}</p>
    {"<div class='log-box'>" + log_tail + "</div>" if log_tail else ""}
  </div>
  <a href="/" class="btn-ghost">&larr; Back</a>
</div>
</body>
</html>""")

    # Running
    return render_template_string(f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta http-equiv="refresh" content="3">
  <title>Analysis running…</title>
  <style>{_BASE_STYLE}</style>
</head>
<body>
<div class="container">
  <h1>Analysis running…</h1>
  <div class="card">
    <p><span class="spinner"></span>Running 11-dimension analysis — this takes 60–90 seconds.</p>
    <p style="color:#8892a4;font-size:0.85rem;margin-top:0.75rem">
      URL: {job["url"]} &nbsp;|&nbsp; Elapsed: {elapsed_str}
    </p>
    <p style="color:#8892a4;font-size:0.8rem;margin-top:0.5rem">Page refreshes automatically every 3 seconds.</p>
  </div>
  <a href="/" class="btn-ghost">&larr; Back</a>
</div>
</body>
</html>""")


@app.get("/report/<job_id>")
def report(job_id: str):
    job = jobs.get(job_id)
    if not job:
        abort(404)
    if job["status"] != "done" or not job.get("output_path"):
        return redirect(url_for("status", job_id=job_id))
    path = Path(job["output_path"])
    if not path.exists():
        abort(404)
    return send_file(path.resolve(), mimetype="text/html")


@app.get("/reports/<filename>")
@app.get("/output/<filename>")
def serve_report(filename: str):
    """Serve any report from output/ by filename (for dashboard links)."""
    safe_name = os.path.basename(filename)
    if not safe_name.endswith(".html"):
        abort(400)
    path = OUTPUT_DIR / safe_name
    if not path.exists():
        abort(404)
    return send_file(path.resolve(), mimetype="text/html")


@app.get("/demo")
def demo():
    """Run --demo mode synchronously and serve the result."""
    try:
        subprocess.run(
            [_python(), "run.py", "--demo"],
            capture_output=True,
            text=True,
            timeout=60,
            cwd=Path(__file__).parent,
            check=True,
        )
    except subprocess.CalledProcessError as exc:
        log = (exc.stdout or "") + (exc.stderr or "")
        return render_template_string(f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Demo failed</title><style>{_BASE_STYLE}</style></head>
<body><div class="container">
  <h1>Demo failed</h1>
  <div class="card"><div class="log-box">{log[-800:]}</div></div>
  <a href="/" class="btn-ghost">&larr; Back</a>
</div></body></html>"""), 500
    except Exception as exc:
        return render_template_string(f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Demo failed</title><style>{_BASE_STYLE}</style></head>
<body><div class="container">
  <h1>Demo failed</h1>
  <div class="card"><p style="color:#f87171">{exc}</p></div>
  <a href="/" class="btn-ghost">&larr; Back</a>
</div></body></html>"""), 500

    return redirect(url_for("serve_report", filename="report_demo.html"))



@app.get("/")
def dashboard():
    """Serve the pre-built catalogue dashboard."""
    path = OUTPUT_DIR / "dashboard.html"
    if not path.exists():
        return render_template_string(f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Dashboard unavailable</title><style>{_BASE_STYLE}</style></head>
<body><div class="container">
  <h1>Dashboard unavailable</h1>
  <div class="card"><p style="color:#8892a4">Catalogue data not yet generated. Run <code>python run.py --catalogue</code> locally and commit the output files.</p></div>
  <a href="/" class="btn-ghost">&larr; Back</a>
</div></body></html>"""), 404
    return send_file(path.resolve(), mimetype="text/html")


@app.get("/health")
def health():
    """Health check for dashboard connectivity test."""
    return jsonify({"status": "ok"})


@app.post("/run")
def run_job():
    """Accept JSON {url, market} from dashboard, start pipeline, return job_id."""
    data = request.get_json(force=True) or {}
    url = (data.get("url") or "").strip()
    market = (data.get("market") or "uk").strip()
    if not url:
        return jsonify({"error": "url required"}), 400

    job_id = str(uuid.uuid4())
    jobs[job_id] = {
        "status": "running",
        "url": url,
        "market": market,
        "output_path": None,
        "log": "",
        "log_lines": [],
        "error": None,
        "returncode": None,
        "started_at": time.time(),
    }
    cmd = [_python(), "run.py", "--url", url, "--market", market]
    thread = threading.Thread(target=_run_pipeline, args=(job_id, cmd), daemon=True)
    thread.start()
    return jsonify({"job_id": job_id})


@app.get("/stream/<job_id>")
def stream(job_id: str):
    """SSE stream of pipeline log lines for the dashboard."""
    if job_id not in jobs:
        abort(404)

    def generate():
        sent = 0
        last_ping = time.time()
        while True:
            job = jobs.get(job_id, {})
            lines = job.get("log_lines", [])
            while sent < len(lines):
                yield f"data: {lines[sent]}\n\n"
                sent += 1
                last_ping = time.time()
            status = job.get("status")
            if status in ("done", "error"):
                rc = job.get("returncode", 1 if status == "error" else 0)
                yield f"data: __done__:{rc}\n\n"
                return
            if time.time() - last_ping > 15:
                yield ": keepalive\n\n"
                last_ping = time.time()
            time.sleep(0.5)

    return Response(stream_with_context(generate()), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------------------------------------------------------------------------
# Submission doc routes — /protein-works/...
# ---------------------------------------------------------------------------

SUBMISSION_DIR = Path(__file__).parent

@app.get("/protein-works")
def submission():
    """Serve the interview submission document."""
    p = SUBMISSION_DIR / "submission.html"
    if not p.exists():
        abort(404)
    return send_file(p.resolve(), mimetype="text/html")


@app.get("/protein-works/observations")
def submission_observations():
    """Serve the website observations page linked from the submission."""
    p = SUBMISSION_DIR / "observations.html"
    if not p.exists():
        abort(404)
    return send_file(p.resolve(), mimetype="text/html")


@app.get("/protein-works/example-reports/<filename>")
def submission_example_report(filename: str):
    """Serve example report files linked from the submission."""
    safe_name = os.path.basename(filename)
    if not safe_name.endswith(".html"):
        abort(400)
    p = SUBMISSION_DIR / "example-reports" / safe_name
    if not p.exists():
        abort(404)
    return send_file(p.resolve(), mimetype="text/html")

# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
