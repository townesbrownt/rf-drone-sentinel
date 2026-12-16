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
