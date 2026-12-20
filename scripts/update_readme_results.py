"""Regenerate the README results section from results/*.json, so README numbers never drift by hand.

Usage: uv run python scripts/update_readme_results.py
"""

import json
import math
import re


def row(label, fn):
    """One README table row: fn applied to each classifier's metrics."""
    ms = json.load(open("results/classification_metrics.json"))
    return f"| {label} | " + " | ".join(fn(ms[k]) for k in ("rules", "gbm", "gated", "tracked")) + " |\n"


def section():
    d = json.load(open("results/detection_metrics.json"))
    c = json.load(open("results/classification_metrics.json"))
    na = d["noise_only"]
    r, t = c["rules"], c["tracked"]
    pct = lambda v: f"{100 * v:.0f}%"  # noqa: E731
    pd = lambda m, snr: next(x["pd"] for x in d["pd_vs_snr"][m] if x["snr_db"] == snr)  # noqa: E731
    synth = json.load(open("results/synth.json"))
    rows = "".join(f"| {m} | {pd(m, -3):.2f} | {pd(m, 0):.2f} | {pd(m, 3):.2f} |\n" for m in d["pd_vs_snr"])
    return f"""## Results so far (milestone M2, floating point, simulated data)
All numbers come from `scripts/run_detection_metrics.py` and `scripts/run_classification.py` (fixed seeds), are stored in `results/`, and are copied here by `scripts/update_readme_results.py`. They describe synthetic scenes, not real captures.

**Burst detection** (256-channel PFB + CFAR, per labelled burst):

| ELRS mode | Pd at -3 dB | Pd at 0 dB | Pd at +3 dB |
|---|---|---|---|
{rows}
Noise only: {na['false_detections']} false bursts in {na['seconds']:.0f} s ({na['per_hour']:.0f}/h, 95% upper bound {na['per_hour_95ub']:.0f}/h).

![Pd vs SNR](docs/img/pd_vs_snr.png)

**Drone vs everything else** ({c['test_scenes']} test scenes of {c['scene_s']:g} s with 0-2 ELRS links among LoRaWAN, RFID, smart-meter and Z-Wave traffic, plus {c['free_scenes']} drone-free scenes). None of these scenes was used to design or tune anything:

| | Rules baseline | Gradient boosting | Boosting + clock gate | **Packet-clock tracker** |
|---|---|---|---|---|
{row(f"ELRS bursts recognised, 1 drone ({r['elrs_bursts_1_drone']} bursts)", lambda m: pct(m['burst_recall_1_drone']))}{row(f"ELRS bursts recognised, 2 drones at once ({r['elrs_bursts_2_drone']} bursts)", lambda m: pct(m['burst_recall_2_drone']))}{row('Detections called "drone" that really are', lambda m: f"{100 * m['detection_precision']:.1f}%")}{row("Drone scenes with a correct alert", lambda m: f"{m['drone_scenes_alerted']}/{m['drone_scenes']}")}{row("Median / max time to first correct alert", lambda m: f"{m['ttfd_ms_median']:.0f} / {m['ttfd_ms_max']:.0f} ms")}{row(f"**False alerts in {t['drone_free_seconds']:.0f} s drone-free**", lambda m: str(m['false_alert_episodes']))}
The tracker is the detector's decision stage. It needs no training: it tests whether a burst's start time lines up with earlier bursts on one of ExpressLRS's published packet clocks, and calls it a drone only if that would happen by chance less than once in 10,000 tests. Smart meters and LoRaWAN transmit at random times and fail it. Zero false alerts in {t['drone_free_seconds']:.0f} s means a rate below {math.ceil(t['false_alerts_per_hour_95ub'])} per hour with 95% confidence for this simulated traffic mix, not zero.

Limits: the simulated drones are generated from the same timing table the tracker uses, with no jitter or clock drift, so the recognition and alert-time figures are best case. The tracker only knows the six ExpressLRS packet formats in the simulator, and no simulated confuser sends 250-750 kHz wide packets of the right length on a matching clock. Real traffic has not been tested.

Per-class confusion for the learned model (per detection):

![Confusion matrix](docs/img/confusion.png)

{detector()}{screen()}{fixed_point()}"""


