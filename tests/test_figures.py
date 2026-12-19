"""The README figures redraw from the stored results alone (scripts/make_figures.py), without touching them."""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import figures  # noqa: E402


def test_figures_redraw_from_results(tmp_path):
    files = {n: ROOT / "results" / f"{n}.json" for n in ("detection_metrics", "bitwidth", "classification_metrics")}
    before = {n: hashlib.sha256(p.read_bytes()).hexdigest() for n, p in files.items()}
    load = lambda n: json.loads(files[n].read_text())  # noqa: E731
    figures.pd_vs_snr(load("detection_metrics"), tmp_path / "pd.png")
    figures.bitwidth(load("bitwidth"), tmp_path / "bw.png")
    cls = load("classification_metrics")
    figures.confusion(cls["gbm"]["confusion"], cls["classes"], cls["test_scenes"], tmp_path / "cm.png")
    for name in ("pd.png", "bw.png", "cm.png"):
        assert (tmp_path / name).stat().st_size > 10_000
    assert before == {n: hashlib.sha256(p.read_bytes()).hexdigest() for n, p in files.items()}
