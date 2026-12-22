"""Independently check the virtual transport against Python capture health and replay contracts."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from sentinel.capture import CaptureHealth

ROOT = Path(__file__).resolve().parents[1]


def test_virtual_receiver():
    if not shutil.which("node"):
        if os.environ.get("CI"):
            pytest.fail("node must be installed in CI", pytrace=False)
        pytest.skip("node not installed")
    result = subprocess.run(["node", "scripts/acceptance.mjs"], cwd=ROOT, capture_output=True,
                            check=True, text=True, timeout=30)
    report = json.loads(result.stdout)
    assert report["simulation"] and report["passed"]
    cases = {case["id"]: case for case in report["cases"]}
    assert {"start", "disconnect", "power", "gap", "range", "size", "clock", "delay", "timeout",
            "order", "lost", "overload", "reports", "soak"} <= cases.keys()
    for case in cases.values():
        assert case["passed"] and case["observed"] == case["expected"]
    assert cases["power"]["observed"][-3:] == ["Old session", "Checking", "Ready"]
    assert cases["timeout"]["observed"][-3:] == ["Stale", "Clock fault", "Clock fault"]
    for name in ("gap", "overload"):
        health = CaptureHealth()
        for n in range(3):
            i = np.ones(100, dtype=np.int16)
            if n == 2:
                if name == "gap":
                    i.fill(0)
                else:
                    i[0] = 2047
            health.push(i, np.zeros_like(i))
        assert cases[name]["capture"] == vars(health)
    assert report["soak"]["blocks"] == 360000
    assert report["soak"]["retained"] == 64