def detector():
    r = json.load(open("results/detector_metrics.json"))
    pct = lambda v: f"{100 * v:.0f}%"  # noqa: E731
    cols = [r[c][k] for c in ("clean", "field") for k in ("software", "fpga")]
    line = lambda label, fn: f"| {label} | " + " | ".join(fn(m) for m in cols) + " |\n"  # noqa: E731
    f, s = r["field"]["fpga"], r["field"]["software"]
    rows = (line("ELRS bursts recognised, 1 drone", lambda m: pct(m["burst_recall_1_drone"]))
            + line("ELRS bursts recognised, 2 drones at once", lambda m: pct(m["burst_recall_2_drone"]))
            + line('"Drone" calls that match a real drone packet', lambda m: f"{100 * m['precision']:.1f}%")
            + line("Drone scenes with a correct alert", lambda m: f"{m['drone_scenes_alerted']}/{m['drone_scenes']}")
            + line("Median / max time to first correct alert", lambda m: f"{m['ttfd_ms_median']:.0f} / {m['ttfd_ms_max']:.0f} ms")
            + line("False alerts / drone-free seconds", lambda m: f"{m['false_alert_episodes']} / {m['drone_free_seconds']:.0f}"))
    return f"""## FPGA detector: samples in, drone alert out
`rtl/drone_detector.sv` puts the whole receive chain on one chip: channelizer, power averaging, median CFAR, burst extraction, packet-clock tracker and link alert. It is bit-exact with the integer model `sentinel.detect_fx`, which is what the numbers below score (`scripts/run_detector.py`, {r['test_scenes']} new scenes of {r['scene_s']:g} s plus {r['free_scenes']} harsh drone-free scenes of {r['free_s']:g} s, none used for tuning).

"Harsh" adds clock error up to 50 ppm, packet jitter, 10% lost packets, Rician fading and multipath, other emitters up to 40 dB above the noise, and a LoRaWAN gateway that uses the same bandwidth and channel spacing as ExpressLRS. Sources and assumptions: [docs/verified-specs.md](docs/verified-specs.md), section 5.

| | Software, clean | **FPGA, clean** | Software, harsh | **FPGA, harsh** |
|---|---|---|---|---|
{rows}
With {f['false_alert_episodes']} false alerts in {f['drone_free_seconds']:.0f} s of harsh drone-free traffic, the FPGA detector's rate is below {math.ceil(f['false_alerts_per_hour_95ub'])} per hour with 95% confidence for this simulated mix. It is still simulation: no real captures have been tested.

"""


def screen():
    m = json.load(open("results/film.json"))
    s = next(r for r in json.load(open("results/synth.json")) if r["top"] == "sentinel_top")
    return f"""## The FPGA draws its own screen
![The FPGA's video output: a scrolling waterfall where drone bursts turn copper and the DRONE LINK lamp lights](docs/img/fpga_screen.gif)

*Pixels from the simulated VGA port of `rtl/sentinel_top.sv`, not a rendering of the results: the demo scene's first {m['signal_ms']:g} ms, about {m['playback_slowdown']:.0f} times slower than real time.*

`rtl/waterfall_vga.sv` turns the detector's own data into 640x480 VGA with no processor and no frame buffer. Cells covered by a drone burst switch from teal to copper once the tracker has decided, and the lamp stays lit for 250 ms after each alert. Each picture is computed as the beam moves; detector and screen together use {s['bram_tiles']:g} of the Artix-7's {s['bram_tiles_available']} block RAM tiles. The cocotb test compares full pictures with `sentinel.display_fx` pixel for pixel, and `scripts/film_fpga.py` checks the film's last picture the same way ({m['final_picture_mismatches']} of {m['final_picture_pixels_checked']:,} pixels differ). It has not been shown on a real monitor yet.

"""


def fixed_point():
    b = json.load(open("results/bitwidth.json"))
    c = b["chosen"]
    cfg = c["config"]
    pd = " / ".join(f"{r['pd_float']:.2f} vs {r['pd_fixed']:.2f} at {r['snr_db']:+d} dB" for r in c["pd"])
    return f"""## Fixed-point channelizer (milestone M3)
`sentinel.fixed` is the bit-exact integer model the FPGA must match: {cfg['b_in']}-bit ADC, {cfg['b_coef']}-bit coefficients, {cfg['b_fir']}-bit FIR output, {cfg['b_fft']}-bit radix-2 FFT with 1/2 scaling per stage, {cfg['b_tw']}-bit twiddles, convergent rounding and saturation at every stage. ADC full scale sits {cfg['headroom_db']:.0f} dB above the noise RMS. From `scripts/run_bitwidth_study.py`:

- SNR loss vs the float model: {c['loss_db_scene']:.3f} dB on a busy scene, {c['loss_db_near_far']:.3f} dB for a 0 dB drone transmitting next to one 60 dB above the noise (measured in the weak drone's cells).
- Per-burst Pd, float vs fixed: {pd}.

![Bit-width study](docs/img/bitwidth.png)

{rtl()}{speed()}"""


