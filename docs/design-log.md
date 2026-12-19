# Design log

One entry per decision: date, decision, why, alternatives rejected.

## 2026-12-16: Python environment managed by uv, src layout
- **Decision:** `pyproject.toml` with a `src/sentinel` package, dependencies locked in `uv.lock`, a project-local `.venv` created by `uv sync`. Python 3.13.
- **Why:** uv was already installed, so nothing system-wide is touched. The lock file makes every result in the README reproducible on another machine with one command (`uv sync`). The src layout means tests import the installed package, not whatever happens to be in the working folder, which catches packaging mistakes early.
- **Rejected:** plain `pip` + `requirements.txt` (no lock of transitive versions, so numbers could drift); conda (heavy, slower, not needed for NumPy/SciPy); Python 3.14 (3.13 has wider wheel support for scientific and cocotb packages today).

## 2026-12-16: LF line endings via .gitattributes
- **Decision:** `* text=auto eol=lf` instead of Git's `core.autocrlf`.
- **Why:** RTL, Python and Tcl run on Windows now and possibly Linux/WSL later (Verilator). One rule in the repo applies to every clone, while autocrlf depends on each machine's settings.

## 2026-12-16: Specs come from ELRS source code, pinned to a commit
- **Decision:** ExpressLRS channel plan, hop structure and air rates are taken from the firmware source at a fixed commit, not from wikis or forum posts.
- **Why:** The code is the ground truth for what the radio does, and pinning the commit means the numbers can be re-checked later even if master changes. It also resolved the brief's 200 Hz vs 1000 Hz conflict: SX127x hardware tops out at 200 Hz LoRa, and 1000 Hz is a GFSK mode on newer LR1121 radios.
- **Notable finding:** the sync channel (915.5 MHz) leads every 40-hop block. That periodic revisit is a public, explainable feature for the classifier.
- **Guardrail:** only timing and channel structure are used. Nothing reproduces the PRNG to predict or follow a specific link.

## 2026-12-16: Cover both ELRS radio generations (Townes's call)
- **Decision:** Simulate SX127x LoRa modes (25-200 Hz) and LR1121 modes (250 Hz LoRa SF5, 1000 Hz GFSK 300 kbps).
- **Why:** A detector tuned only to LoRa chirps would miss the newest, fastest ELRS hardware. Covering both shows the features (cadence, dwell, channel grid, sync-channel revisit) generalise across modulations. Real-hardware demo is a stretch goal for later.

## 2026-12-16: Simulator built from instantaneous frequency
- **Decision:** Every waveform is an instantaneous-frequency array integrated into phase (`to_iq`). LoRa = cyclically shifted linear chirps with preamble, sync word and 2.25 downchirps; FSK/GFSK = (Gaussian-filtered) NRZ times deviation.
- **Why:** Phase stays continuous like a real VCO-based radio, so spectra have realistic sidelobes instead of splice clicks. One mechanism covers chirps and FSK. The dechirp test recovers payload symbols exactly, which proves the chirp math.
- **Rejected:** Pre-computed templates resampled to fs (resampling artefacts, more code); per-emitter sample rates mixed later (needs a resampler; deferred until profiling says it matters).

## 2026-12-16: SNR defined in each burst's own bandwidth, noise at unit power
- **Decision:** Complex AWGN with unit total power (N0 = 1/fs). A burst with SNR S in bandwidth B gets power S*B/fs.
- **Why:** The same SNR means the same detectability whether the capture is 32 MS/s wideband or a 2.4 MS/s RTL-SDR slice, and it matches how a per-channel detector sees the signal. A test measures in-band SNR on rendered bursts to within 0.5 dB.
- **Rejected:** SNR over the full capture bandwidth (a 500 kHz burst would need 18 dB more power at 32 MS/s to have the same "SNR", which makes Pd-vs-SNR plots meaningless).

## 2026-12-16: Out-of-band bursts dropped, not aliased
- **Decision:** In RTL-SDR slice mode, bursts outside +/- fs/2 are skipped and unlabeled.
- **Why:** A real SDR's anti-alias filter removes them. Labels then only contain what the receiver could see, so Pd is not penalised for impossible detections. Bursts straddling the edge are also dropped (shortcut; edge hops are rare at 2.4 MS/s vs 600 kHz spacing).

