"""Minimal local HTTP server for running PDP analysis from the dashboard."""

import json
import subprocess
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PORT = 5050
_jobs: dict[str, subprocess.Popen] = {}


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            self._json_response({"status": "ok"})
        elif self.path in ("/", "/dashboard"):
            self._serve_file(Path("output/dashboard.html"), "text/html; charset=utf-8")
        elif self.path.startswith("/output/"):
            fname = self.path[len("/output/"):]
            self._serve_file(Path("output") / fname, "text/html; charset=utf-8")
        elif self.path.startswith("/stream/"):
            self._stream_job(self.path[len("/stream/"):])
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        if self.path == "/run":
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length))
            url = body.get("url", "").strip()
            if not url:
                self.send_response(400)
                self.end_headers()
                return
            job_id = uuid.uuid4().hex[:8]
            _jobs[job_id] = subprocess.Popen(
                [sys.executable, "run.py", "--url", url],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self._json_response({"job_id": job_id})
        else:
            self.send_response(404)
            self.end_headers()

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def _serve_file(self, path: Path, ctype: str) -> None:
        """Serve a static file."""
        if not path.exists():
            self.send_response(404)
            self.end_headers()
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _stream_job(self, job_id: str) -> None:
        """Stream subprocess stdout as Server-Sent Events."""
        proc = _jobs.get(job_id)
        if not proc:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        try:
            for line in proc.stdout:
                self.wfile.write(f"data: {line.rstrip()}\n\n".encode())
                self.wfile.flush()
            proc.wait()
            self.wfile.write(f"data: __done__:{proc.returncode}\n\n".encode())
            self.wfile.flush()
        except BrokenPipeError:
            pass

    def _json_response(self, data: dict) -> None:
        """Send a JSON response."""
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_) -> None:
        pass  # suppress default request logging


def create_server() -> HTTPServer:
    """Create and return the local HTTP server on PORT (not yet started)."""
    return HTTPServer(("127.0.0.1", PORT), _Handler)