def rtl():
    synth = json.load(open("results/synth.json"))
    names = dict(pfb_channelizer="Channelizer", drone_detector="**Whole detector**",
                 sentinel_top="**Detector + VGA screen**")
    rows = "".join(
        f"| {names[r['top']]} | {r['name']} | {r['luts']:.0f} ({100 * r['luts'] / r['luts_available']:.1f}%) "
        f"| {r['registers']:.0f} | {r['dsps']:.0f} ({100 * r['dsps'] / r['dsps_available']:.0f}%) "
        f"| {r['bram_tiles']:g} | {1000 / r['period_ns']:.0f} MHz | {r['fmax_mhz']:.0f} MHz |\n"
        for r in synth)
    return f"""## RTL channelizer (milestone M4)
`rtl/pfb_channelizer.sv`: 256-branch polyphase FIR (history in block RAM) feeding a streaming radix-2 single-path delay-feedback FFT (8 stages) and a ping-pong bit-reversal buffer. AXI-Stream style: one complex 12-bit sample in per clock, one complex 18-bit channel sample out per clock with the channel index in `tuser` and `tlast` on channel 255. The cocotb tests in `tb/` compare every output word against `sentinel.fixed` (a busy ELRS + LoRaWAN scene with random input gaps, full-scale random input, and a reset in the middle of a block): bit-exact in Icarus; Verilator runs in CI.

Post-route, out-of-context results from `scripts/vivado_synth.tcl` (Vivado {synth[0]['vivado']}), collected by `scripts/collect_synth.py`:

| Design | Part | LUTs | Registers | DSPs | BRAM tiles | Target clock | Est. max clock |
|---|---|---|---|---|---|---|---|
{rows}
One sample per clock means every Artix-7 build covers the 32 MS/s wideband mode with about 3x margin.

"""


def speed():
    a, b = json.load(open("results/speed_baseline.json")), json.load(open("results/speed.json"))
    names = dict(render="Simulate scene", channelize="Float channelizer", detect="CFAR detection + burst extraction",
                 decide="Drone decision (before: hop features only; now: packet-clock tracker)", channelize_fx="Fixed-point (bit-exact) channelizer")
    a["decide"] = a["features"]  # the decision stage was features + model then; only the features were timed
    rows = "".join(f"| {n} | {a[k] * 1e3:.0f} ms | {b[k] * 1e3:.0f} ms | {a[k] / b[k]:.1f}x |\n" for k, n in names.items())
    return f"""## Speed
Per 0.5 s wideband scene (16 M samples at 32 MS/s), averaged over 3 benchmark scenes on a 16-thread desktop CPU, from `scripts/bench_speed.py` (`results/speed.json`; the "before" column is the same script run on commit 14edc5b, `results/speed_baseline.json`):

| Stage | Before | After | Speed-up |
|---|---|---|---|
{rows}{gpu(a, b)}The detection chain (channelizer + detection + drone decision) now processes {b['detect_chain_rtf']:.1f} s of 32 MS/s spectrum per second of compute (was {a['detect_chain_rtf']:.2f} s), so it keeps up with the live band in Python. The speed pass itself changed no results: the detection and classification metrics regenerate byte-identical, the fixed-point golden tests still pass, and the bit-width study's loss figures moved by less than 0.0002 dB (the float reference now uses a single-precision FFT, like the data).

"""


def gpu(a, b):
    if "gpu_detect" not in b:
        return "\n"
    before = a["channelize"] + a["detect"] + a["features"]
    cpu, gpu_t = b["channelize"] + b["detect"] + b["decide"], b["gpu_channelize"] + b["gpu_detect"] + b["decide"]
    return (f"| **Detection chain on CPU** | {before * 1e3:.0f} ms | {cpu * 1e3:.0f} ms | {before / cpu:.1f}x |\n"
            f"| **Detection chain on GPU** (RTX 4070 SUPER, copy to GPU included) | {before * 1e3:.0f} ms "
            f"| {gpu_t * 1e3:.0f} ms | {before / gpu_t:.0f}x |\n\n"
            f"On the GPU (optional: `uv sync --extra gpu`, then pass a CuPy array to `channelize`) the chain runs "
            f"{b['gpu_detect_chain_rtf']:.0f}x faster than real time and finds the same bursts as the CPU path. "
            "Most of what is left is copying the capture to the GPU and per-burst bookkeeping on the CPU.\n\n")


def main():
    s = open("README.md", encoding="utf-8").read()
    s = re.sub(r"<!-- results:start -->.*<!-- results:end -->",
               lambda _: "<!-- results:start -->\n" + section() + "<!-- results:end -->", s, flags=re.S)
    open("README.md", "w", encoding="utf-8", newline="\n").write(s)


if __name__ == "__main__":
    main()
