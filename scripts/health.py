"""Run a command while watching the PC's health; pause or stop it before anything is pushed too hard.

Standing rule for this repo: wrap every heavy run (results scripts, GPU work, benchmarks, Vivado) in this.

    uv run python scripts/health.py -- uv run python scripts/run_classification.py

Every 2 s it samples CPU load, RAM, free disk space and, if an NVIDIA GPU is present, GPU temperature,
power, load and memory. Limits:
  - GPU at or above GPU_PAUSE_C: the command is paused until the GPU cools to GPU_RESUME_C.
  - RAM above RAM_STOP_PCT, free disk below DISK_STOP_GB, or GPU memory above GPU_MEM_STOP_PCT: the
    command is stopped (it would otherwise swap, fill the disk or fail on the GPU).
Before starting it checks the drive's health status (Windows) and refuses to run on a drive Windows
does not report as Healthy. Peaks are printed at the end and appended to build/health/log.csv
(gitignored: it describes this PC, not the project).

shortcut: CPU temperature is not exposed by Windows without a vendor sensor driver; CPU load is
watched instead, and result scripts use at most 8 worker processes on this 16-thread CPU.
"""

import csv
import datetime
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import psutil

GPU_PAUSE_C, GPU_RESUME_C = 80, 70  # RTX 40 cards slow themselves near 90 C; stay well below
GPU_MEM_STOP_PCT, RAM_STOP_PCT, DISK_STOP_GB = 90, 90, 5
SAMPLE_S = 2.0


def gpu():
    """(temp C, power W, load %, memory %) of GPU 0, or None without an NVIDIA GPU."""
    if not shutil.which("nvidia-smi"):
        return None
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=temperature.gpu,power.draw,utilization.gpu,memory.used,memory.total",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10).stdout
        t, p, u, mu, mt = (float(v) for v in out.split("\n")[0].split(","))
        return t, p, u, 100 * mu / mt
    except (ValueError, subprocess.SubprocessError):
        return None


def drive_healthy(path):
    """Windows' own health verdict for the physical disk holding path (True when it cannot be checked)."""
    if os.name != "nt":
        return True
    letter = Path(path).resolve().drive.rstrip(":")
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          f"(Get-Partition -DriveLetter {letter} | Get-Disk | Get-PhysicalDisk).HealthStatus"],
                         capture_output=True, text=True, timeout=30).stdout.strip()
    return out in ("", "Healthy")


def tree(proc):
    try:
        return [proc, *proc.children(recursive=True)]
    except psutil.NoSuchProcess:
        return []


def main():
    cmd = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if not cmd:
        sys.exit(__doc__)
    if not drive_healthy("."):
        sys.exit("health: Windows does not report this drive as Healthy; not starting")
    psutil.cpu_percent()  # prime the CPU counter
    proc = psutil.Popen(cmd)
    peak = dict(cpu_pct=0.0, ram_pct=0.0, disk_free_gb=float("inf"), gpu_c=0.0, gpu_w=0.0, gpu_load_pct=0.0, gpu_mem_pct=0.0)
    paused_s, stopped, t0 = 0.0, "", time.time()
    while proc.poll() is None:
        time.sleep(SAMPLE_S)
        ram, disk, g = psutil.virtual_memory().percent, shutil.disk_usage(".").free / 1e9, gpu()
        peak.update(cpu_pct=max(peak["cpu_pct"], psutil.cpu_percent()), ram_pct=max(peak["ram_pct"], ram),
                    disk_free_gb=min(peak["disk_free_gb"], disk))
        if g:
            for k, v in zip(("gpu_c", "gpu_w", "gpu_load_pct", "gpu_mem_pct"), g):
                peak[k] = max(peak[k], v)
        if ram > RAM_STOP_PCT or disk < DISK_STOP_GB or (g and g[3] > GPU_MEM_STOP_PCT):
            stopped = f"RAM {ram:.0f}%, disk free {disk:.1f} GB, GPU memory {g[3] if g else 0:.0f}%"
            for p in reversed(tree(proc)):
                p.kill()
            break
        if g and g[0] >= GPU_PAUSE_C:  # let it cool instead of running hot
            print(f"health: GPU at {g[0]:.0f} C, pausing until {GPU_RESUME_C} C", file=sys.stderr)
            procs = tree(proc)
            for p in procs:
                p.suspend()
            t_pause = time.time()
            while (g := gpu()) and g[0] > GPU_RESUME_C:
                time.sleep(SAMPLE_S)
            for p in procs:
                p.resume()
            paused_s += time.time() - t_pause
    code = proc.wait()
    took = time.time() - t0
    print(f"health: {took:.0f} s (paused {paused_s:.0f} s), peaks: CPU {peak['cpu_pct']:.0f}%, RAM {peak['ram_pct']:.0f}%, "
          f"disk free {peak['disk_free_gb']:.0f} GB, GPU {peak['gpu_c']:.0f} C / {peak['gpu_w']:.0f} W / "
          f"{peak['gpu_load_pct']:.0f}% load / {peak['gpu_mem_pct']:.0f}% memory" + (f"; STOPPED: {stopped}" if stopped else ""),
          file=sys.stderr)
    log = Path("build/health/log.csv")
    log.parent.mkdir(parents=True, exist_ok=True)
    new = not log.exists()
    with log.open("a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time", "command", "seconds", "paused_s", *peak, "stopped"])
        w.writerow([datetime.datetime.now().isoformat(timespec="seconds"), " ".join(cmd), round(took), round(paused_s),
                    *(round(v, 1) for v in peak.values()), stopped])
    sys.exit(1 if stopped else code)


if __name__ == "__main__":
    main()
