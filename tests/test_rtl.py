"""Runs the cocotb testbench (tb/channelizer_tb.py) on the RTL with every simulator found on PATH.

Locally on Windows: Icarus from OSS CAD Suite. In CI (Linux): Icarus and Verilator.
"""

import os
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SOURCES = [ROOT / "rtl" / f for f in ("round_sat.sv", "pfb_fir.sv", "r2sdf_stage.sv", "bitrev_reorder.sv",
                                       "pfb_channelizer.sv")]
SIMS = {"icarus": "iverilog", "verilator": "verilator"}


@pytest.mark.parametrize("sim", list(SIMS))
def test_channelizer_rtl_bit_exact(sim):
    if not shutil.which(SIMS[sim]):
        # CI sets REQUIRE_SIMS so a missing simulator fails instead of passing silently
        if os.environ.get("REQUIRE_SIMS"):
            pytest.fail(f"{SIMS[sim]} not on PATH")
        pytest.skip(f"{SIMS[sim]} not on PATH")
    if sim == "verilator" and os.name == "nt":
        pytest.skip("Verilator needs a C++ toolchain; it runs in CI on Linux")
    from cocotb_tools.runner import get_runner

    runner = get_runner(sim)
    build = ROOT / "sim_build" / sim
    runner.build(sources=SOURCES, hdl_toplevel="pfb_channelizer", build_dir=build, always=True, timescale=("1ns", "1ps"),
                 parameters={"MEM_DIR": f'"{(ROOT / "rtl" / "mem").as_posix()}"'},
                 build_args=["--timing", "-Wno-fatal"] if sim == "verilator" else [])
    results = runner.test(hdl_toplevel="pfb_channelizer", test_module="channelizer_tb", build_dir=build,
                          test_dir=ROOT / "tb", extra_env={"PYTHONPATH": str(ROOT / "tb")})
    from cocotb_tools.runner import get_results
    total, failed = get_results(results)
    assert failed == 0, f"{failed} of {total} cocotb tests failed"
