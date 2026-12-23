# Changelog

All notable changes to this project. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow the milestones in `docs/BRIEF.md`.

## [Unreleased]

### Two-antenna bearings
- Added a simulation of bearings to the pilot and the drone from one radio with two antennas (`sentinel.bearing`, `scripts/run_bearing.py`). The detector and the demo pages do not use it yet.

### One instrument, five pages
- Rebuilt every demo page on one stylesheet, one set of shared modules and one menu: Monitor, Test bench, Receiver checks, Flight tracks and Response drill. Receiver checks and the response drill moved out of the map page. Old links still work.
- Added the packet clock, a dial that shows the rhythm the detector looks for. It appears on the monitor, the test bench and the flight tracks.
- Select any burst on the monitor or test bench to see why it was or wasn't called a drone, with the counts the detector used.
- Added to the test bench: rewind, links that reproduce a round, and **Find its limit**, which measures recognition against signal strength for your settings.
- Added optional sound to the monitor: one tick per detected drone packet. It is off by default.
- Replaced the offline map with an offline copy of the whole site, including the live test bench (`scripts/pack_site.py`).
- The monitor now downloads 318 KB instead of 512 KB, before compression. The waterfall image is stored losslessly in 88 KB instead of 211 KB.
- Arrow keys step through every burst on screen, and screen readers hear why the selected one was or wasn't called.
- Removed the animation library, the decorative artwork, two stylesheets and the single-page packer and checker.
- CI now opens every page in Chrome at three widths, online and offline.

### Added
- Run virtual receiver fault and recovery checks online, offline or from Node.js. Export the expected and observed results.
- Practice protective responses and save a synthetic incident record with separate source observations and uncertainties.

### Verification
- Check active hardware test names for each simulation so empty or skipped runs cannot pass as coverage.

### Documentation
- Restored the plain-language introduction and the animated demo at the top of the README.
- Added a [handoff](docs/HANDOFF.md) with the current state, open items and restart notes.
- Added a README navigation table and a [developer guide](CONTRIBUTING.md) that pairs implementation files with the checks for each component.

### Safety exercise
- Added scripted radio, camera and sound reports with a separate human incident selector. No real sensor or response system is connected.

### Flight tracks
- Added map focus, pan, zoom and separate ages for simulated handset and aircraft fixes. Stale fixes stop contributing to speed and separation.
- Added telemetry-gap, silent-flight and single-receiver scenarios. An offline packer checks the simulation data and creates a portable map.

### Buffered browser simulation
- Generate the next synthetic sample block while the detector processes the current one. Recycle four transferable buffer pairs and retain serial playback when a nested worker cannot start.
- Added block comparisons and a browser benchmark for full rounds, receiver faults, stop, replay and fallback.

### Browser channelizer
- Added an optional WebAssembly SIMD channelizer and a JavaScript fallback. Reused the compiled module across rounds in one worker and sped up sample rounding. Added scalar comparisons and worker timing scripts.

### Browser simulation
- Reused the sample buffers and calculated shared waveform parameters once per run of samples. Added a fixed-scene timing script and byte comparisons against the scalar mixer.

### Receiver checks and software performance
- Added fixed-seed replay, dropped blocks and excessive gain to the test bench. A warning keeps unreliable captures out of the score.
- Reworked all three demos with local type, original signal artwork, shared navigation and the existing Copper display. Paused plots redraw only on interaction.
- Bounded reference history at 1,024 records. The tracker stops early only when the remaining history cannot change a positive decision.
- Reused the hit table and matched calls and labels in one pass over ordered interval endpoints. Added comparison benchmarks and ROM, scoring and replay tests. The FPGA logic, detector settings and stored measurement tables stay the same.

### Added ("Try to beat it" demo)
- `docs/try.html`: visitors set up a drone link, the surroundings and the other radios, and the detector tries to catch it in one second of simulated signal. Everything runs in the browser.
- `docs/try/detector.js`: the whole detector in JavaScript, number for number the same as `sentinel.fixed`, `detect_fx` and `display_fx` (`tests/test_try_js.py`, needs Node). `docs/try/signals.js` is a streaming band simulator. `scripts/export_roms.py` writes their constants to `docs/try/spec.json`.

### Added (the FPGA's own screen)
- `rtl/waterfall_vga.sv` and `rtl/sentinel_top.sv`: ADC samples in, 640x480 VGA picture and drone alert out, with no processor or frame buffer. Pixel-exact with the new model `sentinel.display_fx`.
- `scripts/film_fpga.py`: records the simulated VGA port on the demo scene (`docs/img/fpga_screen.gif`) and checks the last picture against the model.
- `drone_detector` gained spectrum-cell outputs for a display; its detection logic is unchanged.