## 2026-12-16: Modelling shortcuts (to revisit if a metric depends on them)
- ELRS 8-channel and DVDA variants and the 5 s connected sync packet not modelled; sync-channel structure is.
- Hop sequence uses NumPy's PRNG, not ELRS's: structure only, never a real link's sequence (guardrail).
- GFSK BT=0.5 for ELRS 1000 Hz is assumed. AMI grid/dwell and RFID command timing are assumptions flagged in verified-specs.md.
- Crossfire not yet modelled (channel plan unverified). Multipath not yet added (brief lists it as optional).
- LoRa chirps keep ~97.7% of energy inside the nominal 500 kHz; the spectral test uses a 97% bound for that reason.

## 2026-12-16: Channelizer = critically sampled 256-channel PFB, 8 taps per branch
- **Decision:** 32 MS/s split into 256 channels of 125 kHz (output 125 kS/s each), Kaiser (beta 7) prototype of 2048 taps, implemented as fold-then-FFT (weighted overlap-add). Prototype scaled so white noise has unit power per channel.
- **Why:** 125 kHz bins are the coarsest that still tell a 125 kHz LoRaWAN uplink (1 bin) from a 500 kHz ELRS burst (4 bins), which is a key classifier feature. M = 256 is a power of two, so the FPGA FFT is a standard radix-2 core. Critical sampling keeps the output rate equal to the input rate, the cheapest option in hardware. Measured: a tone 1 channel away is down 78 dB, anything further is down > 80 dB.
- **Rejected:** 2x oversampled PFB (no channel-edge aliasing, but double the FFT rate and output bandwidth; our bursts span several bins so edge loss is tolerable); plain FFT/STFT with no polyphase filter (-13 dB sidelobes, strong signals would leak across the whole band); 128 channels (250 kHz bins cannot separate 125 kHz from 500 kHz cleanly).

## 2026-12-16: Detector = order-statistic CFAR across frequency, then blob extraction
- **Decision:** Average |Y|^2 over 8 channel samples (64 us frames). Noise floor per cell = median of 33 neighbouring channels in the same frame. Threshold factor from the Gamma(8) noise distribution for Pfa = 1e-6 per cell. Hits are closed with a 3x3 element, grouped into 8-connected blobs, blobs that overlap in frequency and are <= 2 frames apart are merged, and blobs shorter than 2 frames are dropped.
- **Why:** The median over frequency adapts to band ripple and a real SDR's uneven noise floor, ignores a few occupied channels, and needs no history, so it maps to a sliding sorter in hardware. The merge step exists because a slow LoRa chirp (SF9: 1 ms per symbol) jumps from the top to the bottom of its band once per symbol, which breaks 8-connectivity; without it one 30 ms packet became 30 detections.
- **Rejected:** CFAR over time per channel (an RFID reader parked on a channel for 0.4 s would raise its own floor); cell-averaging CFAR (one strong neighbour inflates the floor and masks weak bursts).

## 2026-12-16: Per-burst Pd and false alarms measured, with an upper bound
- **Decision:** Pd = fraction of labelled bursts overlapped (time within one frame, frequency extents) by a detection. False alarms counted on noise-only scenes; when the count is small the 95% Poisson upper bound per hour is reported too.
- **Why:** A count of zero over 40 s does not mean zero per hour. Quoting the bound keeps README numbers honest.

## 2026-12-16: Hysteresis detection and profile-based bandwidth
- **Decision:** Seeds at Pfa 1e-6 per cell, grown through cells above a Pfa 1e-4 threshold. Bandwidth = channels whose burst-average excess power is within 6 dB of the strongest channel.
- **Why:** With a single threshold, a confuser at 3-8 dB flickered across it and one 40 ms LoRaWAN uplink became 10-20 detections, which wrecked duration features. Hysteresis is the classic fix (same idea as Canny edges). Growth also picked up PFB edge leakage in neighbouring channels, so a 125 kHz uplink measured 375-500 kHz; the power-profile rule restores 125-250 kHz.
- **Cost, measured:** false alarms on pure noise rose from 0 to 3 in 40 s (270/h, 95% bound 700/h) because grown blobs pass the 2-frame minimum more often. Single false bursts cannot raise a drone alert (next entry).
- **Known limit:** weak narrowband confusers still fragment in busy scenes. Next fix if it matters: a second, slower detection path (about 1 ms averaging) for narrowband emitters.

