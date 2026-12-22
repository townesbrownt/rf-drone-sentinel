"""Runs the cocotb testbenches (tb/) on the RTL with every simulator found on PATH.

Locally on Windows: Icarus from OSS CAD Suite. In CI (Linux): Icarus and Verilator.
"""

import os
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHANNELIZER = ["round_sat.sv", "pfb_fir.sv", "r2sdf_stage.sv", "bitrev_reorder.sv", "pfb_channelizer.sv"]
DETECTOR = ["detector_pkg.sv", *CHANNELIZER, "cell_power.sv", "cfar_median.sv", "burst_extract.sv", "clock_tracker.sv",
            "drone_detector.sv"]
MEM = {"MEM_DIR": f'"{(ROOT / "rtl" / "mem").as_posix()}"'}
BENCHES = {  # top level: (sources, test module, parameters)
    "pfb_channelizer": (CHANNELIZER, "channelizer_tb", MEM),
    "burst_extract": (["detector_pkg.sv", "burst_extract.sv"], "detector_tb", {}),
    "clock_tracker": (["detector_pkg.sv", "clock_tracker.sv"], "detector_tb", MEM),
    "drone_detector": (DETECTOR, "detector_tb", MEM),
    # 2 frames per row instead of 32 and a pixel per clock, so a full screen is cheap to simulate
    "waterfall_vga": (["detector_pkg.sv", "waterfall_vga.sv"], "waterfall_tb", MEM | {"CE_DIV": 1, "ROW_SHIFT": 1}),
    "waterfall_vga@board": (["detector_pkg.sv", "waterfall_vga.sv"], "waterfall_tb", MEM | {"CE_DIV": 4, "ROW_SHIFT": 1}),
}
SIMS = {"icarus": "iverilog", "verilator": "verilator"}


# A simulator returning zero failures can still have skipped the entire bench.
EXPECTED = {
    "pfb_channelizer": {"scene_matches_model", "full_scale_random_matches_model", "reset_mid_block_matches_model"},
    "burst_extract": {"random_blobs_match_model", "overload_matches_model", "longest_burst_is_cut_like_model"},
    "clock_tracker": {"all_modes_among_random_bursts", "sparse_links_let_alerts_expire",
                      "dense_history_and_back_to_back_input"},
    "drone_detector": {"samples_to_alert_match_model"},
    "waterfall_vga": {"pictures_match_model"},
    "waterfall_vga@board": {"pixels_last_four_clocks"},
}


def check_coverage(bench, xml):
    cases = list(ET.parse(xml).iter("testcase"))
    assert not any(c.find("failure") is not None or c.find("error") is not None for c in cases)
    ran = {c.get("name") for c in cases if c.find("skipped") is None}
    missing = EXPECTED[bench] - ran
    assert not missing, f"{bench} missing active tests: {sorted(missing)}"


def test_coverage_rejects_empty_and_skipped_reports(tmp_path):
    assert set(EXPECTED) == set(BENCHES)
    xml = tmp_path / "report.xml"
    for body in ["", '<testcase name="samples_to_alert_match_model"><skipped/></testcase>',
                 '<testcase name="unrelated"/>']:
        xml.write_text(f"<testsuite>{body}</testsuite>")
        with pytest.raises(AssertionError, match="missing active tests"):
            check_coverage("drone_detector", xml)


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

    files, module, params = BENCHES[top]
    bench = top
    build_name, top = top.replace("@", "_"), top.split("@")[0]  # same design, other parameters
    runner = get_runner(sim)
    build = ROOT / "sim_build" / sim / build_name
    runner.build(sources=[ROOT / "rtl" / f for f in files], hdl_toplevel=top, build_dir=build, always=True,
                 timescale=("1ns", "1ps"),
                 parameters=params,
                 build_args=["--timing", "-Wno-fatal"] if sim == "verilator" else [])
    results = runner.test(hdl_toplevel=top, test_module=module, build_dir=build,
                          test_dir=ROOT / "tb", extra_env={"PYTHONPATH": str(ROOT / "tb")})
    check_coverage(bench, results)
    total, failed = get_results(results)
    assert failed == 0, f"{failed} of {total} cocotb tests failed"
