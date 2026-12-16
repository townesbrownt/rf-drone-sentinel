# rf-drone-sentinel

Receive-only detector for frequency-hopping drone control links (ExpressLRS / TBS Crossfire style) in the US 902-928 MHz ISM band. It separates them from the band's legitimate hoppers (smart meters, RFID readers, LoRaWAN) and runs the front end on an FPGA: a fixed-point polyphase channelizer verified bit-exact against a Python model.

> Status: early development. No results yet. Every number that appears in this README will come from a script in this repo that anyone can re-run.

## Scope
- Detection and characterization only. Nothing here transmits, jams, or decodes control payloads.
- Signals are synthetic first (simulation phase), real RTL-SDR captures later.
- Honest limit: fiber-optic-guided drones emit no RF, so RF detection is one sensor layer, not a complete counter-drone answer.

## Planned pipeline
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

## Quick start
```
uv sync
uv run pytest
```
