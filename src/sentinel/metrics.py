"""Score detections against ground-truth labels."""

import numpy as np


def overlaps(det, lab, slack_s=64e-6):
    """Same burst if time intervals overlap (within one detector frame) and frequency extents overlap."""
    t_ok = det.start_s <= lab.stop_s + slack_s and lab.start_s <= det.stop_s + slack_s
    f_ok = abs(det.freq_hz - lab.freq_hz) <= (det.bw_hz + lab.bw_hz) / 2
    return t_ok and f_ok


def match(dets, labels):
    """Return (hit[label], matched[det]) boolean arrays. A detection may cover several labels."""
    hit, matched = np.zeros(len(labels), bool), np.zeros(len(dets), bool)
    starts = np.array([lab.start_s for lab in labels])
    for i, d in enumerate(dets):
        # labels are sorted by start; only those starting before the detection ends can overlap
        for j in range(np.searchsorted(starts, d.stop_s + 1e-3), -1, -1):
            if j < len(labels) and overlaps(d, labels[j]):
                hit[j] = matched[i] = True
            if j < len(labels) and labels[j].start_s < d.start_s - 1.0:  # no burst lasts > 1 s, so none earlier overlaps
                break
    return hit, matched
