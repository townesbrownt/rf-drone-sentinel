"""Runs the cocotb testbenches (tb/) on the RTL with every simulator found on PATH.

Locally on Windows: Icarus from OSS CAD Suite. In CI (Linux): Icarus and Verilator.
"""

import os
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHANNELIZER = ["round_sat.sv", "pfb_fir.sv", "r2sdf_stage.sv", "bitrev_reorder.sv", "pfb_channelizer.sv"]
DETECTOR = ["detector_pkg.sv", *CHANNELIZER, "cell_power.sv", "cfar_median.sv", "burst_extract.sv", "clock_tracker.sv",
            "drone_detector.sv"]
BENCHES = {  # top level: (sources, test module, has MEM_DIR)
    "pfb_channelizer": (CHANNELIZER, "channelizer_tb", True),
    "burst_extract": (["detector_pkg.sv", "burst_extract.sv"], "detector_tb", False),
    "clock_tracker": (["detector_pkg.sv", "clock_tracker.sv"], "detector_tb", True),
    "drone_detector": (DETECTOR, "detector_tb", True),
}
SIMS = {"icarus": "iverilog", "verilator": "verilator"}


@pytest.mark.parametrize("top", list(BENCHES))
@pytest.mark.parametrize("sim", list(SIMS))
def test_rtl_bit_exact(sim, top):
    if not shutil.which(SIMS[sim]):
        # CI sets REQUIRE_SIMS so a missing simulator fails instead of passing silently
        if os.environ.get("REQUIRE_SIMS"):
            pytest.fail(f"{SIMS[sim]} not on PATH")
        pytest.skip(f"{SIMS[sim]} not on PATH")
    if sim == "verilator" and os.name == "nt":
        pytest.skip("Verilator needs a C++ toolchain; it runs in CI on Linux")
    from cocotb_tools.runner import get_results, get_runner

    files, module, has_mem = BENCHES[top]
    runner = get_runner(sim)
    build = ROOT / "sim_build" / sim / top
    runner.build(sources=[ROOT / "rtl" / f for f in files], hdl_toplevel=top, build_dir=build, always=True,
                 timescale=("1ns", "1ps"),
                 parameters={"MEM_DIR": f'"{(ROOT / "rtl" / "mem").as_posix()}"'} if has_mem else {},
                 build_args=["--timing", "-Wno-fatal"] if sim == "verilator" else [])
    results = runner.test(hdl_toplevel=top, test_module=module, build_dir=build,
                          test_dir=ROOT / "tb", extra_env={"PYTHONPATH": str(ROOT / "tb")})
    total, failed = get_results(results)
    assert failed == 0, f"{failed} of {total} cocotb tests failed"
