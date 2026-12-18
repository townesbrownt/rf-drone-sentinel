# rf-drone-sentinel

Receive-only detector for frequency-hopping drone control links (ExpressLRS / TBS Crossfire style) in the US 902-928 MHz ISM band. It separates them from the band's legitimate hoppers (smart meters, RFID readers, LoRaWAN) and runs the front end on an FPGA: a fixed-point polyphase channelizer verified bit-exact against a Python model.

[![Animated waterfall of the 902-928 MHz band: drone bursts are boxed in orange as they are detected, and the status changes to "Drone control link"](docs/img/demo.gif)](https://townesbrownt.github.io/rf-drone-sentinel/)

*Simulated band, first 0.6 s at about 1/20 speed. Click for the [live demo](https://townesbrownt.github.io/rf-drone-sentinel/).*

> Status: simulation pipeline, fixed-point model, FPGA channelizer and demo page working (milestones M1-M5). **[Live demo](https://townesbrownt.github.io/rf-drone-sentinel/)**. Every number here comes from a script in this repo that anyone can re-run.

## Scope
- Detection and characterization only. Nothing here transmits, jams, or decodes control payloads.
- Signals are synthetic first (simulation phase), real RTL-SDR captures later.
- Honest limit: fiber-optic-guided drones emit no RF, so RF detection is one sensor layer, not a complete counter-drone answer.

## Pipeline
1. Band scene simulator (NumPy): LoRa / FSK hoppers, confusers, noise, ground-truth labels
2. Polyphase filter-bank channelizer (float, then fixed point)
3. CFAR energy detection and burst extraction
4. Hop-pattern features and classifier
5. Metrics: Pd vs SNR, false alarms per hour, confusion matrix
6. SystemVerilog channelizer, cocotb bit-exact tests, Vivado synthesis (Kria K26 / Artix-7)

See [docs/BRIEF.md](docs/BRIEF.md) for the full brief and milestones, [docs/design-log.md](docs/design-log.md) for design decisions, and [CHANGELOG.md](CHANGELOG.md) for history.

## Simulator (milestone M1)
Two simulated drone links (ELRS 200 Hz LoRa and 1000 Hz GFSK) among LoRaWAN, RFID, smart-meter and Z-Wave traffic, with ground-truth boxes. Regenerate with `uv run python scripts/plot_scene.py`.

![Simulated scene](docs/img/scene.png)

<!-- results:start -->
## Results so far (milestone M2, floating point, simulated data)
All numbers come from `scripts/run_detection_metrics.py` and `scripts/run_classification.py` (fixed seeds), are stored in `results/`, and are copied here by `scripts/update_readme_results.py`. They describe synthetic scenes, not real captures.

**Burst detection** (256-channel PFB + CFAR, per labelled burst):

| ELRS mode | Pd at -3 dB | Pd at 0 dB | Pd at +3 dB |
|---|---|---|---|
| lora25 | 1.00 | 1.00 | 1.00 |
| lora200 | 0.21 | 0.99 | 1.00 |
| lora250 | 0.02 | 0.78 | 1.00 |
| fsk1000 | 0.05 | 0.88 | 1.00 |

Noise only: 3 false bursts in 40 s (270/h, 95% upper bound 698/h).

![Pd vs SNR](docs/img/pd_vs_snr.png)

**Drone vs everything else** (20 test scenes of 0.5 s with 0-2 ELRS links among LoRaWAN, RFID, smart-meter and Z-Wave traffic, plus 40 drone-free scenes):

| | Rules baseline | Gradient boosting | Boosting + clock gate |
|---|---|---|---|
| ELRS bursts recognised, 1 drone (263 bursts) | 57% | 81% | 71% |
| ELRS bursts recognised, 2 drones at once (862 bursts) | 43% | 80% | 64% |
| Detections called "drone" that really are | 97% | 94% | 96% |
| Drone scenes with a correct alert | 12/14 | 14/14 | 14/14 |
| Median / max time to first correct alert | 174 / 495 ms | 59 / 179 ms | 89 / 259 ms |
| False alert episodes in 23 s drone-free | 0 | 4 | 1 |

The gate keeps a burst as "drone" only if similar recent bursts follow a regular packet clock (checked per burst, so two interleaved drones still pass); smart meters and LoRaWAN transmit at random times and fail it. Its threshold was picked by cross-validation on training scenes, never on the test scenes.

Per-class confusion for the learned model (per detection):

![Confusion matrix](docs/img/confusion.png)

## Fixed-point channelizer (milestone M3)
`sentinel.fixed` is the bit-exact integer model the FPGA must match: 12-bit ADC, 18-bit coefficients, 18-bit FIR output, 18-bit radix-2 FFT with 1/2 scaling per stage, 18-bit twiddles, convergent rounding and saturation at every stage. ADC full scale sits 48 dB above the noise RMS. From `scripts/run_bitwidth_study.py`:

- SNR loss vs the float model: 0.018 dB on a busy scene, 0.019 dB for a 0 dB drone transmitting next to one 60 dB above the noise (measured in the weak drone's cells).
- Per-burst Pd, float vs fixed: 0.15 vs 0.15 at -3 dB / 1.00 vs 1.00 at +0 dB / 1.00 vs 1.00 at +3 dB.

![Bit-width study](docs/img/bitwidth.png)

## RTL channelizer (milestone M4)
`rtl/pfb_channelizer.sv`: 256-branch polyphase FIR (history in block RAM) feeding a streaming radix-2 single-path delay-feedback FFT (8 stages) and a ping-pong bit-reversal buffer. AXI-Stream style: one complex 12-bit sample in per clock, one complex 18-bit channel sample out per clock with the channel index in `tuser` and `tlast` on channel 255. The cocotb tests in `tb/` compare every output word against `sentinel.fixed` (a busy ELRS + LoRaWAN scene with random input gaps, full-scale random input, and a reset in the middle of a block): bit-exact in Icarus; Verilator runs in CI.

Post-route, out-of-context results from `scripts/vivado_synth.tcl` (Vivado 2026.2), collected by `scripts/collect_synth.py`:

| Part | LUTs | Registers | DSPs | BRAM tiles | Target clock | Est. max clock |
|---|---|---|---|---|---|---|
| Artix-7 XC7A35T (-1) | 3141 (15.1%) | 1331 | 44 (49%) | 6.5 | 100 MHz | 106 MHz |
| Kria K26 (Zynq UltraScale+, -2LV) | 2934 (2.5%) | 1370 | 44 (4%) | 6.5 | 250 MHz | 254 MHz |

One sample per clock means the Artix-7 build alone covers the 32 MS/s wideband mode with about 3x margin.

## Speed
Per 0.5 s wideband scene (16 M samples at 32 MS/s), averaged over 3 benchmark scenes on a 16-thread desktop CPU, from `scripts/bench_speed.py` (`results/speed.json`; the "before" column is the same script run on commit 14edc5b, `results/speed_baseline.json`):

| Stage | Before | After | Speed-up |
|---|---|---|---|
| Simulate scene | 4606 ms | 1392 ms | 3.3x |
| Float channelizer | 444 ms | 55 ms | 8.1x |
| CFAR detection + burst extraction | 786 ms | 136 ms | 5.8x |
| Hop-pattern features | 6 ms | 9 ms | 0.7x |
| Fixed-point (bit-exact) channelizer | 5618 ms | 992 ms | 5.7x |
| **Detection chain on CPU** | 1236 ms | 200 ms | 6.2x |
| **Detection chain on GPU** (RTX 4070 SUPER, copy to GPU included) | 1236 ms | 40 ms | 31x |

On the GPU (optional: `uv sync --extra gpu`, then pass a CuPy array to `channelize`) the chain runs 13x faster than real time and finds the same bursts as the CPU path. Most of what is left is copying the capture to the GPU and per-burst bookkeeping on the CPU.

The detection chain (channelizer + detection + features) now processes 2.5 s of 32 MS/s spectrum per second of compute (was 0.40 s), so it keeps up with the live band in Python. Results are unchanged: the detection and classification metrics regenerate byte-identical, the fixed-point golden tests still pass, and the bit-width study's loss figures moved by less than 0.0002 dB (the float reference now uses a single-precision FFT, like the data).

<!-- results:end -->

## Quick start
```
uv sync
uv run pytest
```
Regenerate every result (about 1.5 minutes; on a personal PC wrap each heavy command in `uv run python scripts/health.py -- ...`; scenes run in parallel processes and are cached in `results/cache/`):
```
uv run python scripts/run_detection_metrics.py
uv run python scripts/run_classification.py
uv run python scripts/run_bitwidth_study.py
uv run python scripts/bench_speed.py --json results/speed.json
uv run python scripts/update_readme_results.py
```