## 2026-12-16: Causal hop-pattern features, two classifiers, link-level alerts
- **Decision:** Features per detection use only detections from the previous 250 ms: duration, bandwidth, chirp sweep, SNR, count of similar bursts (same bandwidth class, duration within 40%), distinct channels among them, fraction on the same frequency, cadence regularity (intervals near integer multiples of the median), and closeness to the fixed Z-Wave channels. A drone alert needs 3 drone-classified bursts on 2+ channels within 250 ms.
- **Why:** Causal features mean the answer is available when the burst ends, so time-to-first-detection is honest and the logic could run in streaming firmware. 250 ms covers three hops of the slowest ELRS mode (80 ms dwell). The alert rule turns per-burst errors into a link-level decision, which is what an operator acts on.
- **Two classifiers:** a hand-written rule (wide, short, numerous, multi-channel, clock-regular) with thresholds taken from the specs, and scikit-learn HistGradientBoosting trained on 30 scenes and tested on 20 different ones plus 40 drone-free scenes.
- **Measured tradeoff (results/classification_metrics.json):** gradient boosting finds far more drone bursts (93% vs 57%) and alerts faster (median 46 ms vs 180 ms) but raised 6 false alert episodes in 23 s of drone-free traffic; the rules raised none. Neither is "the answer" yet; the README shows both.
- **Rejected:** non-causal features using the whole capture (better numbers, but not deployable and would inflate TTFD claims); deep learning on spectrogram patches (needs far more data, is harder to explain, and does not map to the FPGA story).

## 2026-12-16: Metric definitions tightened after independent review
- **Burst recall per labelled burst, not per detection:** the first version divided by detections, so missed bursts vanished from the denominator and fragmented bursts counted several times. Correct definition dropped learned-model recall from 93% to 79-81%. Interview point: always define the denominator.
- **Time to first *correct* alert:** alerts triggered only by confuser bursts no longer count toward TTFD.
- **README numbers are generated** by `scripts/update_readme_results.py`, never typed.

## 2026-12-16: Physical "packet clock" gate on the learned model to cut false alerts
- **Problem:** gradient boosting raised 4-6 false drone alerts in 23 s of drone-free traffic. Diagnosis: every falsely flagged burst was a smart-meter or LoRaWAN fragment, narrow and with irregular timing (median cadence score 0.15 vs 0.97 for ELRS).
- **Decision:** a burst counts as a drone only if the model says so **and** it shows a packet clock: either the similar bursts in the last 250 ms keep a regular cadence (score >= 0.5), or at least 2 of them sit on multiples of this burst's own clock, measured from the previous packet on the same channel (`clock_count >= 2`). ELRS sends 2-4 packets per hop, so that gap is the packet interval.
- **Why the second test:** the first version used cadence alone, and with two drones interleaved the shared cadence looks irregular; recall with 2 drones fell to 48% on the test set. Checking each burst against its own clock fixes that.
- **How thresholds were chosen:** 5-fold cross-validation grouped by scene, on training scenes only. Cross-validation predicted 0 false alerts and ~91% recall. On the held-out test scenes the result was 1 false alert in 23 s, 71% / 64% burst recall (1 / 2 drones), all 14 drone scenes alerted, median 89 ms to alert. The gap between CV and test is reported, not tuned away: retuning on the test scenes would make the test numbers meaningless.
- **Honest takeaway for interviews:** a physics-based check (radios that hop on a fixed packet clock) is what makes the learned model trustworthy; neither part alone is good enough. Remaining open work: more and longer training scenes to close the CV-to-test gap.

