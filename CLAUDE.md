# rf-drone-sentinel

Receive-only detector for frequency-hopping drone control links in the US 902-928 MHz band, with a fixed-point FPGA polyphase channelizer verified bit-exact against a Python model. Portfolio project for Townes Brown-Tomas (EE, Texas State, Dec 2026; GitHub `townesbrownt`), aimed at defense FPGA / embedded / RF roles.

The full project brief (goals, verified specs, architecture, milestones) is imported below. Read it before starting work.

@docs/BRIEF.md

## How to work in this repo
- Start each session by checking `docs/design-log.md` and the milestone list in the brief, then say which milestone you are on.
- Record every design decision and tradeoff in `docs/design-log.md` (what, why, alternatives rejected). Townes must be able to defend each one in an interview, so explain choices plainly.
- Python golden models first, then RTL. Every RTL block gets cocotb tests that compare bit-exact against the fixed-point Python model.
- Never invent numbers for the README. Every figure (Pd, false alarms, LUTs, Fmax) comes from a script in the repo that can be re-run.
- Before calling a milestone done, run the full test suite and have a fresh subagent review the diff for bugs.

## Guardrails
- Receive-only. Do not write code that transmits, jams, takes over, or decodes/decrypts control payloads. Detection and characterization only.
- Use textbook, public DSP techniques and synthetic or self-captured data.

## Local environment (Townes's Windows PC)
- Check what is installed before assuming (python, pip, iverilog, verilator, cocotb, git). Ask Townes before installing system software. If Verilator is a problem on native Windows, propose WSL2 Ubuntu.
- Vivado / Vitis 2026.2 is installed at `D:\AMDDesignTools\2026.2\` with Artix-7, Spartan-7, Zynq-7000, Zynq UltraScale+ and Kria devices (free license). Synthesis can run here in batch mode (`vivado -mode batch -source scripts/vivado_synth.tcl`); target Kria K26 and/or Artix-7 xc7a35t.
- Townes's earlier project files live under `B:\ClaudeFiles`. The finished SystemVerilog processing engine (`townesbrownt/systemverilog-processing-engine`) shows his house style for RTL and tests.
- **Standing rule (Townes): protect the PC.** Run every heavy job (results scripts, GPU work, benchmarks, Vivado, long simulations) through `uv run python scripts/health.py -- <command>`, which watches CPU load, RAM, free disk, drive health and GPU temperature/power/memory, pauses the job if the GPU reaches 80 C and stops it before RAM, disk or GPU memory run out. Keep runs short, avoid sustained full load, and report the peaks with the results.

## Git
- Commit as Townes: `git config user.name "Townes Brown-Tomas"` and `git config user.email "townes.brownt@gmail.com"` (repo-local) before the first commit.
- Small, descriptive commits. Ask before pushing, force-pushing, or creating releases.
- When the project is done, add it to the profile README table in `townesbrownt/townesbrownt`.