### Added (TDOA localization, simulation)
- `sentinel.locate`: several simulated receive-only sensors locate each ExpressLRS drone (from its telemetry bursts) and its pilot's handset (from the control bursts) by time difference of arrival. Band-limited cross-correlation refined between samples, weighted Gauss-Newton solver with honest 95% ellipses, Kalman tracks, pilot/drone labelling and pairing by packet clock.
- `scripts/run_localization.py` -> `results/localization.json` and `docs/img/locate.png`: baseline accuracy plus sweeps over clock jitter, sensor count, pilot range and blocked paths.
- `docs/locate.html`: animated map (data from `scripts/export_locate_demo.py`), clearly marked as simulation.
- `tests/test_locate.py`: solver exactness, sub-sample timing, timing error vs the Cramer-Rao bound, end-to-end accuracy and ellipse calibration, labelling and pairing, out-of-range and blocked-path behaviour.

### Changed (visual revamp: "bench instrument" theme)
- One theme for everything (`scripts/theme.py`, Copper palette): demo page restyled as an instrument screen with IBM Plex type, graticule, copper drone boxes that snap on, a blinking alert lamp and anime.js entrance motion (vendored, MIT); README figures redrawn as manual-page figures; demo GIF re-recorded; demo waterfall recoloured from magma to a teal ramp. No result changed.
- Plotting moved into `scripts/figures.py`; `scripts/make_figures.py` redraws all figures from `results/*.json` without re-running anything (`tests/test_figures.py`).
- `scripts/make_demo_gif.py --browser PATH` records with any Chrome/Chromium, not only Edge.

### Added (social clip)
- `video/`: Remotion project for a 21 s 1080p clip (title, demo waterfall, three measured results, repo link).

### Added (FPGA detector, field conditions)
- `rtl/drone_detector.sv`: the whole detector in SystemVerilog, samples in and drone alert out, bit-exact with the new integer model `sentinel.detect_fx`. Fits an Artix-7 XC7A35T (38% of LUTs) and meets 100 MHz there, and 250 MHz on Kria K26 (estimated).
- `bench.field_scene` and `sim.Multipath`, `sim.LoRaWanGateway`: clock error, jitter, lost packets, fading, multipath, strong interferers and an ELRS-like LoRaWAN gateway.
- `scripts/run_detector.py` -> `results/detector_metrics.json`: final test on new scenes, clean and harsh. Harsh: 39 of 40 drone scenes caught, no false alerts in 620 s, 76% / 70% of bursts recognised with 1 / 2 drones (software detector: 66% / 59%).
- Steady signals are masked so a drone packet on top of one is still recognised.

### Changed (false alerts)
- New decision stage, the packet-clock tracker (`sentinel.classify.tracked`): no false alerts in 620 s of unseen drone-free traffic, where the previous classifier (boosting + clock gate) raised 111. Costs: one weak-signal drone scene of 40 missed, and 1-drone burst recognition 73% instead of 75%; with two drones it rises from 67% to 71%.
- Benchmark rebuilt on unseen scenes: 60 test scenes of 1 s and 300 drone-free scenes of 2 s (was 20 x 0.5 s and 40 x 0.5 s). The old 23 s of drone-free traffic had been too short to show how often the previous classifier raised false alerts.
- Demo data, page text and GIF regenerated with the tracker.

### Fixed (from independent M5 review)
- `scripts/health.py` now fails safe: a process exiting mid-pause no longer crashes the guard, a GPU sensor dropout keeps a pause (and stops the job if it lasts), limits and a 10-minute maximum apply during pauses, every drive the job uses is checked, and an interrupted guard stops the job. Tests in `tests/test_health.py`.
- Demo: waterfall shifted half a channel (62.5 kHz) to line up with its boxes; status announced only when it changes; opens on signals instead of a black screen when motion is reduced; load errors shown; note on per-class label accuracy.
- `detect` returns no detections, instead of raising, for captures shorter than one averaged frame.

### Added (M5, demo)
- `docs/img/demo.gif` at the top of the README, recorded from the demo page by `scripts/make_demo_gif.py`.
- `docs/index.html`: animated waterfall demo with detected bursts boxed and labelled as they end, link-alert status and an optional ground-truth overlay. Data from `scripts/export_demo.py` (real pipeline, unseen scene) in `docs/demo/`.

