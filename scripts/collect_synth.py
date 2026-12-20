"""Collect Vivado utilization and Fmax from build/vivado/<top>/<part>/ into results/synth.json.

Run scripts/vivado_synth.tcl for each top level and part first (see its header), then:
    uv run python scripts/collect_synth.py
"""

import json
import re
from pathlib import Path

PARTS = {"xc7a35tcpg236-1": "Artix-7 XC7A35T (-1)", "xck26-sfvc784-2LV-c": "Kria K26 (Zynq UltraScale+, -2LV)"}
ROWS = {"luts": r"(?:Slice|CLB) LUTs", "registers": r"(?:Slice|CLB) Registers", "dsps": r"DSPs", "bram_tiles": r"Block RAM Tile"}


def collect(top, part):
    d = Path("build/vivado") / top / part
    util = (d / "utilization.rpt").read_text()
    out = {"top": top, "part": part, "name": PARTS[part]}
    for key, label in ROWS.items():
        m = re.search(rf"^\|\s*{label}\s*\|\s*([\d.]+)\s*\|(?:[^|]*\|){{2}}\s*(\d+)\s*\|", util, re.M)
        assert m, f"{label} row not found in {d / 'utilization.rpt'}"
        out[key], out[key + "_available"] = float(m[1]), int(m[2])
    for line in (d / "fmax.txt").read_text().split("\n"):
        if line:
            k, v = line.split()
            out[k] = v if k in ("part", "vivado") else float(v)
    return out


def main():
    res = [collect(t, p) for t in ("pfb_channelizer", "drone_detector") for p in PARTS]
    res.append(collect("sentinel_top", "xc7a35tcpg236-1"))  # the board with a VGA port
    Path("results/synth.json").write_text(json.dumps(res, indent=2) + "\n")
    for r in res:
        print(r)


if __name__ == "__main__":
    main()
