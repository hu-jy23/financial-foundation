"""End-to-end automated verification for workspaces/showcase/."""
from __future__ import annotations

import json
import pathlib
import re
import subprocess
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import data_service
import export_static
import server

SHOWCASE_DIR = pathlib.Path(__file__).resolve().parent
STATIC_DIR = SHOWCASE_DIR / "static"


def test_static_hygiene() -> None:
    css = (STATIC_DIR / "style.css").read_text(encoding="utf-8")
    # Strip :root and [data-w3d-skin=...] blocks before checking for raw hex
    stripped = re.sub(r"(?::root|\[data-w3d-skin=[^\]]+\])\s*\{[^}]*\}", "", css, flags=re.S)
    raw_hex_css = re.findall(r"#[0-9a-fA-F]{3,8}\b", stripped)
    assert not raw_hex_css, f"Hardcoded hex in style.css outside variable blocks: {raw_hex_css}"

    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    emojis = re.findall(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", html + css)
    assert not emojis, f"Emoji found in UI: {emojis[:5]}"

    for js_file in ("world3d.js", "app.js"):
        p = subprocess.run(["node", "--check", str(STATIC_DIR / js_file)], capture_output=True, text=True)
        assert p.returncode == 0, f"JS syntax error in {js_file}: {p.stderr}"
    print("[PASS] Static hygiene: 0 hardcoded hex, 0 emoji, JS syntax clean (world3d.js & app.js)")


def test_edge_explanation() -> None:
    gb = data_service.load_graph_bundle()
    nodes = gb["graph"]["nodes"]
    name_to_id = {n["name"]: n["id"] for n in nodes}
    assert "黄金" in name_to_id and "后量子加密" in name_to_id
    u, v = sorted((name_to_id["黄金"], name_to_id["后量子加密"]))
    why = gb["graph"]["edgeWhy"].get(f"{u}-{v}", "")
    assert why and ("比特币" in why or "黄金" in why), f"Missing edge explanation: {why!r}"
    print(f"[PASS] Real graph loaded: {gb['stats']['nodes']} nodes, {gb['stats']['edges']} edges; sample edgeWhy={why[:70]}...")


def test_http_endpoints() -> None:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.ShowcaseHandler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        for route in ("/", "/style.css", "/world3d.js", "/app.js", "/vendor/three.min.js"):
            with urllib.request.urlopen(base + route, timeout=5) as r:
                assert r.status == 200 and len(r.read()) > 100, f"Failed route {route}"

        with urllib.request.urlopen(base + "/api/bootstrap", timeout=15) as r:
            boot = json.loads(r.read().decode("utf-8"))
            assert boot["stats"]["nodes"] >= 300
            assert boot["stats"]["totalExps"] >= 150
            assert len(boot["eval"]["live"]["events"]) >= 50
            first_ev = boot["eval"]["live"]["events"][0]["event_id"]

        with urllib.request.urlopen(f"{base}/api/race/{first_ev}", timeout=10) as r:
            race = json.loads(r.read().decode("utf-8"))
            assert race["event_id"] == first_ev and len(race["runs"]) >= 1
            g2_run = next((x["run_id"] for x in race["runs"] if x.get("mode") == "G2"), race["runs"][0]["run_id"])

        with urllib.request.urlopen(f"{base}/api/run/{first_ev}/{g2_run}", timeout=10) as r:
            prov = json.loads(r.read().decode("utf-8"))
            assert prov["run_id"] == g2_run

        with urllib.request.urlopen(base + "/api/ops", timeout=5) as r:
            ops = json.loads(r.read().decode("utf-8"))
            assert "heartbeat" in ops and ops["corpus_count"] > 0

        print(f"[PASS] HTTP API verified: /api/bootstrap, /api/race/{first_ev}, /api/run/.../{g2_run}, /api/ops")
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_static_export() -> None:
    out = export_static.export_static(max_races=25)
    assert out.is_file() and out.stat().st_size > 200_000
    assert (out.parent / "vendor" / "three.min.js").is_file()
    print(f"[PASS] Offline static export verified: {out} ({out.stat().st_size:,} bytes)")


if __name__ == "__main__":
    test_static_hygiene()
    test_edge_explanation()
    test_http_endpoints()
    test_static_export()
    print("ALL SHOWCASE TESTS PASSED!")
