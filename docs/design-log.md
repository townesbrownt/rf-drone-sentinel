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
