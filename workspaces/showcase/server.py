"""Zero-dependency local read-only HTTP server for the Dual-Layer Financial World Model Showcase.

Usage:
    python workspaces/showcase/server.py --port 8788
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import pathlib
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import data_service

SHOWCASE_DIR = pathlib.Path(__file__).resolve().parent
STATIC_DIR = SHOWCASE_DIR / "static"
VENDOR_DIR = SHOWCASE_DIR / "vendor"


class ShowcaseHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def _send_json(self, payload: object, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: pathlib.Path) -> None:
        if not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
            return
        ctype, _ = mimetypes.guess_type(str(path))
        if not ctype:
            ctype = "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        data = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(parsed.path)

        if path == "/api/bootstrap":
            self._send_json(data_service.build_bootstrap_payload())
            return

        if path == "/api/ops":
            self._send_json(data_service.load_ops_status())
            return

        if path.startswith("/api/race/"):
            event_id = path[len("/api/race/"):].strip("/")
            detail = data_service.load_race_detail(event_id)
            if not detail:
                self._send_json({"error": "race not found"}, status=404)
            else:
                self._send_json(detail)
            return

        if path.startswith("/api/run/"):
            parts = path[len("/api/run/"):].strip("/").split("/", 1)
            if len(parts) == 2:
                prov = data_service.load_run_provenance(parts[0], parts[1])
                if prov:
                    self._send_json(prov)
                    return
            self._send_json({"error": "run not found"}, status=404)
            return

        if path == "/api/rag":
            qs = urllib.parse.parse_qs(parsed.query)
            ids = [x for x in qs.get("id", []) if x]
            self._send_json(data_service.lookup_rag_docs(ids))
            return

        if path.startswith("/vendor/"):
            rel = path[len("/vendor/"):]
            target = (VENDOR_DIR / rel).resolve()
            if str(target).startswith(str(VENDOR_DIR.resolve())):
                self._send_file(target)
                return
            self.send_error(HTTPStatus.FORBIDDEN)
            return

        if path in ("/", "/index.html"):
            self._send_file(STATIC_DIR / "index.html")
            return

        rel = path.lstrip("/")
        target = (STATIC_DIR / rel).resolve()
        if str(target).startswith(str(STATIC_DIR.resolve())):
            self._send_file(target)
            return
        self.send_error(HTTPStatus.NOT_FOUND)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run unified showcase server (read-only)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8788)
    args = parser.parse_args()

    # Warm graph + layout cache on startup
    print("Loading Dual-Layer Financial World Model (read-only)...")
    boot = data_service.build_bootstrap_payload()
    st = boot["stats"]
    print(f"Ready: {st['nodes']} slow nodes, {st['edges']} edges, {st['totalExps']} expectations, {boot['eval']['live']['event_count']} live v2 races.")
    print(f"Showcase URL: http://{args.host}:{args.port}/")

    httpd = ThreadingHTTPServer((args.host, args.port), ShowcaseHandler)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
