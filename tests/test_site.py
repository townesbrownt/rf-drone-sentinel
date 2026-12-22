"""The demo pages stay one site: one stylesheet, one frame, one palette, and numbers that match the stored results."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
sys.path.insert(0, str(ROOT / "scripts"))

import pack_site  # noqa: E402
import theme  # noqa: E402

PAGES = sorted(DOCS.glob("*.html"))
CSS = (DOCS / "sentinel.css").read_text(encoding="utf-8")


def frame(html):
    """The parts every page must share: header (without the current-page mark) and footer."""
    header = re.search(r'<header class="topline">.*?</header>', html, re.S)[0].replace(' aria-current="page"', "")
    return header, re.search(r"<footer>.*?</footer>", html, re.S)[0]


def test_pages_share_one_frame_and_stylesheet():
    texts = {p.name: p.read_text(encoding="utf-8") for p in PAGES}
    assert len(texts) == 5 and len({frame(t) for t in texts.values()}) == 1
    for name, html in texts.items():
        assert re.findall(r'rel="stylesheet" href="([^"]+)"', html) == ["sentinel.css"] and "<style" not in html, name
        assert re.findall(r'<a href="([^"]+)" aria-current="page"', html) == [name]
        assert html.count("<h1>") == 1 and html.count("<script") == 1, name


def test_local_links_resolve():
    for page in PAGES:
        html = page.read_text(encoding="utf-8")
        for target in re.findall(r'(?:href|src)="(?!https?:|#)([^"#?]+)', html):
            assert (DOCS / target).is_file(), f"{page.name} -> {target}"
    for target in re.findall(r"url\(([^)]+)\)", CSS):
        assert (DOCS / target).is_file(), target


def test_one_palette():
    """The pages, the README figures and the social clip use the same screen colours."""
    tokens = dict(re.findall(r"--([\w-]+):(#[0-9A-Fa-f]{6})", CSS))
    video = dict(re.findall(r'(\w+): "(#[0-9A-Fa-f]{6})"', (ROOT / "video/src/theme.ts").read_text(encoding="utf-8")))
    page = {k: tokens[k if k in ("drone", "teal") else f"screen-{k}"] for k in theme.SCREEN}
    assert page == theme.SCREEN == video
    assert (tokens["link-1"], tokens["link-2"]) == (theme.SCENE_KINDS["elrs_tx"][0], theme.SCENE_KINDS["ami"][0])
    for script in (DOCS / "app").glob("*.js"):  # drawings read the stylesheet instead of naming colours
        assert not re.findall(r"#[0-9A-Fa-f]{6}\b", script.read_text(encoding="utf-8")), script.name


def test_front_page_numbers_match_results():
    html = (DOCS / "index.html").read_text(encoding="utf-8")
    shown = dict(re.findall(r'data-result="([^"]+)">([^<]+)<', html))
    r = json.loads((ROOT / "results/detector_metrics.json").read_text())["field"]["fpga"]
    chip = next(d for d in json.loads((ROOT / "results/synth.json").read_text())
                if d["top"] == "sentinel_top" and d["part"].startswith("xc7a35t"))
    assert shown == {
        "detector false alerts": str(r["false_alert_episodes"]), "detector seconds": f"{r['drone_free_seconds']:.0f}",
        "detector rate": str(-int(-r["false_alerts_per_hour_95ub"] // 1)),
        "detector scenes": f"{r['drone_scenes_alerted']} of {r['drone_scenes']}",
        "detector delay": f"{r['ttfd_ms_median']:.0f}", "synth luts": f"{100 * chip['luts'] / chip['luts_available']:.0f}%"}


def test_stored_explanations_match_the_tracker():
    import export_demo

    stored = json.loads((DOCS / "demo/scene.json").read_text())
    assert json.loads(json.dumps(export_demo.explain(json.loads(json.dumps(stored))))) == stored


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_packet_clock_counts_the_detectors_evidence():
    subprocess.run(["node", str(ROOT / "tests/site.mjs")], check=True)


def test_offline_copy_needs_nothing_else(tmp_path):
    out = pack_site.main(tmp_path / "offline")
    for page in PAGES:
        html = (out / page.name).read_text(encoding="utf-8")
        assert "import.meta.url" not in html and 'from "./' not in html and 'src="app/' not in html, page.name
