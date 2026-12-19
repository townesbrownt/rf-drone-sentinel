"""Redraw the README figures from the stored results, without re-running any experiment (seconds, no heavy load).

Usage: uv run python scripts/make_figures.py
"""

import json

import figures


def main():
    load = lambda name: json.load(open(f"results/{name}.json"))
    figures.pd_vs_snr(load("detection_metrics"))
    figures.bitwidth(load("bitwidth"))
    cls = load("classification_metrics")
    figures.confusion(cls["gbm"]["confusion"], cls["classes"], cls["test_scenes"])
    print("wrote docs/img/pd_vs_snr.png, docs/img/bitwidth.png, docs/img/confusion.png")


if __name__ == "__main__":
    main()
