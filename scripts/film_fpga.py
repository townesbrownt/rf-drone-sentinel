"""Film the FPGA design's own screen: simulate rtl/sentinel_top.sv on the demo scene and record its VGA output.

The scene is the one on the demo page. Every picture comes out of the simulated VGA port; the last one, taken after
the signal stops, must equal the Python model (sentinel.display_fx) pixel for pixel. Writes docs/img/fpga_screen.gif.
Needs Vivado's simulator (free licence):
    uv run python scripts/health.py -- uv run python scripts/film_fpga.py --vivado D:/AMDDesignTools/2026.2/Vivado
"""

import argparse
import json
import shutil
import subprocess
import time
from pathlib import Path

import numpy as np
from PIL import Image

from export_demo import SEED
from sentinel import display_fx as v
from sentinel.bench import scene_emitters
from sentinel.detect_fx import N_CH, alerts, bursts, cells, track
from sentinel.fixed import FxConfig, channelize_fx, quantize_input
from sentinel.sim import WIDEBAND, render

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "build/film"
CLOCKS = 800 * 525  # per picture, at one sample and one pixel per clock
FPS = 6


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vivado", required=True, type=Path)
    ap.add_argument("--ms", type=float, default=500, help="signal to play; must not end on a 64 us frame boundary")
    args = ap.parse_args()
    assert args.ms * 32000 % 2048 > 512, "the last frame would still be inside the channelizer"
    WORK.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT / "rtl/mem", WORK / "mem", dirs_exist_ok=True)

    iq, _ = render(scene_emitters(SEED, n_drones=2), args.ms / 1e3, seed=SEED, **WIDEBAND)
    cfg = FxConfig()
    i, q = quantize_input(iq, cfg)
    words = ((q & 0xFFF) << 12) | (i & 0xFFF)
    np.stack([words >> 16, words >> 8 & 255, words & 255], -1).astype(np.uint8).tofile(WORK / "samples.bin")

    rtl = sorted((ROOT / "rtl").glob("*.sv"), key=lambda p: (not p.name.endswith("_pkg.sv"), p.name))
    run = lambda tool, *a: subprocess.run(  # noqa: E731
        [str(args.vivado / "bin" / f"{tool}.bat"), *map(str, a)], cwd=WORK, check=True, capture_output=True, text=True).stdout
    run("xvlog", "-sv", *rtl, ROOT / "tb/film_tb.sv")
    run("xelab", "film_tb", "-s", "film", "-timescale", "1ns/1ps", "-O3", "-debug", "off")
    t0 = time.time()
    log = run("xsim", "film", "-R")
    assert "FILM DONE" in log, log[-2000:]
    print(f"simulated {len(i) / 1e6:.1f} M samples in {time.time() - t0:.0f} s, {log.count('ALERT')} alerts")

    lines = [x for x in (WORK / "film.txt").read_text().split("\n") if len(x) == 3 * v.W]
    frames = [np.array([[int(x[k : k + 3], 16) for k in range(0, len(x), 3)] for x in lines[n : n + v.H]])
              for n in range(0, len(lines) - v.H + 1, v.H)]

    p, f, grow, seed = cells(*channelize_fx(i, q, cfg))
    bs = track(bursts(p, f, grow, seed)[0])
    al = alerts(bs)
    want = v.picture(v.levels(p, f), bs, bool(al) and len(p) - al[-1] <= v.HOLD)
    bad = int((frames[-1] != want).sum())
    assert not bad, f"{bad} pixels of the final picture differ from the model"
    print(f"{len(frames)} pictures recorded; the final one matches the model in all {want.size} pixels")

    shown = frames[: len(i) // CLOCKS + 1]
    rgb = [Image.fromarray((np.stack([x >> 8, x >> 4 & 15, x & 15], -1) * 17).astype(np.uint8)) for x in shown]
    pal = Image.fromarray(np.concatenate([np.array(r) for r in rgb[:: max(1, len(rgb) // 4)]])).quantize(64, dither=0)
    rgb = [r.quantize(palette=pal, dither=0) for r in rgb]
    out = ROOT / "docs/img/fpga_screen.gif"
    rgb[0].save(out, save_all=True, append_images=rgb[1:], duration=[1000 // FPS] * (len(rgb) - 1) + [2500], loop=0, optimize=True)
    rgb[-1].convert("RGB").save(WORK / "last.png")
    print(f"{out}: {out.stat().st_size / 1e6:.1f} MB")
    (ROOT / "results/film.json").write_text(json.dumps(dict(
        scene_seed=SEED, signal_ms=args.ms, playback_slowdown=32e6 / (CLOCKS * FPS), pictures=len(frames), final_picture_pixels_checked=int(want.size),
        final_picture_mismatches=bad, alerts=len(al), first_alert_ms=al[0] * 8 * N_CH / 32e3 if al else None), indent=1) + "\n", newline="\n")


if __name__ == "__main__":
    main()
