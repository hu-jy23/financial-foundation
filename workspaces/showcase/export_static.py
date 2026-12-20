"""Export a completely self-contained offline static bundle to workspaces/showcase/dist/.

Double-click dist/index.html at defense time with ZERO server and ZERO internet!
"""
from __future__ import annotations

import json
import pathlib
import shutil

import data_service

SHOWCASE_DIR = pathlib.Path(__file__).resolve().parent
STATIC_DIR = SHOWCASE_DIR / "static"
VENDOR_DIR = SHOWCASE_DIR / "vendor"
DIST_DIR = SHOWCASE_DIR / "dist"


def export_static(max_races: int = 25) -> pathlib.Path:
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    (DIST_DIR / "vendor").mkdir(parents=True, exist_ok=True)

    shutil.copy2(VENDOR_DIR / "three.min.js", DIST_DIR / "vendor" / "three.min.js")
    shutil.copy2(STATIC_DIR / "style.css", DIST_DIR / "style.css")
    shutil.copy2(STATIC_DIR / "world3d.js", DIST_DIR / "world3d.js")
    shutil.copy2(STATIC_DIR / "app.js", DIST_DIR / "app.js")

    boot = data_service.build_bootstrap_payload()
    races_map = {}
    # Embed latest live races + all replay races for instant offline browsing
    cand_ids = [e["event_id"] for e in (boot["eval"]["live"]["events"] or [])[:max_races]]
    cand_ids += [e["event_id"] for e in (boot["eval"]["replay"]["events"] or [])]
    for eid in dict.fromkeys(cand_ids):
        detail = data_service.load_race_detail(eid)
        if detail:
            races_map[eid] = detail

    inline_script = (
        "<script>"
        "window.__STATIC_BOOTSTRAP__=" + json.dumps(boot, ensure_ascii=False, separators=(",", ":")) + ";"
        "window.__STATIC_RACES__=" + json.dumps(races_map, ensure_ascii=False, separators=(",", ":")) + ";"
        "</script>"
    )
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    html = html.replace("<!-- __STATIC_DATA_SLOT__ -->", inline_script)
    html = html.replace('src="/vendor/three.min.js" onerror="this.onerror=null;this.src=\'vendor/three.min.js\'"', 'src="vendor/three.min.js"')
    out_index = DIST_DIR / "index.html"
    out_index.write_text(html, encoding="utf-8")
    print(f"Exported offline bundle: {out_index} ({len(html):,} bytes, embedded {len(races_map)} races)")
    return out_index


if __name__ == "__main__":
    export_static()
