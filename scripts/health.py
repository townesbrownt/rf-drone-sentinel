"""Run a command while watching the PC's health; pause or stop it before anything is pushed too hard.

Standing rule for this repo: wrap every heavy run (results scripts, GPU work, benchmarks, Vivado) in this.

    uv run python scripts/health.py -- uv run python scripts/run_classification.py

It samples CPU load, RAM, free space on every drive the job uses and, with an NVIDIA GPU, its temperature,
power, load and memory (about twice a second). Limits:
  - GPU at GPU_PAUSE_C: the whole process tree is paused until the GPU cools to GPU_RESUME_C.
  - RAM, disk or GPU memory over its limit, a pause longer than MAX_PAUSE_S, or a GPU sensor that stops
    answering: the job is stopped. These checks keep running during a pause.
If this watcher itself is interrupted or fails, the job is stopped too: it never runs unwatched.
It refuses to start if Windows reports one of the drives as not Healthy. Sampled peaks are printed and
appended to build/health/log.csv (gitignored: it describes this PC, not the project).

shortcut: CPU temperature is not exposed by Windows without a vendor sensor driver; CPU load is watched
instead, and result scripts use at most 8 worker processes on this 16-thread CPU.
"""

import csv
import datetime
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil

GPU_PAUSE_C, GPU_RESUME_C = 80, 70  # RTX 40 cards slow themselves near 90 C; stay well below
GPU_MEM_STOP_PCT, RAM_STOP_PCT, DISK_STOP_GB = 90, 90, 5
SAMPLE_S, MAX_PAUSE_S, MAX_SENSOR_MISSES = 0.5, 600, 5
GPU_FIELDS = ("temperature.gpu", "power.draw", "utilization.gpu", "memory.used", "memory.total")


def gpu():
    """(temp C, power W, load %, memory %) of GPU 0, or None if its temperature cannot be read.
    Other fields a card does not report ([N/A]) count as 0."""
    try:
        out = subprocess.run(["nvidia-smi", f"--query-gpu={','.join(GPU_FIELDS)}", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None

    def num(v):
        try:
            return float(v)
        except ValueError:
            return None

    v = [num(f) for f in out.split("\n")[0].split(",")]
    if len(v) != len(GPU_FIELDS) or v[0] is None:
        return None
    t, power, load, used, total = (f or 0.0 for f in v)
    return t, power, load, 100 * used / total if total else 0.0


def drives(cmd):
    """Roots of every drive the job touches: repo, temp files, system/pagefile and the tool itself."""
    tool = shutil.which(cmd[0]) or "."
    return sorted({Path(p).resolve().anchor for p in (".", tempfile.gettempdir(), os.environ.get("SystemDrive", "") + os.sep, tool)})


def drive_health(root):
    """Windows' verdict on the physical disk behind a drive root, or "" when it cannot be checked."""
    if os.name != "nt":
        return ""
    return subprocess.run(["powershell", "-NoProfile", "-Command",
                           f"(Get-Partition -DriveLetter {root[0]} | Get-Disk | Get-PhysicalDisk).HealthStatus"],
                          capture_output=True, text=True, timeout=30).stdout.strip()


def each(proc, action):
    """Apply suspend/resume/kill to the process tree; processes may exit or appear while we walk it."""
    done = set()
    while True:
        try:
            new = [p for p in (proc, *proc.children(recursive=True)) if p.pid not in done]
        except psutil.NoSuchProcess:
            return
        if not new:
            return
        for p in new:
            done.add(p.pid)
            try:
                getattr(p, action)()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass


def kill(proc):
    """Suspend first so nothing new is spawned, and list the children before their parent disappears."""
    each(proc, "suspend")
    try:
        procs = [*proc.children(recursive=True), proc]
    except psutil.NoSuchProcess:
        return
    for p in procs:
        try:
            p.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass


def run(cmd):
    """Run cmd under watch. Returns (exit code, reason it was stopped or "", seconds paused, sampled peaks)."""
    roots, has_gpu = drives(cmd), gpu() is not None
    psutil.cpu_percent()  # prime the CPU counter
    peak = dict(cpu_pct=0.0, ram_pct=0.0, disk_free_gb=float("inf"), gpu_c=0.0, gpu_w=0.0, gpu_load_pct=0.0, gpu_mem_pct=0.0)
    paused_s, pause_t0, misses, stopped = 0.0, None, 0, ""
    proc = psutil.Popen(cmd)
    try:
        while proc.poll() is None and not stopped:
            time.sleep(SAMPLE_S)
            ram, free = psutil.virtual_memory().percent, min(shutil.disk_usage(r).free for r in roots) / 1e9
            g = gpu() if has_gpu else None
            misses = misses + 1 if has_gpu and g is None else 0
            peak.update(cpu_pct=max(peak["cpu_pct"], psutil.cpu_percent()), ram_pct=max(peak["ram_pct"], ram),
                        disk_free_gb=min(peak["disk_free_gb"], free))
            for k, v in zip(("gpu_c", "gpu_w", "gpu_load_pct", "gpu_mem_pct"), g or ()):
                peak[k] = max(peak[k], v)
            if ram > RAM_STOP_PCT:
                stopped = f"RAM at {ram:.0f}%"
            elif free < DISK_STOP_GB:
                stopped = f"only {free:.1f} GB free on one of {', '.join(roots)}"
            elif g and g[3] > GPU_MEM_STOP_PCT:
                stopped = f"GPU memory at {g[3]:.0f}%"
            elif misses >= MAX_SENSOR_MISSES:
                stopped = "GPU sensor stopped answering"
            elif pause_t0 is not None and time.time() - pause_t0 > MAX_PAUSE_S:
                stopped = f"GPU did not cool to {GPU_RESUME_C} C in {MAX_PAUSE_S:.0f} s"
            elif g and pause_t0 is None and g[0] >= GPU_PAUSE_C:
                print(f"health: GPU at {g[0]:.0f} C, pausing until {GPU_RESUME_C} C", file=sys.stderr)
                pause_t0 = time.time()
                each(proc, "suspend")
            elif g and pause_t0 is not None and g[0] <= GPU_RESUME_C:  # a missed reading keeps the pause
                each(proc, "resume")
                paused_s, pause_t0 = paused_s + time.time() - pause_t0, None
    finally:  # limit hit, Ctrl-C or a bug here: never leave the job running (or frozen) unwatched
        if proc.poll() is None:
            kill(proc)
    if pause_t0 is not None:
        paused_s += time.time() - pause_t0
    return proc.wait(), stopped, paused_s, peak


def main():
    cmd = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if not cmd:
        sys.exit(__doc__)
    for root in drives(cmd):
        status = drive_health(root)
        if status not in ("", "Healthy"):
            sys.exit(f"health: Windows reports drive {root} as {status}; not starting")
        if not status:
            print(f"health: could not read the health status of drive {root}", file=sys.stderr)
    t0 = time.time()
    code, stopped, paused_s, peak = run(cmd)
    took = time.time() - t0
    print(f"health: {took:.0f} s (paused {paused_s:.0f} s), sampled peaks: CPU {peak['cpu_pct']:.0f}%, RAM {peak['ram_pct']:.0f}%, "
          f"least disk free {peak['disk_free_gb']:.0f} GB, GPU {peak['gpu_c']:.0f} C / {peak['gpu_w']:.0f} W / "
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
