# Changelog

All notable changes to this project. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow the milestones in `docs/BRIEF.md`.

## [Unreleased]

### Added
- `docs/verified-specs.md`: ELRS FCC915 channel plan, hop-sequence structure and air rates read from ExpressLRS source (pinned commit); LoRaWAN US915, UHF RFID, AMI, Z-Wave confuser facts with sources; open items listed.
- GitHub Actions CI (`.github/workflows/ci.yml`): runs `uv sync --locked` and pytest on every push and PR, so tests run on GitHub instead of locally.
- Python project skeleton: `pyproject.toml` (NumPy, SciPy; pytest and matplotlib for dev), `src/sentinel` package, `uv.lock`, smoke tests (`uv run pytest`).
- Design log entries for the uv/src-layout choice and LF line endings.
- Project brief (`docs/BRIEF.md`), working rules (`CLAUDE.md`), design log stub.
- README with scope, guardrails and planned pipeline.
- This changelog, and `.gitattributes` forcing LF line endings so Python, RTL and Vivado scripts diff cleanly across Windows and Linux.
- `.gitignore` covering Python, simulation output, Vivado scratch files and the local venv.