## 2026-12-17: Fixed-point channelizer word widths (M3)
- **Decision:** 12-bit ADC with full scale 48 dB above the noise RMS; 18-bit coefficients, FIR output, FFT data and twiddles; radix-2 decimation-in-frequency FFT that halves the signal every stage (8 stages = 1/256); round-half-up `(x + 2^(s-1)) >> s` and saturation at every stage output. Measured loss vs float (after the review fixes below): 0.018 dB on a busy scene, 0.019 dB in the weak drone's cells next to a +60 dB drone; Pd identical to float at -3, 0 and +3 dB over 120 bursts each.
- **Why each width (results/bitwidth.json, others held wide):**
  - FFT data is the critical word: 16 bits loses 0.12 dB, 18 bits 0.008 dB (this sweep narrows the FIR output to the same width, since the FFT word must hold it). 18 matches the DSP48E2 B port, so it costs no extra DSP slices.
  - FIR output needs 14 bits (0.003 dB); 18 is used so it feeds the FFT word without a shift.
  - Coefficient bits add almost no noise; they set stopband rejection, which plateaus at -88 dB from 14 bits (the Kaiser prototype's own limit). 18 bits is free in the DSP48 and fills a BRAM18 exactly (2048 x 18).
  - Twiddles: 10 bits is already lossless at this FFT size; 18 keeps one multiplier format.
  - ADC: 12 bits loses 0.01 dB. The headroom plot is the interesting one: full scale must sit >= 42 dB above the noise to pass a +60 dB nearby drone without clipping (clipping costs 30-40 dB everywhere), yet more headroom pushes weak signals into quantization noise. A 12-bit ADC has a wide sweet spot (42-54 dB); an **8-bit RTL-SDR has none** (best case 0.7 dB), which matters for phase-2 captures.
- **Why DIF radix-2 with per-stage 1/2 scaling:** it never overflows a growing word, maps one-to-one onto a streaming R2SDF pipeline or a memory-based butterfly, and its arithmetic order is fully defined, which is what makes bit-exact RTL comparison possible.
- **Rejected:** block floating point (better dynamic range but data-dependent exponents complicate the CFAR and the bit-exact test); unscaled FFT with 26-bit words (no DSP48 benefit, more BRAM).
- **Fixed after independent review:**
  - Rounding is now convergent (ties to even), not round-half-up, and the trivial twiddles W=1 and W=-j are applied exactly (pass-through / swap in hardware). Before, the ROM's largest code (1 - 2^-17) plus half-up rounding shrank small signals and biased DC: noise came out 0.15 dB low with up to 0.5 dB channel-to-channel ripple, which lowered the CFAR floor and made fixed point look *better* than float at -3 dB. Now the gain error is +0.02 dB and Pd matches float exactly. Lesson: a quantization study must check gain and bias, not only added noise.
  - Near-far loss is measured only in the weak drone's cells (it was averaged over the whole band, which diluted damage).
  - Output noise sits near 11 LSB in an 18-bit word. The unused ~80 dB is deliberate: it is the in-channel room for the strong nearby drone.
- **Known limit:** both near-far emitters are constant-envelope. An emitter with a high peak-to-average ratio (OFDM video, 10+ dB) needs about 10 dB more ADC headroom, or AGC. 48 dB leaves only ~6 dB above the +60 dB LoRa peak.
- **Golden vectors:** `tests/test_fixed.py` freezes hashes of the coefficient ROM, twiddle ROM and one input/output vector. The RTL will be checked against the same model, and any change to the spec has to be made on purpose.

## 2026-12-17: RTL channelizer architecture (M4)
- **Decision:** `rtl/pfb_channelizer.sv` = polyphase FIR -> 8 radix-2 single-path delay-feedback (R2SDF) FFT stages -> ping-pong bit-reversal buffer. One complex sample per clock in and out, AXI-Stream style (`tvalid`/`tdata`, channel index in `tuser`, `tlast` on channel 255). Every stage carries a valid bit with its data, so gaps in the input stream just pass through.
- **FIR:** the 256 branches share one set of 8 multipliers per I/Q, because one input sample touches exactly one branch. Each branch needs the same position from the last 7 blocks, kept in 7 history RAMs (256 deep, I and Q packed). Each sample reads all 7 at address m and writes them back shifted by one block. Coefficients sit in 8 ROMs exported from the Python spec by `scripts/export_roms.py`. Output is held back until 7 blocks of history exist, matching the model's frame 0.
- **Why R2SDF:** a streaming FFT at one sample per clock with the fewest multipliers (one complex multiplier per stage, and none in the last two, where the twiddles are only 1 and -j). Its arithmetic is exactly the model's DIF butterfly order, so bit-exact matching is natural. A memory-based (in-place) FFT would use fewer DSPs but needs several clocks per sample or more RAM ports; at 32 MS/s the streaming design has margin to spare.
- **Rounding block:** `round_sat.sv` implements the spec's convergent shift and saturation once, used by the FIR and every FFT stage, so the rule lives in one place like `sentinel.fixed.rshift_round`.
- **Verification:** cocotb (`tb/channelizer_tb.py`) drives the RTL and compares every output word with `channelize_fx`: a busy ELRS + LoRaWAN scene with 30% random input gaps, full-scale random input (first blocks at the rails), and a reset 3.5 blocks into a stream with `tvalid` high. Also checks `tuser` counts 0..255 and `tlast`. First run failed on every word: a part-select of a signed array is unsigned in SystemVerilog, so the FIR multiply was unsigned; fixed with `$signed`. Icarus runs locally; Verilator lints clean with `-Wall` here and simulates in CI on Linux (no C++ toolchain on this Windows PC). CI fails, rather than skips, if a simulator is missing.
- **Timing fix:** the first build summed the 8 FIR products in one clock; Vivado chained five DSP adders and reached only about 80 MHz on Artix-7 (that run's report was not kept). Splitting the sum into two registered levels (pairs, then the four pair sums) costs one cycle of latency and 4 DSPs (40 -> 44) and meets 100 MHz. The new critical path is the twiddle multiply plus rounding in FFT stage 4; pipelining it is the next step if a faster clock is ever needed.
- **Synthesis (results/synth.json, `scripts/vivado_synth.tcl` + `scripts/collect_synth.py`):** post-route, out of context. The clock constraint is read before synthesis so synthesis is timing-driven. Artix-7 XC7A35T-1 at 100 MHz: 3141 LUTs, 1331 registers, 44 DSPs, 6.5 BRAM tiles, est. 106 MHz. Kria K26 at 250 MHz: 2934 LUTs, 44 DSPs, est. 254 MHz. "Estimated max clock" scales the worst path's delay from the run at the target clock; it is an estimate, not a separate run at that frequency.
- **Shortcut, stated honestly:** `s_axis_tready` is tied high and there is no output back-pressure. The design always accepts a sample per clock, which is fine for an ADC feed, but a downstream block that stalls would lose data. Adding a skid buffer and output FIFO is the upgrade if this ever feeds DMA.
- **Saturation is unreachable, and that is now proven, not assumed (found by the independent review):** the full-scale test had been described as driving saturation, but instrumenting the model showed zero clamps. The reason is structural: the FIR shift leaves the worst branch at 101k of 131k, and every FFT stage output has complex magnitude no larger than its inputs' average, so the stage-1 worst case (130.4k, in a 131.07k rail) bounds the whole FFT. `tests/test_fixed.py` asserts that bound. The clamp logic in `round_sat.sv` stays as a guard for other configurations (narrower words or a larger FFT).
- **Rejected:** Xilinx FFT IP (not portable to Icarus/Verilator, and hides the arithmetic that the bit-exact test is supposed to prove); radix-2^2 SDF (fewer general multipliers, but harder to explain and to match to the radix-2 model, for DSPs this design does not need to save).

## 2026-12-17: Speed pass (before the demo)
- **Goal and measurement:** Townes asked for roughly 50x. Measured with `scripts/bench_speed.py` per stage, and by timing a cold rerun of every results script, on the old commit (14edc5b) and after. Every change had to leave results unchanged: metrics JSON byte-identical, fixed-point golden hashes unchanged. (The bit-width study's float reference is the exception: its loss figures moved by less than 0.0002 dB.)
- **What was tried, per hot spot, and what was kept:**
  - CFAR noise floor (a 33-channel median, 90% of detection time): scipy 2-D median 705 ms; 1-D `axes=` median 692 ms (no gain); NumPy sliding-window median 734 ms; **the same scipy median over 256-frame chunks on a thread pool, 56 ms (kept, exact)**. Rejected: a cheaper floor estimator (mean or decimated median); faster but it changes every detection.
  - Float channelizer: NumPy FFT (complex128) 148 ms; scipy.fft complex64 with all cores 43 ms; **fold + FFT + fftshift fused per 256-frame chunk on the thread pool, 56 ms for the whole channelizer (was 403)**. Chunk size swept 32-4096: 256 is best (working set stays in cache; smaller chunks pay Python overhead). The FFT is now single precision; detections are unchanged.
  - Simulator: complex exponentials were half the time. complex128 `exp` 128 ms per 4 M samples; float32 cos/sin of the raw phase 53 ms; **float32 cos/sin after wrapping the float64 phase to [-pi, pi], 27 ms, 2e-7 rad error (kept)**. Carrier mixing now multiplies one 4096-sample block by one phase step per block instead of evaluating cos/sin per sample. LoRa chirps copy rows of a precomputed table instead of a float modulo per sample (identical values).
  - Fixed-point model: convergent rounding rewritten as one add and shift (`(x + half - 1 + ((x >> s) & 1)) >> s`, checked equal to the old form on 1 M values), FFT stages write into preallocated arrays instead of `np.stack`, and frames run in 512-frame chunks on the thread pool. Bit-exact: the golden hashes and the RTL cocotb tests still pass.
  - Results scripts: scenes run in 8 worker processes (`sentinel.bench.pmap`), each with its share of the cores. 4, 8, 12 and 16 workers measured: 67, 56, 61 and 60 s for the classification rerun. It stops scaling because rendering a 16 M-sample scene is memory-bandwidth bound (a scene that takes 1.7 s alone takes ~4 s with 8 running).
- **Measured result:** detection chain 1.24 s -> 0.21 s per 0.5 s scene (6.0x), now 2.4x faster than real time (was 0.40x). Fixed-point model 5.8x, simulator 3.1x. Cold rerun of all results: 722 s -> 97 s (7.4x); with the scene cache warm the classification script takes 12 s.
- **Why not 50x on the CPU:** the remaining time is the exact median and memory bandwidth. Reaching 50x needs either a different noise-floor estimator (changes the detector and every number) or the GPU (an RTX 4070 SUPER is in this PC; CuPy has FFT and median filters). Both are open options, not done.

## 2026-12-17: Optional GPU detection path, and PC health guard
- **Decision:** `channelize` and `detect` accept a CuPy array and then run on the GPU (optional `gpu` extra, `cupy-cuda13x[ctk]`); the CPU path stays the default and the only one CI tests. The polyphase fold is one small CUDA kernel (one thread per output sample, same summation order as the CPU), the FFT is cuFFT, and the power, median noise floor, thresholds, closing and labelling use `cupyx.scipy.ndimage`. Only the per-burst extraction runs on the CPU.
- **Tried:** the same NumPy-style fold on the GPU (8 full-array passes) took 12.7 ms; the kernel takes 1.9 ms including the FFT.
- **Measured (`scripts/bench_speed.py --gpu`, RTX 4070 SUPER):** detection chain 40 ms per 0.5 s scene including the 7 ms copy of the capture to the GPU: 31x the original CPU code, 13x faster than real time. Same bursts as the CPU path (`tests/test_dsp.py`); burst SNRs differ by ~1e-6 dB from float rounding.
- **What is left:** ~12 ms of per-burst bookkeeping in Python and ~11 ms of transfers. Pinned memory, CUDA streams that overlap one scene's copy with the previous scene's extraction, or moving extraction onto the GPU would push further; not done because the chain already runs 13x real time.
- **PC health (Townes's standing rule):** `scripts/health.py` wraps every heavy run. It samples CPU load, RAM, free disk and GPU temperature, power, load and memory every 2 s, pauses the job at 80 C GPU until it cools to 70 C, stops it before RAM (90%), disk (5 GB) or GPU memory (90%) run out, and refuses to start on a drive Windows does not report Healthy. CPU temperature is not readable on this PC without a vendor sensor driver, so CPU load is watched and worker processes are capped at 8 of 16 threads. The highest readings during the GPU benchmarks were 46 C and 46 W (limit 220 W), sampled every 2 s; the GPU bursts last well under a second, so brief power peaks between samples are not captured.
- **Guard made fail-safe after independent review:** the first version could crash if a process exited while being paused (leaving the job unwatched), resumed a hot job if the GPU sensor failed to answer once, skipped the RAM and disk checks during a pause, and only checked the repo's drive. Now a missing reading keeps the pause and five in a row stop the job, all limits plus a 10-minute maximum apply during a pause, the repo, temp, system and tool drives are all checked, sampling is about twice a second, and if the guard itself dies the job is stopped. Lesson: a safety monitor has to be tested on its failure paths, not only on a healthy run.

## 2026-12-17: Demo page (M5)
- **Decision:** a static page (`docs/index.html`, no libraries, served by GitHub Pages from `docs/`) that plays one simulated second in slow motion: a scrolling waterfall of the whole band, each burst boxed when it ends (the moment the causal classifier can first label it), drone bursts in red, a link-status panel that turns to "Drone control link" when the alert rule fires, and an optional ground-truth overlay.
- **Honesty of the demo:** `scripts/export_demo.py` runs the real pipeline on a scene seed in no train/test set (two ELRS links plus all confusers), with the gated gradient-boosting model trained on the training scenes. Nothing is hand-placed. In this scene: 681 detections, 189 called drone of which 188 are drone, first alert 52 ms after the first drone packet. Those numbers are one scene, not the benchmark; the README tables remain the measured results.
- **Waterfall image:** the detector's 64 us power average, peak-held over ~1 ms rows so 0.7 ms FSK packets stay visible, 0-30 dB over the median noise, one PNG (~290 kB) instead of shipping raw IQ.
- **Rejected:** a video (not inspectable, large), a plotting library (a 200-line canvas page has no dependencies and loads instantly).

## 2026-12-18: Packet-clock tracker replaces the learned classifier as the decision stage
- **Problem:** the old benchmark had 23 s of drone-free traffic and 1 false alert. On 300 s of new drone-free tuning traffic the same classifier raised 56: the short test hid the real rate.
- **Cause:** its clock gate took the packet interval from the data (the gap between two similar bursts). With enough random bursts, some pair always defines a "clock" that a few others happen to fit.
- **Fix:** use only the packet intervals ExpressLRS publishes. For each mode, keep bursts of that mode's length and bandwidth, count how many earlier ones sit on this burst's packet grid (+/-80 us), and compute the binomial probability of that many landing there by chance. Call it a drone below 1 in 10,000 per test and with 2+ channels. The evidence threshold means the same thing in quiet and busy bands, which a plain count does not.
- **Choosing the threshold:** on tuning scenes only (seeds 2000-2059 and 3000-3149). 1 in 100 gave 2 false alerts in 300 s, 1 in 1,000 gave none; 1 in 10,000 was chosen for margin at a cost of about 0.2 points of burst recognition.
- **Training scenes** (seeds 1000-1119) were used to measure how ELRS bursts look to the detector, which set the length and bandwidth windows, and to study missed bursts.
- **Final test:** run once, on seeds used for nothing else (5000-5059, 6000-6299). Numbers are in the README.
- **The miss:** test scene 5026, a 250 Hz link at 1 dB SNR whose 3.2 ms packets break into ~0.6 ms fragments, so none has the right length. Not tuned on. The fix belongs in the detector (joining fragments), not in the threshold.
- **Where the other missed bursts go:** on training scenes most are collisions with another emitter in the same channel, which merges or cuts the boxes.
- **Rejected:** "old classifier OR tracker" (recovers a few bursts, keeps all 56 false alerts); more training data for the learned model (still no physical reason to reject a lucky pattern). Gradient boosting stays as a baseline and to name non-drone bursts in the demo.
- **Limits:** only finds the packet formats it knows. A non-drone device sending 250-750 kHz wide packets of the same length on a matching clock would fool it, and the simulator has none. The simulator and tracker share one timing table (`ELRS_MODES`, from the ExpressLRS source), so recognition figures are best case. Simulated clocks have no drift; 80 us tolerates 320 ppm over the 250 ms window.
- **Demo scene with the tracker:** 182 bursts called drone, 181 correctly (189 and 188 before).
