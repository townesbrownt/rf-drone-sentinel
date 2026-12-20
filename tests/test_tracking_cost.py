"""Protect the table and matching semantics independently of wall-clock speed."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from sentinel import detect_fx as d

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("score_module", ROOT / "scripts/run_detector.py")
scoring = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scoring)


def test_hit_table_is_the_rom_and_independent():
    expected = [int(x, 16) for x in (ROOT / "rtl/mem/min_hits.hex").read_text().split()]
    table = d.min_hits()
    assert len(expected) == 4096 and not any(expected[table.size:])
    expected = expected[:table.size]
    np.testing.assert_array_equal(table.ravel(), expected)
    assert np.all(np.diff(table, axis=1) >= 0)  # required for the early exit in track
    table[:] = -1
    np.testing.assert_array_equal(d.min_hits().ravel(), expected)


def test_match_preserves_duplicates_boundaries_and_order():
    def packet(t, n, f):
        return SimpleNamespace(start_s=t, stop_s=t + n, freq_hz=f, bw_hz=2)

    rng = np.random.default_rng(12704)
    items = [packet(*map(int, row)) for row in rng.integers([0, 0, 0], [30, 8, 9], (200, 3))]
    for dets, labels in [(items, []), ([], items), (items[:86], items[66:]), (items[:1], items[:1] * 2)]:
        ok, hit = scoring.match_calls(dets, labels)
        assert ok == [any(scoring.same_burst(b, p) for p in labels) for b in dets]
        assert hit == [any(scoring.same_burst(b, p) for b in dets) for p in labels]
    assert scoring.first_correct_alert([4.5 * d.FRAME_S], [0]) is None
    assert scoring.first_correct_alert([8, 2, 1], [1, 2.00001]) == 2
    assert scoring.first_correct_alert([0], []) is None
