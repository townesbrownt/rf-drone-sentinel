# Project brief: RF counter-drone sentinel (written 2026-12-16)

## Pitch
Receive-only detector that finds and classifies frequency-hopping drone control links (ExpressLRS / TBS Crossfire style) in the US 902-928 MHz ISM band, separating them from the band's legitimate hoppers (smart meters, RFID readers, LoRaWAN), with a fixed-point FPGA polyphase channelizer verified bit-exact against a Python model.

## Why it matters
- Nov 2026: US Army (ARL, AUGUR SHIELD) contracted Xtremis for AI spectrum monitoring to detect drones that change their RF frequencies to evade conventional counter-drone sensors. https://thedefensepost.com/2026/11/20/us-army-xtremis-drone-detection/amp/
- Augur Shield is applied research on RF sensor networks + AI for drones whose comms change rapidly. https://www.armyrecognition.com/focus-analysis-conflicts/army/analysis-defense-and-security-industry/how-radio-frequency-detection-and-visual-identification-strengthen-counter-drone-defense
- FPGA radar/RF job postings (MatrixSpace, Harmattan AI, Actalent) ask for FFTs, channelization, digital down-conversion and detection on FPGA.
- Honest limit to state in the README: fiber-optic drones emit no RF, so RF detection is one layer, not the whole answer.

## Phases
1. Simulation only ($0, do first). Signals are synthetic, so this phase must be rigorous and realistic.
2. Real captures (optional, ~$40). An RTL-SDR v4 sees only ~2.4 MHz of the 26 MHz band at once: watch a slice and catch hops landing in it, or sweep. A 20 MHz SDR (Pluto/HackRF) is a later upgrade. Check current prices before recommending.

## Verified signal facts
- ExpressLRS 900 MHz: LoRa (and FSK) on Semtech SX127x radios; max packet rate 200 Hz at 900 MHz per the ExpressLRS GitHub README (Wikipedia says up to 1000 Hz on 915/868 in newer modes; reconcile from current docs). Hops on a packet-based interval.
- TBS Crossfire: 150 Hz max per oscarliang.com; channel plan and modulation not verified.
- FCC 47 CFR 15.247, 902-928 MHz FHSS: 20 dB bandwidth < 250 kHz -> at least 50 hop channels, average occupancy <= 0.4 s per 20 s; 20 dB bandwidth >= 250 kHz -> at least 25 channels, <= 0.4 s per 10 s; max 20 dB bandwidth 500 kHz. Power: 1 W with >= 50 channels, 0.25 W with 25-49. https://www.law.cornell.edu/cfr/text/47/15.247

## Not yet verified (check first)
- ELRS FCC915 hop table. From memory only: 40 channels, 903.5-926.9 MHz (~600 kHz spacing). Confirm in ExpressLRS source `src/lib/FHSS/FHSS.cpp` (github.com/ExpressLRS/ExpressLRS). Also LoRa spreading factor / bandwidth per packet rate, and sync-packet behavior.
- Confuser emitters and their real hop/dwell behavior: AMI smart meters, UHF RFID readers (FHSS 902-928), LoRaWAN US915, Z-Wave. Find public specs before simulating.
- Write findings to `docs/verified-specs.md` with a source link for each fact.

## Architecture
1. Band scene simulator (Python/NumPy): complex baseband, configurable sample rate (wideband ~28-32 MS/s covering 902-928, plus a 2.4 MS/s RTL-SDR slice mode); LoRa chirp and FSK burst generators; ELRS-like and Crossfire-like hoppers at several packet rates; confusers; AWGN, frequency offset, optional multipath; ground-truth labels (emitter, channel, start, stop).
2. Polyphase filter-bank channelizer golden model, floating point then fixed point.
3. Detection: per-channel energy detection with a CFAR-style adaptive threshold, then burst extraction (time, channel, duration, power, bandwidth).
4. Hop-pattern features: dwell time, inter-burst cadence, channel set and spacing, revisit statistics, bandwidth / chirp signature.
5. Classifier: rules baseline first, then a small learned model (gradient boosting); emitter association when several hoppers overlap.
6. Metrics: Pd vs SNR, false alarms per hour, time to first detection, confusion matrix including confusers, performance with 2+ simultaneous drones.
7. RTL: SystemVerilog PFB channelizer (polyphase FIR + FFT, AXI-Stream in/out), cocotb tests bit-exact vs the fixed-point model in Icarus and Verilator; Vivado synthesis for Kria K26 and/or Artix-7 with LUT/DSP/BRAM and Fmax.
8. Demo: GitHub Pages page with an animated waterfall, detected bursts outlined and labeled; README plots; a 20-30 s screen-recording clip for X / LinkedIn; optional interview slide deck.

## Milestones / definition of done
- M1: repo skeleton, `docs/verified-specs.md`, simulator with labels and unit tests.
- M2: floating-point pipeline end to end, with metrics on a fixed set of benchmark scenes.
- M3: fixed-point model and bit-width study (SNR loss vs bits).
- M4: RTL channelizer, bit-exact cocotb tests passing in Icarus and Verilator; synthesis numbers from Vivado.
- M5: demo page, README with real numbers, clip; independent review by a fresh agent; all README numbers re-run and checked.
- Later: RTL-SDR captures (phase 2).

## Planning home
Planning notes live in the claude.ai project "EE Project Updates" (doc `claude/project-c-rf-drone-sentinel.md`). If plans change there, Townes will update this file.
