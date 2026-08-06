import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

import requests

from common.config import load_json


HTML = """<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>Smart Rehabilitation Dashboard</title>
  <style>
    body { font-family: Arial, sans-serif; margin: 32px; color: #142033; }
    h1 { color: #0b2545; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 16px; }
    .card { border: 1px solid #d5dce5; border-radius: 8px; padding: 16px; background: #f8fafc; }
    .topic { color: #2e74b5; font-weight: 600; }
    pre { white-space: pre-wrap; }
  </style>
</head>
<body>
  <h1>Smart Rehabilitation Dashboard</h1>
  <p>Latest processed summaries and notifications exposed through REST.</p>
  <div class="grid" id="cards"></div>
  <script>
    fetch('/api/latest').then(r => r.json()).then(data => {
      const root = document.getElementById('cards');
      Object.entries(data.data || {}).forEach(([topic, row]) => {
        const card = document.createElement('div');
        card.className = 'card';
        card.innerHTML = `<div class="topic">${topic}</div><pre>${JSON.stringify(row.payload, null, 2)}</pre>`;
        root.appendChild(card);
      });
    });
  </script>
</body>
</html>"""


def make_handler(config):
    adapter_url = config["adapter_url"].rstrip("/")

    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, payload, code=200):
            data = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == "/":
                data = HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif parsed.path == "/api/latest":
                self.proxy("/latest")
            elif parsed.path == "/api/series":
                self.proxy("/series?" + parsed.query)
            elif parsed.path == "/health":
                self._send_json({"status": "ok"})
            else:
                self._send_json({"status": "fail", "errorType": "not found"}, 404)

        def proxy(self, suffix):
            try:
                response = requests.get(adapter_url + suffix, timeout=5)
                response.raise_for_status()
                self._send_json(response.json())
            except requests.RequestException as exc:
                self._send_json({"status": "fail", "errorType": str(exc)}, 502)

        def log_message(self, fmt, *args):
            print(f"[dashboard] {fmt % args}")

    return Handler


def run(config_path: str):
    config = load_json(config_path)
    host = config.get("host", "0.0.0.0")
    port = int(config.get("port", 8093))
    server = ThreadingHTTPServer((host, port), make_handler(config))
    print(f"[dashboard] running at http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/dashboard.json")
    args = parser.parse_args()
    run(args.config)
