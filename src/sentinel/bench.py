"""Fixed benchmark scenes: 0-2 ELRS links among typical confuser traffic. Same seed, same scene."""

import numpy as np

from .sim import ELRS_MODES, AmiMeter, ElrsLink, LoRaWanNode, RfidReader, ZWaveNode

TRAIN_SEEDS = range(0, 30)
TEST_SEEDS = range(100, 120)
FREE_SEEDS = range(200, 240)  # extra drone-free scenes for the false-alert rate
SCENE_S = 0.5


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
