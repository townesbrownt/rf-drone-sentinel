"""Fixed benchmark scenes: 0-2 ELRS links among typical confuser traffic. Same seed, same scene."""

import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from .sim import ELRS_MODES, AmiMeter, ElrsLink, LoRaWanGateway, LoRaWanNode, Multipath, RfidReader, ZWaveNode

TRAIN_SEEDS = range(0, 30)
TEST_SEEDS = range(5000, 5060)  # never used for tuning; 100-119 and 200-239 were the test scenes before the tracker
FREE_SEEDS = range(6000, 6300)  # drone-free scenes for the false-alert rate
FIELD_SEEDS = range(7000, 7060)  # final test of the FPGA detector, clean and field-like; never used for tuning
FIELD_FREE_SEEDS = range(8000, 8300)
SCENE_S, TEST_S, FREE_S = 0.5, 1.0, 2.0  # scene lengths: training, test, drone-free


def scene_emitters(seed, n_drones=None):
    """Drone count cycles 0, 1, 2 with the seed so every split has all three, unless given."""
    rng = np.random.default_rng(seed)
    snr = lambda: float(rng.uniform(0, 15))  # noqa: E731
    cfo = lambda: float(rng.uniform(-10e3, 10e3))  # noqa: E731  (~ +/-11 ppm at 915 MHz)
    ems = [ElrsLink(f"elrs{i}", str(rng.choice(list(ELRS_MODES))), snr(), cfo_hz=cfo(), seed=int(rng.integers(1 << 30)))
           for i in range(seed % 3 if n_drones is None else n_drones)]
    ems += [LoRaWanNode(f"lorawan{i}", snr(), mean_interval_s=0.2, cfo_hz=cfo()) for i in range(3)]
    ems += [RfidReader("rfid0", snr(), dwell_s=float(rng.uniform(0.1, 0.4)), cfo_hz=cfo(), seed=int(rng.integers(1 << 30)))]
    ems += [AmiMeter(f"ami{i}", snr(), mean_interval_s=0.1, cfo_hz=cfo()) for i in range(3)]
    ems += [ZWaveNode("zwave0", snr(), mean_interval_s=0.3, cfo_hz=cfo())]
    return ems


IMPAIRMENTS = ("timing", "multipath", "interference")


def field_scene(seed, n_drones=None, impair=IMPAIRMENTS):
    """(emitters, multipath) for the same scene under field-like conditions. Sources: docs/verified-specs.md 5.

    timing: clocks up to 50 ppm off, 20 us packet jitter, 10 % of packets missing (jitter and loss are assumptions).
    multipath: each emitter gets its own Rician channel, from open air (K = 14 dB) to no clear line of sight (0 dB).
    interference: non-drone emitters up to 40 dB above the noise, plus a LoRaWAN gateway that looks like ExpressLRS.
    """
    rng = np.random.default_rng([seed, 915])  # separate stream: the underlying scene stays identical
    ems = scene_emitters(seed, n_drones)
    ppm, strong = rng.uniform(-50, 50, 2), rng.uniform(0, 40, len(ems))
    gw = LoRaWanGateway("gateway0", float(rng.uniform(0, 40)), cfo_hz=float(rng.uniform(-10e3, 10e3)))
    paths = [Multipath(float(rng.uniform(0, 14)), float(10 ** rng.uniform(-8, -6.3)), float(rng.uniform(5, 60)),
                       seed=int(rng.integers(1 << 30))) for _ in range(len(ems) + 1)]
    drones = [e for e in ems if isinstance(e, ElrsLink)]
    if "timing" in impair:
        for e, p in zip(drones, ppm):
            e.clock_ppm, e.jitter_s, e.loss = float(p), 20e-6, 0.1
    if "interference" in impair:
        for e, snr in zip(ems, strong):
            if e not in drones:
                e.snr_db = float(snr)
        ems.append(gw)
    return ems, {e.name: p for e, p in zip(ems, paths)} if "multipath" in impair else None


def pmap(fn, items, workers=min(8, os.cpu_count())):
    """Map fn over items in worker processes, results in order. Scenes are independent, and rendering
    is single-threaded Python/NumPy, so processes give the near-linear speedup threads cannot.
    About 0.6 GB per worker for a 0.5 s wideband scene, so use fewer workers for longer ones. fn must be a module-level function."""
    with ProcessPoolExecutor(workers, initializer=_share_cores, initargs=(workers,)) as ex:
        return list(ex.map(fn, items))


def _share_cores(workers):
    """Each worker gets its share of the cores for the chunked DSP, instead of every worker using all of them."""
    from concurrent.futures import ThreadPoolExecutor

    from . import dsp

    dsp._pool = ThreadPoolExecutor(max(1, os.cpu_count() // workers))
