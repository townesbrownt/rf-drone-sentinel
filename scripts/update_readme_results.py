"""Regenerate the README results section from results/*.json, so README numbers never drift by hand.

Usage: uv run python scripts/update_readme_results.py
"""

import json
import re

from sentinel.bench import FREE_SEEDS


def section():
    d = json.load(open("results/detection_metrics.json"))
    c = json.load(open("results/classification_metrics.json"))
    r, g, h, na = c["rules"], c["gbm"], c["gated"], d["noise_only"]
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

**Drone vs everything else** ({c['test_scenes']} test scenes of {c['scene_s']} s with 0-2 ELRS links among LoRaWAN, RFID, smart-meter and Z-Wave traffic, plus {len(FREE_SEEDS)} drone-free scenes):

| | Rules baseline | Gradient boosting | Boosting + clock gate |
|---|---|---|---|
| ELRS bursts recognised, 1 drone ({r['elrs_bursts_1_drone']} bursts) | {pct(r['burst_recall_1_drone'])} | {pct(g['burst_recall_1_drone'])} | {pct(h['burst_recall_1_drone'])} |
| ELRS bursts recognised, 2 drones at once ({r['elrs_bursts_2_drone']} bursts) | {pct(r['burst_recall_2_drone'])} | {pct(g['burst_recall_2_drone'])} | {pct(h['burst_recall_2_drone'])} |
| Detections called "drone" that really are | {pct(r['detection_precision'])} | {pct(g['detection_precision'])} | {pct(h['detection_precision'])} |
| Drone scenes with a correct alert | {r['drone_scenes_alerted']}/{r['drone_scenes']} | {g['drone_scenes_alerted']}/{g['drone_scenes']} | {h['drone_scenes_alerted']}/{h['drone_scenes']} |
| Median / max time to first correct alert | {r['ttfd_ms_median']:.0f} / {r['ttfd_ms_max']:.0f} ms | {g['ttfd_ms_median']:.0f} / {g['ttfd_ms_max']:.0f} ms | {h['ttfd_ms_median']:.0f} / {h['ttfd_ms_max']:.0f} ms |
| False alert episodes in {g['drone_free_seconds']:.0f} s drone-free | {r['false_alert_episodes']} | {g['false_alert_episodes']} | {h['false_alert_episodes']} |

The gate keeps a burst as "drone" only if similar recent bursts follow a regular packet clock (checked per burst, so two interleaved drones still pass); smart meters and LoRaWAN transmit at random times and fail it. Its threshold was picked by cross-validation on training scenes, never on the test scenes.

Per-class confusion for the learned model (per detection):

![Confusion matrix](docs/img/confusion.png)

{fixed_point()}"""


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
    rows = "".join(
        f"| {r['name']} | {r['luts']:.0f} ({100 * r['luts'] / r['luts_available']:.1f}%) "
        f"| {r['registers']:.0f} | {r['dsps']:.0f} ({100 * r['dsps'] / r['dsps_available']:.0f}%) "
        f"| {r['bram_tiles']:g} | {1000 / r['period_ns']:.0f} MHz | {r['fmax_mhz']:.0f} MHz |\n"
        for r in synth)
    return f"""## RTL channelizer (milestone M4)
`rtl/pfb_channelizer.sv`: 256-branch polyphase FIR (history in block RAM) feeding a streaming radix-2 single-path delay-feedback FFT (8 stages) and a ping-pong bit-reversal buffer. AXI-Stream style: one complex 12-bit sample in per clock, one complex 18-bit channel sample out per clock with the channel index in `tuser` and `tlast` on channel 255. The cocotb tests in `tb/` compare every output word against `sentinel.fixed` (a busy ELRS + LoRaWAN scene with random input gaps, full-scale random input, and a reset in the middle of a block): bit-exact in Icarus; Verilator runs in CI.

Post-route, out-of-context results from `scripts/vivado_synth.tcl` (Vivado {synth[0]['vivado']}), collected by `scripts/collect_synth.py`:

| Part | LUTs | Registers | DSPs | BRAM tiles | Target clock | Est. max clock |
|---|---|---|---|---|---|---|
{rows}
One sample per clock means the Artix-7 build alone covers the 32 MS/s wideband mode with about 3x margin.

"""


def speed():
    a, b = json.load(open("results/speed_baseline.json")), json.load(open("results/speed.json"))
    names = dict(render="Simulate scene", channelize="Float channelizer", detect="CFAR detection + burst extraction",
                 features="Hop-pattern features", channelize_fx="Fixed-point (bit-exact) channelizer")
    rows = "".join(f"| {n} | {a[k] * 1e3:.0f} ms | {b[k] * 1e3:.0f} ms | {a[k] / b[k]:.1f}x |\n" for k, n in names.items())
    return f"""## Speed
Per 0.5 s wideband scene (16 M samples at 32 MS/s), averaged over 3 benchmark scenes on a 16-thread desktop CPU, from `scripts/bench_speed.py` (`results/speed.json`; the "before" column is the same script run on commit 14edc5b, `results/speed_baseline.json`):

| Stage | Before | After | Speed-up |
|---|---|---|---|
{rows}{gpu(a, b)}The detection chain (channelizer + detection + features) now processes {b['detect_chain_rtf']:.1f} s of 32 MS/s spectrum per second of compute (was {a['detect_chain_rtf']:.2f} s), so it keeps up with the live band in Python. Results are unchanged: the detection and classification metrics regenerate byte-identical, the fixed-point golden tests still pass, and the bit-width study's loss figures moved by less than 0.0002 dB (the float reference now uses a single-precision FFT, like the data).

"""


def gpu(a, b):
    if "gpu_detect" not in b:
        return "\n"
    before = a["channelize"] + a["detect"] + a["features"]
    cpu, gpu_t = b["channelize"] + b["detect"] + b["features"], b["gpu_channelize"] + b["gpu_detect"] + b["features"]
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
