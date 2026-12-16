# Design log

One entry per decision: date, decision, why, alternatives rejected.

## 2026-12-16: Python environment managed by uv, src layout
- **Decision:** `pyproject.toml` with a `src/sentinel` package, dependencies locked in `uv.lock`, a project-local `.venv` created by `uv sync`. Python 3.13.
- **Why:** uv was already installed, so nothing system-wide is touched. The lock file makes every result in the README reproducible on another machine with one command (`uv sync`). The src layout means tests import the installed package, not whatever happens to be in the working folder, which catches packaging mistakes early.
- **Rejected:** plain `pip` + `requirements.txt` (no lock of transitive versions, so numbers could drift); conda (heavy, slower, not needed for NumPy/SciPy); Python 3.14 (3.13 has wider wheel support for scientific and cocotb packages today).

## 2026-12-16: LF line endings via .gitattributes
- **Decision:** `* text=auto eol=lf` instead of Git's `core.autocrlf`.
- **Why:** RTL, Python and Tcl run on Windows now and possibly Linux/WSL later (Verilator). One rule in the repo applies to every clone, while autocrlf depends on each machine's settings.