### Added (GPU path, PC health)
- Optional GPU detection chain (`uv sync --extra gpu`; pass a CuPy array to `channelize`): 40 ms per 0.5 s scene including the copy to the GPU, 31x the original CPU code, 13x real time, same bursts as the CPU path.
- `scripts/health.py`: wraps heavy runs, watching CPU, RAM, disk and GPU; pauses at 80 C GPU, stops before RAM/disk/GPU memory run out, refuses an unhealthy drive. Standing rule in `docs/WORKING-RULES.md`.

### Changed (speed pass)
- Detection chain 6.0x faster (2.4x real time on a 16-thread CPU), fixed-point model 5.8x, simulator 3.1x; cold rerun of all results 12 min -> 1.6 min. Detection and classification metrics byte-identical, golden hashes unchanged; bit-width loss figures moved by less than 0.0002 dB (single-precision FFT in the float reference). Timings vary a few percent per run; the README table is the latest. Details and rejected alternatives in the design log.
- `scripts/bench_speed.py` -> `results/speed.json` (and `speed_baseline.json` from commit 14edc5b); README Speed section and reproduce-everything commands.
- Results scripts run scenes in parallel processes (`sentinel.bench.pmap`).

### Added (M4, RTL channelizer)
- `rtl/`: SystemVerilog PFB channelizer (`pfb_channelizer.sv` top, `pfb_fir.sv`, `r2sdf_stage.sv`, `bitrev_reorder.sv`, `round_sat.sv`), AXI-Stream style, one sample per clock. Coefficient and twiddle ROMs in `rtl/mem/`, exported by `scripts/export_roms.py` from `sentinel.fixed`.
- `tb/channelizer_tb.py` + `tests/test_rtl.py`: cocotb tests, bit-exact against `channelize_fx` for a busy scene with input gaps and for full-scale saturating input. Icarus locally; Icarus and Verilator in a new CI job (OSS CAD Suite).
- `scripts/vivado_synth.tcl`, `scripts/collect_synth.py` -> `results/synth.json`: post-route utilization and estimated max clock for Artix-7 XC7A35T (106 MHz) and Kria K26 (254 MHz). README M4 section generated from it.
- cocotb added to the dev dependency group.
- From independent review: mid-block reset cocotb test; `tests/test_fixed.py` proves no 12-bit input can saturate the channelizer (the full-scale test had been wrongly described as saturating); Vivado clock constraint read before synthesis, Vivado version recorded in `results/synth.json`; CI lints the RTL with Verilator `-Wall`.

### Fixed (from independent M3 review)
- Fixed-point FFT used round-half-up and a slightly-below-one W=1 twiddle: small signals lost 0.15 dB with up to 0.5 dB ripple and a DC bias, which flattered fixed-point Pd. Now convergent rounding and exact trivial twiddles: gain error +0.02 dB, Pd identical to float.
- Near-far loss measured in the weak drone's cells only; Pd comparison over 6 seeds (120 bursts per SNR); sweep starts at 8 ADC bits.
- New tests: golden ROM/vector hashes, negative-tie rounding, bit reversal, gain and DC bias at realistic levels, saturation on both rails of I and Q.

### Added (M3, fixed point)
- `sentinel.fixed`: bit-exact integer model of the PFB channelizer (ADC quantization, integer polyphase FIR, radix-2 DIF FFT with per-stage scaling, round-half-up, saturation). Chosen config: 12-bit ADC at 48 dB headroom, 18-bit everything else, convergent rounding.
- `scripts/run_bitwidth_study.py` -> `results/bitwidth.json`, `docs/img/bitwidth.png`: SNR loss vs each word width, stopband rejection vs coefficient bits, ADC headroom with a +60 dB near-far pair, Pd float vs fixed.
- `tests/test_fixed.py`: integer FFT vs NumPy, wide fixed point vs float (< -60 dB error), default config loss < 0.1 dB, saturation instead of wrap on overload.
- README section generated from the bit-width results.

### Added
- Packet-clock gate on the learned classifier (`classify.gated`, new feature `clock_count`): false drone alerts in 23 s of drone-free traffic drop from 4 to 1; all 14 test drone scenes still alert (median 89 ms). Thresholds chosen by grouped cross-validation on training scenes only.
- Scene cache in `results/cache/` (gitignored): reruns of `run_classification.py` skip the DSP.
- README results table gains a third column for the gated model.

### Fixed (from independent M2 review)
- Burst recall is now counted per labelled ELRS burst (any overlapping detection classified as drone), not per detection fragment. Learned-model recall drops from 93% (per detection) to 81% (1 drone) and 79% (2 drones).
- Time to first alert only counts alerts triggered by real ELRS bursts, so a confuser false alert can no longer shorten it or mark a missed drone as found.
- Blob merging repeats until stable (bridging boxes join both neighbours); detection times corrected for the PFB group delay.
- Features ignore bursts still in progress when the current burst ends (strict causality).
- `scripts/update_readme_results.py` regenerates the README results section from `results/*.json`.

