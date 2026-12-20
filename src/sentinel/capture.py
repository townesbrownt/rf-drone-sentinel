"""Receiver-side quality indicators for simulated 12-bit samples. Separate from FPGA decisions."""

from dataclasses import dataclass

import numpy as np


@dataclass
class CaptureHealth:
    blocks: int = 0
    gaps: int = 0
    overload: int = 0

    def push(self, i, q):
        """Count a zero-filled block, or one with at least 1% of pairs on either rail."""
        i, q = np.asarray(i), np.asarray(q)
        if not i.size or i.ndim != 1 or i.shape != q.shape:
            raise ValueError("expected equally sized, nonempty vectors")
        self.blocks += 1
        if not (i.any() or q.any()):
            self.gaps += 1
        elif 100 * np.count_nonzero((i <= -2048) | (i >= 2047) | (q <= -2048) | (q >= 2047)) >= i.size:
            self.overload += 1
