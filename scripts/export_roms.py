"""Write the RTL's ROM images from the Python spec (sentinel.fixed), so hardware and model share one source.

rtl/mem/coef_p<p>.hex : FIR coefficients for tap p (256 lines, b_coef-bit two's complement)
rtl/mem/tw_re.hex, tw_im.hex : FFT twiddles W^k, k = 0..127 (b_tw-bit two's complement)
Usage: uv run python scripts/export_roms.py
"""

import numpy as np

from sentinel.fixed import FxConfig, coefficients, twiddles


def write_hex(path, values, bits):
    digits = (bits + 3) // 4
    with open(path, "w", newline="\n") as f:
        f.writelines(f"{int(v) & ((1 << bits) - 1):0{digits}x}\n" for v in values)


def main(cfg=FxConfig()):
    hq, fir_shift = coefficients(cfg)
    for p, row in enumerate(hq):
        write_hex(f"rtl/mem/coef_p{p}.hex", row, cfg.b_coef)
    wr, wi = twiddles(cfg)
    write_hex("rtl/mem/tw_re.hex", wr, cfg.b_tw)
    write_hex("rtl/mem/tw_im.hex", wi, cfg.b_tw)
    assert fir_shift == 12, "rtl/pfb_fir.sv hard-codes SHIFT=12; update it with the config"
    print(f"wrote {len(hq)} coefficient ROMs and 2 twiddle ROMs; FIR shift {fir_shift}")


if __name__ == "__main__":
    main()
