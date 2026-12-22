# Handoff

Read this first when picking the project back up. It covers where things stand, what is still open and what to watch for. Reasons for past decisions are in the [design log](design-log.md), and the full history is in the [changelog](../CHANGELOG.md).

**State as of 22 December 2026, after the five demo pages were unified.** Update this file when the state or the open list changes.

## Where it stands

- Milestones M1 to M5 in the [brief](BRIEF.md) are complete, along with the full FPGA detector, the VGA waterfall, the browser test bench and the simulated location study.
- The latest round, called M6 in the design log, added virtual receiver checks and the protective response exercise. The brief itself still ends at M5.
- The latest pass rebuilt the demo pages as one site with one stylesheet and added the packet clock, burst explanations, rewind, the limit sweep and a full offline copy. Detector decisions, FPGA logic and stored results did not change.
- No next build phase has been chosen.
- [CI for `876b44f`](https://github.com/townesbrownt/rf-drone-sentinel/actions/runs/50944454487), the last run before that pass, succeeded: 97 software tests, and 13 hardware checks covering Icarus and Verilator. [Newer runs](https://github.com/townesbrownt/rf-drone-sentinel/actions/workflows/ci.yml) also check every page in Chrome.
- **Everything is simulated.** No physical board, monitor, radio capture or thermal behavior has been tested. FPGA clock speeds are post-route estimates.

## What changed after the "Try to beat it" demo

The FPGA logic, detector settings and stored results are unchanged since [`e477dfb`](https://github.com/townesbrownt/rf-drone-sentinel/commit/e477dfb9c33c53e31510b09ebe32700cb87a73e5).

| Commits | Change |
| --- | --- |
| `f985d7f` | Bounded the Python tracker's history and sped up its threshold table and scoring. |
| `5947da0` `9219ac1` | Redesigned the three demo pages and added receiver faults and fixed-seed replay to the test bench. |
| `bb7d951` `92fa9d2` `7e4ac2e` | Sped up the browser simulation: reused buffers, a WebAssembly SIMD channelizer with a JavaScript fallback, and signal generation in parallel with detection. |
| `fdd34d4` | Added map scenarios for missing observations, a portable offline map, and a check that the hardware tests really ran. |
| `eeadf06` `876b44f` | Added the protective response exercise and the virtual receiver checks. |
| `0918e6e` `26a66a9` | Reorganized the README and added the [developer guide](../CONTRIBUTING.md) and this handoff. |
| After `26a66a9` | Unified the pages. The [design log](design-log.md) has the reasons under "One instrument, five pages". |

## Follow a sample through the code

| Stage | Where |
| --- | --- |
| Signals and labels | [`sim/`](../src/sentinel/sim/) creates the waveforms, other traffic and ground truth. [`bench.py`](../src/sentinel/bench.py) defines the scenes and field-like impairments. |
| Floating-point reference | [`dsp.py`](../src/sentinel/dsp.py) splits the band into 256 channels and finds bursts. [`classify.py`](../src/sentinel/classify.py) tests their timing against known packet clocks. |
| Fixed-point specification | [`fixed.py`](../src/sentinel/fixed.py) models the 12-bit input and 18-bit arithmetic. [`detect_fx.py`](../src/sentinel/detect_fx.py) is the streaming detector. [`display_fx.py`](../src/sentinel/display_fx.py) specifies the screen's pixels. |
| FPGA | [`pfb_channelizer.sv`](../rtl/pfb_channelizer.sv), then [`drone_detector.sv`](../rtl/drone_detector.sv), then [`sentinel_top.sv`](../rtl/sentinel_top.sv), which adds the VGA waterfall. Input may have gaps. Nothing downstream can apply back-pressure. |
| Generated constants | [`export_roms.py`](../scripts/export_roms.py) writes the FPGA memory images, the SystemVerilog package and the browser constants. Change the Python specification first, then review the generated diff. |
| Demos | [`index.html`](index.html) replays a stored run. [`try.html`](try.html) runs the integer detector in a worker, with its own simpler signal simulator. [`checks.html`](checks.html) feeds faults to a virtual receiver. [`locate.html`](locate.html) replays the simulated location study from [`locate.py`](../src/sentinel/locate.py). [`response.html`](response.html) is a scripted exercise. They share [`sentinel.css`](sentinel.css) and the modules in [`app/`](app/). |

The floating-point and FPGA detectors extract bursts and raise alerts differently, so score each one on its own output. "Bit-exact" means the detector gives identical output for identical input samples. It does not cover the browser's signal simulator.

## Which result answers which question

| Question | Stored result | Limit |
| --- | --- | --- |
| Why use the packet-clock tracker? | [`classification_metrics.json`](../results/classification_metrics.json): over the same 620 s without drones, the gated model raised 111 false alerts and the tracker raised none. The tracker caught 39 of 40 drone scenes. | An earlier, shorter test had hidden the false alerts. |
| How well does the FPGA detector work? | [`detector_metrics.json`](../results/detector_metrics.json): 39 of 40 harsh scenes, 99.7% precision, about 60 ms median time to a correct alert. | No false alerts in 620 s still allows up to 17.4 per hour at 95% confidence. |
| Does it fit? | [`synth.json`](../results/synth.json): estimated Artix-7 clocks of 106 MHz (channelizer), 104 MHz (detector) and 101 MHz (detector with screen). | Not measured on a board. |
| Does the screen match the model? | [`film.json`](../results/film.json): all 307,200 pixels of the last simulated frame match. | Not shown on a real monitor. |
| Can it locate a transmitter? | [`localization.json`](../results/localization.json) reports single fixes and tracks separately. | Horizontal position only. A drone that sends no telemetry cannot be located. |

## Still open

- **Real signals and hardware.** These are optional later work, and nothing here predicts field performance.
- **Partly verified specifications.** Crossfire details, one LoRaWAN plan and smart-meter behavior are marked in the [spec notes](verified-specs.md). Results cover the six simulated ExpressLRS formats only, so do not claim Crossfire or general drone performance.
- **Known detector limits.** Similar packet formats can confuse the tracker, weak signals can fragment, and simultaneous transmissions can collide. The simulator and tracker also share the same published timings.
- **Older figures elsewhere.** The [GitHub profile](https://github.com/townesbrownt/townesbrownt) and the [social clip](../video/src/Results.tsx) still describe the earlier tracker and standalone channelizer.

## Before you change anything

- **Run the tests** with `uv run python scripts/health.py -- uv run pytest -q -rs`, and read the skip list. Without Icarus or Verilator installed, the hardware tests are skipped. CI runs both.
- **Protect the PC.** Run long jobs and benchmarks through [`health.py`](../scripts/health.py).
- **Use fresh seeds after retuning.** These are already used, so keep them only for reproducing results: 100–119, 200–239, 1000–1119, 2000–2059, 3000–3149, 5000–5059, 6000–6299, 7000–7059 and 8000–8299. Seed 500 is the demo.
- **Clear stale caches.** Files in `results/cache/` (`scene_*` and `detector_*`) do not record the code version. Delete the affected ones when the simulator, signal processing or detector changes.
- **Keep the pages in step.** Read "Change or add a page" in the [developer guide](../CONTRIBUTING.md) first. After changing how the monitor looks, re-record the README demo with [`make_demo_gif.py`](../scripts/make_demo_gif.py).
- **Name the top level for synthesis.** [`vivado_synth.tcl`](../scripts/vivado_synth.tcl) builds the channelizer by default.
- **Rebuilding the SIMD channelizer** needs Zig 0.13.0 and [`build_channel.py`](../scripts/build_channel.py).
- **Keep the scope.** The project only receives. A detection is not evidence of identity or intent.
