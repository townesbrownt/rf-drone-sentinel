"""The PC health guard must fail safe: these fake the GPU sensor and check what happens to a real process tree."""

import sys
import time
from pathlib import Path

import psutil
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import health  # noqa: E402

# a parent that keeps spawning short-lived children, so processes exit while the guard walks the tree
CHURN = "import subprocess, sys, time\nt = time.time()\nwhile time.time() - t < {s}: subprocess.run([sys.executable, '-c', ''])"


@pytest.fixture
def sensor(monkeypatch):
    def fake(temps):
        it = iter(temps)
        last = temps[-1]
        monkeypatch.setattr(health, "SAMPLE_S", 0.05)
        monkeypatch.setattr(health, "gpu", lambda: None if (t := next(it, last)) is None else (t, 0.0, 0.0, 0.0))
    return fake


def job(s):
    return [sys.executable, "-c", CHURN.format(s=s)]


def test_pauses_when_hot_and_stays_paused_while_the_sensor_drops_out(sensor, monkeypatch):
    sensor([40, 85, None, None, 85, 60])
    calls, each = [], health.each
    monkeypatch.setattr(health, "each", lambda p, a: (calls.append(a), each(p, a)))
    code, stopped, paused_s, _ = health.run(job(1))
    assert (code, stopped, calls) == (0, "", ["suspend", "resume"])
    assert paused_s >= 4 * 0.05


@pytest.mark.parametrize("temps, reason", [([40, None], "sensor"), ([40, 85], "cool")])
def test_stops_the_whole_tree_when_it_cannot_be_kept_safe(sensor, monkeypatch, temps, reason):
    sensor(temps)
    monkeypatch.setattr(health, "MAX_PAUSE_S", 0.5)
    t0 = time.time()
    _, stopped, _, _ = health.run(job(60))
    assert reason in stopped and time.time() - t0 < 30
    assert not psutil.Process().children(recursive=True)


def test_resource_limits_still_apply_during_a_pause(sensor, monkeypatch):
    sensor([40, 85])
    ram = iter([10, 10, 10])
    monkeypatch.setattr(health.psutil, "virtual_memory", lambda: type("M", (), dict(percent=next(ram, 99))))
    assert "RAM" in health.run(job(60))[1]