### Added (M2, classification)
- `sentinel.classify`: causal hop-pattern features, spec-based rules baseline, link-level alert logic.
- `sentinel.bench`: fixed benchmark scenes (30 train, 20 test, 40 drone-free) with 0-2 ELRS links among confusers.
- `scripts/run_classification.py` -> `results/classification_metrics.json`, `docs/img/confusion.png`: rules vs gradient boosting (scikit-learn), burst recall/precision, 2-drone recall, time to first alert, false alerts.
- README results section generated from the result files.
- `tests/test_classify.py`.

### Changed
- Detector uses hysteresis (seed Pfa 1e-6, grow 1e-4) and a power-profile bandwidth estimate; weak bursts no longer split into fragments. Noise-only false bursts rose from 0 to 3 per 40 s (documented in the design log).

### Added (M2, detection front end)
- `sentinel.dsp`: 256-channel critically sampled polyphase channelizer (golden model for the FPGA) and order-statistic CFAR detector with burst extraction (time, centre frequency, bandwidth, SNR, chirp sweep).
- `sentinel.metrics`: label matching for Pd and false-alarm scoring.
- `scripts/run_detection_metrics.py` -> `results/detection_metrics.json`, `docs/img/pd_vs_snr.png`: per-burst Pd vs SNR for four ELRS modes and false alarms on 40 s of noise.
- `tests/test_dsp.py`: channel placement and > 80 dB far-channel rejection, unit noise power, noise-only detections, burst extent for LoRa and GFSK, bandwidth separation of LoRaWAN vs ELRS.

### Fixed (from independent M1 review)
- Noise generated as float32 pairs viewed as complex64: peak memory for a 1 s, 32 MS/s scene drops from ~1.5 GB to the output size.
- Burst mixing done in complex64 in place; RFID envelope smoothing uses an O(n) moving average instead of `np.convolve`.
- LoRaWAN SF10 uplinks capped to the 400 ms US915 dwell limit (4.5% exceeded it before).
- Tests strengthened: telemetry slots checked by position, SNR calibration also at 32 MS/s and for GFSK, new label-vs-rendered-energy test, LoRaWAN dwell test (31 tests total).

### Added
- Band scene simulator `sentinel.sim` (milestone M1):
  - `waveforms`: phase-continuous LoRa frames (preamble, sync word, downchirps, payload) and 2-FSK/GFSK.
  - `emitters`: ExpressLRS FCC915 link in six modes (LoRa 25/50/100/200/250 Hz, GFSK 1000 Hz) with sync-led 40-hop blocks and drone telemetry replies; confusers LoRaWAN US915, UHF RFID reader, AMI meter, Z-Wave.
  - `scene.render`: AWGN, per-emitter carrier offset, per-burst SNR in its own bandwidth, ground-truth labels; wideband 32 MS/s and RTL-SDR 2.4 MS/s slice presets.
- `tests/test_sim.py` (25 tests): LoRa dechirp recovers symbols, hop blocks are sync-led permutations, cadence/dwell/telemetry per mode, FCC 15.247 occupancy, SNR calibration within 0.5 dB, occupied bandwidth, slice-mode band edges, reproducibility.
- `scripts/plot_scene.py` and `docs/img/scene.png`: waterfall of a mixed scene with ground-truth boxes.
- `docs/verified-specs.md`: ELRS FCC915 channel plan, hop-sequence structure and air rates read from ExpressLRS source (pinned commit); LoRaWAN US915, UHF RFID, AMI, Z-Wave confuser facts with sources; open items listed.
- GitHub Actions CI (`.github/workflows/ci.yml`): runs `uv sync --locked` and pytest on every push and PR, so tests run on GitHub instead of locally.
- Python project skeleton: `pyproject.toml` (NumPy, SciPy; pytest and matplotlib for dev), `src/sentinel` package, `uv.lock`, smoke tests (`uv run pytest`).
- Design log entries for the uv/src-layout choice and LF line endings.
- Project brief (`docs/BRIEF.md`), working rules (`docs/WORKING-RULES.md`), design log stub.
- README with scope, guardrails and planned pipeline.
- This changelog, and `.gitattributes` forcing LF line endings so Python, RTL and Vivado scripts diff cleanly across Windows and Linux.
- `.gitignore` covering Python, simulation output, Vivado scratch files and the local venv.
