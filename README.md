# RF Drone Sentinel

**Small drones are cheap, everywhere, and hard to spot. RF Drone Sentinel listens for them.** Most hobby and racing drones are flown over a radio link that hides in a crowded public band, sharing the airwaves with smart meters, toll-tag readers and countless connected gadgets. This project picks out the telltale rhythm of a drone's control signal from all that background chatter and raises an alert within a fraction of a second, while staying completely silent itself: it only listens and never transmits. The whole detector fits on a single low-cost chip, so it could live in a small, low-power sensor near an airport, a stadium or a base, and a few sensors working together can estimate where both the drone and its pilot are. It has been built and tested end to end in simulation, and every result below can be re-run from the code in this repo.

[![Animated waterfall of the 902-928 MHz band: drone bursts are boxed in copper as they are detected, and the status changes to "Drone control link"](docs/img/demo.gif)](https://townesbrownt.github.io/rf-drone-sentinel/)

*Simulated band, first 0.6 s at about 1/20 speed. On the packet clock, one turn is one packet interval, so a drone link lines up like a clock hand while other radios scatter. Click for the [live demo](https://townesbrownt.github.io/rf-drone-sentinel/).*

A receive-only engineering project that tests whether a simulated radio link can be recognized in a crowded band. The same signal-processing design runs in Python, a browser and SystemVerilog simulation.

**Current status** · The FPGA design has been simulated and synthesized. No physical board or field accuracy has been verified. The map uses synthetic positions. A detection alone cannot establish aircraft identity, intent or flight mode.

[Monitor](https://townesbrownt.github.io/rf-drone-sentinel/) · [Test bench](https://townesbrownt.github.io/rf-drone-sentinel/try.html) · [Receiver checks](https://townesbrownt.github.io/rf-drone-sentinel/checks.html) · [Flight tracks](https://townesbrownt.github.io/rf-drone-sentinel/locate.html) · [Response drill](https://townesbrownt.github.io/rf-drone-sentinel/response.html) · [Test runs](https://github.com/townesbrownt/rf-drone-sentinel/actions/workflows/ci.yml)

## Start here

| Goal | Where to start |
| --- | --- |
| See the idea | Open the [monitor](https://townesbrownt.github.io/rf-drone-sentinel/) and select any burst to see why it was or wasn't called a drone. |
| Try to beat it | Hide a drone in the [test bench](https://townesbrownt.github.io/rf-drone-sentinel/try.html), rewind the round and ask about any burst. **Find its limit** measures how weak the signal can get. |
| Test recovery | Run the [receiver checks](https://townesbrownt.github.io/rf-drone-sentinel/checks.html) and save a JSON report. |
| Practice a safety response | Compare conflicting reports in the [response drill](https://townesbrownt.github.io/rf-drone-sentinel/response.html). |
| Run offline | Run `python scripts/pack_site.py` and open `build/sentinel-offline/index.html`. All five pages work, including the live test bench. See the [setup guide](docs/receiver-setup.md). |
| Understand the implementation | [Signal path](#pipeline) · [Python model](src/sentinel/) · [FPGA top level](rtl/sentinel_top.sv) · [Browser worker](docs/try/worker.js) |
| Check the evidence | [Measured and simulated results](#evidence) · [Stored results](results/) · [Verification guide](CONTRIBUTING.md) |
| Pick the project back up | [Handoff](docs/HANDOFF.md): current state, open items and what to watch for |
| Find a design decision | [Design log](docs/design-log.md) · [Specification sources](docs/verified-specs.md) · [Changelog](CHANGELOG.md) |

[![Simulated band monitor with two links, a waterfall, a link alert and burst counters](docs/img/monitor.png)](https://townesbrownt.github.io/rf-drone-sentinel/)

## Quick start

From the repository root, serve the demos with Python. The browser loads the included sample data.

```sh
python -m http.server 8000 --bind 127.0.0.1 --directory docs
```

Open [the local monitor](http://127.0.0.1:8000/). The other pages are in its menu. For development, see [dependencies and tests](CONTRIBUTING.md).

The quality check runs outside the FPGA. It recognizes zero-filled blocks and frequent samples at the converter limits. A clean result cannot rule out lost samples, other interference or a link. [Receiver checks and replay tests](tests/test_try_js.py) cover the simulated faults.

## Scope

- Synthetic signals model a slice of the US 902–928 MHz band. Other bands and silent aircraft can fall outside the available evidence.
- The public demo never transmits or decodes control payloads. Its scripted safety exercise takes no external action.
- A handset estimate describes a transmitter. It cannot identify a person.

## Pipeline

1. The [simulator](src/sentinel/sim/) generates labeled traffic, interference and noise.
2. The [fixed-point reference](src/sentinel/fixed.py) separates channels. The [detector](src/sentinel/detect_fx.py) extracts bursts and checks packet timing.
3. [SystemVerilog](rtl/) implements the detector and display. [Hardware testbenches](tb/) compare outputs with the reference.
4. The [browser](docs/try/) runs the sample generator and detector in parallel. [Flight tracks](docs/locate.html) is a separate replay of simulated receiver estimates.

## Evidence

The tables below cover distinct workloads. Browser wall time, simulated detection delay and synthesized clock estimates answer different questions. [Reproduction instructions](#reproduce-the-results) describe how to regenerate the figures.

<details>
<summary>Signal processing, detector comparisons and FPGA resource tables</summary>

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

**Drone vs everything else** (60 test scenes of 1 s with 0-2 ELRS links among LoRaWAN, RFID, smart-meter and Z-Wave traffic, plus 300 drone-free scenes). None of these scenes was used to design or tune anything:

| | Rules baseline | Gradient boosting | Boosting + clock gate | **Packet-clock tracker** |
|---|---|---|---|---|
| ELRS bursts recognised, 1 drone (4225 bursts) | 59% | 78% | 75% | 73% |
| ELRS bursts recognised, 2 drones at once (10925 bursts) | 50% | 74% | 67% | 71% |
| Detections called "drone" that really are | 98.2% | 96.5% | 97.9% | 99.4% |
| Drone scenes with a correct alert | 37/40 | 40/40 | 40/40 | 39/40 |
| Median / max time to first correct alert | 64 / 470 ms | 27 / 190 ms | 44 / 289 ms | 44 / 350 ms |
| **False alerts in 620 s drone-free** | 2 | 257 | 111 | 0 |

The tracker is the detector's decision stage. It needs no training: it tests whether a burst's start time lines up with earlier bursts on one of ExpressLRS's published packet clocks, and calls it a drone only if that would happen by chance less than once in 10,000 tests. Smart meters and LoRaWAN transmit at random times and fail it. Zero false alerts in 620 s means a rate below 18 per hour with 95% confidence for this simulated traffic mix, not zero.

Limits: the simulated drones are generated from the same timing table the tracker uses, with no jitter or clock drift, so the recognition and alert-time figures are best case. The tracker only knows the six ExpressLRS packet formats in the simulator, and no simulated confuser sends 250-750 kHz wide packets of the right length on a matching clock. Real traffic has not been tested.

Per-class confusion for the learned model (per detection):

![Confusion matrix](docs/img/confusion.png)

## FPGA detector: samples in, drone alert out
`rtl/drone_detector.sv` puts the whole receive chain on one chip: channelizer, power averaging, median CFAR, burst extraction, packet-clock tracker and link alert. It is bit-exact with the integer model `sentinel.detect_fx`, which is what the numbers below score (`scripts/run_detector.py`, 60 new scenes of 1 s plus 300 harsh drone-free scenes of 2 s, none used for tuning).

"Harsh" adds clock error up to 50 ppm, packet jitter, 10% lost packets, Rician fading and multipath, other emitters up to 40 dB above the noise, and a LoRaWAN gateway that uses the same bandwidth and channel spacing as ExpressLRS. Sources and assumptions: [docs/verified-specs.md](docs/verified-specs.md), section 5.

| | Software, clean | **FPGA, clean** | Software, harsh | **FPGA, harsh** |
|---|---|---|---|---|
| ELRS bursts recognised, 1 drone | 78% | 87% | 66% | 76% |
| ELRS bursts recognised, 2 drones at once | 67% | 79% | 59% | 70% |
| "Drone" calls that match a real drone packet | 99.8% | 99.8% | 99.7% | 99.7% |
| Drone scenes with a correct alert | 40/40 | 40/40 | 39/40 | 39/40 |
| Median / max time to first correct alert | 83 / 550 ms | 47 / 270 ms | 67 / 590 ms | 60 / 510 ms |
| False alerts / drone-free seconds | 0 / 20 | 0 / 20 | 0 / 620 | 0 / 620 |

With 0 false alerts in 620 s of harsh drone-free traffic, the FPGA detector's rate is below 18 per hour with 95% confidence for this simulated mix. It is still simulation: no real captures have been tested.

## The FPGA draws its own screen
![The FPGA's video output: a scrolling waterfall where drone bursts turn copper and the DRONE LINK lamp lights](docs/img/fpga_screen.gif)

*Pixels from the simulated VGA port of `rtl/sentinel_top.sv`, not a rendering of the results: the demo scene's first 500 ms, about 13 times slower than real time.*

`rtl/waterfall_vga.sv` turns the detector's own data into 640x480 VGA with no processor and no frame buffer. Cells covered by a drone burst switch from teal to copper once the tracker has decided, and the lamp stays lit for 250 ms after each alert. Each picture is computed as the beam moves; detector and screen together use 27.5 of the Artix-7's 50 block RAM tiles. The cocotb test compares full pictures with `sentinel.display_fx` pixel for pixel, and `scripts/film_fpga.py` checks the film's last picture the same way (0 of 307,200 pixels differ). It has not been shown on a real monitor yet.

## Fixed-point channelizer (milestone M3)
`sentinel.fixed` is the bit-exact integer model the FPGA must match: 12-bit ADC, 18-bit coefficients, 18-bit FIR output, 18-bit radix-2 FFT with 1/2 scaling per stage, 18-bit twiddles, convergent rounding and saturation at every stage. ADC full scale sits 48 dB above the noise RMS. From `scripts/run_bitwidth_study.py`:

- SNR loss vs the float model: 0.018 dB on a busy scene, 0.019 dB for a 0 dB drone transmitting next to one 60 dB above the noise (measured in the weak drone's cells).
- Per-burst Pd, float vs fixed: 0.15 vs 0.15 at -3 dB / 1.00 vs 1.00 at +0 dB / 1.00 vs 1.00 at +3 dB.

![Bit-width study](docs/img/bitwidth.png)

## RTL channelizer (milestone M4)
`rtl/pfb_channelizer.sv`: 256-branch polyphase FIR (history in block RAM) feeding a streaming radix-2 single-path delay-feedback FFT (8 stages) and a ping-pong bit-reversal buffer. AXI-Stream style: one complex 12-bit sample in per clock, one complex 18-bit channel sample out per clock with the channel index in `tuser` and `tlast` on channel 255. The cocotb tests in `tb/` compare every output word against `sentinel.fixed` (a busy ELRS + LoRaWAN scene with random input gaps, full-scale random input, and a reset in the middle of a block): bit-exact in Icarus; Verilator runs in CI.

Post-route, out-of-context results from `scripts/vivado_synth.tcl` (Vivado 2026.2), collected by `scripts/collect_synth.py`:

| Design | Part | LUTs | Registers | DSPs | BRAM tiles | Target clock | Est. max clock |
|---|---|---|---|---|---|---|---|
| Channelizer | Artix-7 XC7A35T (-1) | 3141 (15.1%) | 1331 | 44 (49%) | 6.5 | 100 MHz | 106 MHz |
| Channelizer | Kria K26 (Zynq UltraScale+, -2LV) | 2934 (2.5%) | 1370 | 44 (4%) | 6.5 | 250 MHz | 254 MHz |
| **Whole detector** | Artix-7 XC7A35T (-1) | 7882 (37.9%) | 4310 | 48 (53%) | 15.5 | 100 MHz | 104 MHz |
| **Whole detector** | Kria K26 (Zynq UltraScale+, -2LV) | 7884 (6.7%) | 4544 | 48 (4%) | 13 | 250 MHz | 253 MHz |
| **Detector + VGA screen** | Artix-7 XC7A35T (-1) | 8230 (39.6%) | 4566 | 48 (53%) | 27.5 | 100 MHz | 101 MHz |

One sample per clock means every Artix-7 build covers the 32 MS/s wideband mode with about 3x margin.

## Speed
Per 0.5 s wideband scene (16 M samples at 32 MS/s), averaged over 3 benchmark scenes on a 16-thread desktop CPU, from `scripts/bench_speed.py` (`results/speed.json`; the "before" column is the same script run on commit 14edc5b, `results/speed_baseline.json`):

| Stage | Before | After | Speed-up |
|---|---|---|---|
| Simulate scene | 4606 ms | 1352 ms | 3.4x |
| Float channelizer | 444 ms | 42 ms | 10.6x |
| CFAR detection + burst extraction | 786 ms | 129 ms | 6.1x |
| Drone decision (before: hop features only; now: packet-clock tracker) | 6 ms | 4 ms | 1.8x |
| Fixed-point (bit-exact) channelizer | 5618 ms | 829 ms | 6.8x |
| **Detection chain on CPU** | 1236 ms | 175 ms | 7.1x |
| **Detection chain on GPU** (RTX 4070 SUPER, copy to GPU included) | 1236 ms | 32 ms | 39x |

On the GPU (optional: `uv sync --extra gpu`, then pass a CuPy array to `channelize`) the chain runs 16x faster than real time and finds the same bursts as the CPU path. Most of what is left is copying the capture to the GPU and per-burst bookkeeping on the CPU.

The detection chain (channelizer + detection + drone decision) now processes 2.9 s of 32 MS/s spectrum per second of compute (was 0.40 s), so it keeps up with the live band in Python. The speed pass itself changed no results: the detection and classification metrics regenerate byte-identical, the fixed-point golden tests still pass, and the bit-width study's loss figures moved by less than 0.0002 dB (the float reference now uses a single-precision FFT, like the data).

<!-- results:end -->

**Python performance.** On one Windows workstation, tracking 200 extracted candidates on a simulated packet clock fell from 200.55 to 1.04 ms with a warm table. Matching 800 calls against 1,000 synthetic labels fell from 300.08 to 1.13 ms. Across 20,000 sparse candidates the peak Python allocations traced during tracking fell from 2,287,808 to 142,784 bytes. The generator excluded input and output lists. The median times measure two separate software stages. They exclude waveform generation, channelization and hardware. Reproduce with `uv run python scripts/health.py -- uv run python scripts/bench_tracking.py`. The script checks both outputs against the previous algorithms.

</details>

<details>
<summary>Location simulation, uncertainty and limitations</summary>

## Locating drones and pilots (TDOA, simulation)

Open [Flight tracks](https://townesbrownt.github.io/rf-drone-sentinel/locate.html) to compare active links, a telemetry gap, a silent simulated flight and a single receiver. Turn on ground truth to see what radio observations miss. The replay cannot determine whether an aircraft is autonomous. The packet clock beside the map shows why a drone and a handset are paired. See the [setup and acceptance checks](docs/receiver-setup.md).

**Everything in this section is simulated**: sensor sites, radios, propagation, receiver noise and clock errors. No real captures.

Several receive-only sensors at known places hear the same ExpressLRS burst a few microseconds apart. Cross-correlating their snippets gives the time differences of arrival (TDOA); each difference puts the transmitter on a hyperbola, and the hyperbolas cross at the transmitter. In the simulation, a link can contain two transmitters. The pilot's handset sends almost every packet, and the drone answers in the telemetry slots. Simulated telemetry lands on its own handset's packet clock, which pairs each drone with its pilot. Code: `sentinel.locate`; **[animated map](https://townesbrownt.github.io/rf-drone-sentinel/locate.html)**.

![Simulated TDOA map: five sensors, two pilots located to a few metres, two drone tracks](docs/img/locate.png)

From `scripts/run_localization.py` (`results/localization.json`, fixed seeds). Baseline: 5 sensors on masts 15-60 m high around a ring of about 1.5 km radius, GPS-grade clocks (20 ns rms jitter, 5 ns residual bias), 100 mW handsets, two links for 20 s, and only the 72% of bursts the packet-clock tracker recognises:

| | Link 1 (ELRS 200 Hz) | Link 2 (ELRS 100 Hz) |
|---|---|---|
| Pilot, single-burst fixes: median / 90th percentile error | 5.1 / 10.0 m (2869 fixes) | 7.7 / 65.6 m (1381 fixes) |
| Pilot, tracked estimate after 20 s | 1.3 m | 1.8 m |
| Drone, single-burst fixes: median / 90th percentile | 6.5 / 19.7 m (46 fixes) | 7.1 / 39.1 m (46 fixes) |
| Drone, tracked: median error | 4.3 m | 3.9 m |
| Fixes inside their own 95% ellipse | 97% / 96% (pilot / drone) | 97% / 98% |
| Labelled pilot vs drone and paired correctly | yes | yes |

Link 2's pilot stands near the edge, where sensors on the far side drop out and the geometry stretches the error along one axis; the solver's ellipses grow to match, so the tracker weights those fixes down.

What drives the error (one 200 Hz link, 4 s; the drone figures rest on 12 fixes each):

| Sensor clock jitter (rms) | 0 ns | 10 ns | 20 ns | 50 ns | 100 ns |
|---|---|---|---|---|---|
| Pilot median error | 1.1 m | 2.6 m | 5.3 m | 13.6 m | 28.0 m |

| Sensors | 4 | 5 | 6 | 8 |
|---|---|---|---|---|
| Pilot median error | 6.3 m | 5.3 m | 4.6 m | 3.9 m |

| Pilot distance from the ring's centre | 0 | 1 km | 2 km | 2.5 km | 3 km |
|---|---|---|---|---|---|
| Pilot median error | 4.9 m | 6.0 m | 22.2 m | 36.4 m | not located (heard by fewer than 4 sensors) |

| Blocked direct paths (mean extra delay per sensor) | none | 30 ns | 100 ns |
|---|---|---|---|
| Pilot median error | 5.3 m | 19.8 m | 61.1 m |

Limits: clock sync and blocked paths dominate, as the tables show. Real multipath is worse than this simple late-arrival model, and a standing pilot's error from it is a bias that averaging does not remove. Sensor positions are assumed exact. Masts 15-60 m high cannot measure altitude, so only horizontal position is reported. A drone with telemetry turned off sends nothing to locate on this link (its video transmitter would be another emitter, not modelled). Bursts are simulated per sensor at 2 MS/s around the burst; a real sensor would cut the snippet from its channelizer bins and send it to a central node.

</details>

## Reproduce the results

<details>
<summary>Long-running experiments and figure generation</summary>

Regenerate every result (about 75 minutes, nearly all of it the two long false-alert tests; on a personal PC wrap each heavy command in `uv run python scripts/health.py -- ...`; scenes run in parallel processes and are cached in `results/cache/`):
```
uv run python scripts/run_detection_metrics.py
uv run python scripts/run_classification.py
uv run python scripts/run_detector.py
uv run python scripts/run_bitwidth_study.py
uv run python scripts/bench_speed.py --json results/speed.json
uv run python scripts/update_readme_results.py
uv run python scripts/run_localization.py      # TDOA map and tables, about 2.5 minutes
uv run python scripts/export_locate_demo.py    # data for docs/locate.html, about 1.5 minutes
```
Every figure is drawn from the stored results in the project's one visual theme (`scripts/theme.py`); to redraw them without re-running anything: `uv run python scripts/make_figures.py`. The demo GIF is recorded from the live page by `scripts/make_demo_gif.py`.

</details>

The [original project brief](docs/BRIEF.md) records the initial goals. Use the current status above for what has actually been verified.
