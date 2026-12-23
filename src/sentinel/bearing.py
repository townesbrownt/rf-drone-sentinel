"""Pointing at the pilot and the drone from one radio with two receive antennas. SIMULATION ONLY.

Both receivers of an AD9363 share one oscillator, so a burst arriving from the side reaches one antenna slightly
later and shows up as a phase difference. Half a wavelength between the antennas (16.4 cm at 915 MHz) turns that
phase into a bearing.

One link gives two bearings. The pilot's handset sends almost every packet and the drone answers in every Nth
slot (its telemetry), so sorting bursts by slot separates the two without decoding anything.

A reflection bends the phase. How much depends on the frequency, and an ExpressLRS link visits 40 of them, so
combining bursts across hops averages much of the bend away. A fixed-frequency link would be stuck with it.

Two antennas cannot tell front from back: every bearing here is within 90 degrees of the direction they face.
"""

from dataclasses import dataclass

import numpy as np

from .locate import C, DRONE_RADIO, FS, PILOT_RADIO
from .sim.emitters import ELRS_MODES

SPACING_M = C / 915e6 / 2
GRID = np.radians(np.arange(-90, 90.01, 0.25))


@dataclass
class Path:
    """How one transmitter reaches the two antennas: a direct ray plus weaker reflections."""

    k_db: float = 10.0  # direct power over total reflected power; infinite means no reflections
    spread_s: float = 150e-9  # mean extra delay of a reflection
    rays: int = 6

    def draw(self, rng):
        """Reflections as (amplitude and phase, delay, sine of arrival angle)."""
        if np.isinf(self.k_db):
            return np.zeros(1, complex), np.zeros(1), np.zeros(1)
        g = rng.standard_normal(self.rays) + 1j * rng.standard_normal(self.rays)
        g *= np.sqrt(10 ** (-self.k_db / 10) / (2 * self.rays))
        return g, rng.exponential(self.spread_s, self.rays), np.sin(rng.uniform(-np.pi / 2, np.pi / 2, self.rays))


def phase(freq_hz, sine, spacing=SPACING_M):
    return 2 * np.pi * freq_hz * spacing * sine / C


def channel(freq_hz, bearing, rays):
    """Complex gain at each antenna."""
    g, tau, s = rays
    r = g * np.exp(-2j * np.pi * freq_hz * tau)
    return 1 + r.sum(), np.exp(1j * phase(freq_hz, np.sin(bearing))) + (r * np.exp(1j * phase(freq_hz, s))).sum()


@dataclass
class Look:
    """What the radio measures for one burst."""

    t: float
    freq_hz: float
    z: complex  # receiver 2 times conjugate of receiver 1, averaged over the burst
    power: float
    role: str = ""  # simulation bookkeeping only


def observe(link, pilot, drone, seconds, rng, pilot_path=Path(6.0), drone_path=Path(10.0), cal_error=0.0, heard=0.72,
            fs=FS, noise_free=False):
    """Every recognized burst of a link as seen by one two-antenna radio.

    pilot: (bearing rad, distance m), standing still. drone: function of time returning the same. The pilot's
    reflections stay put, so they do not average out over time. The drone's are redrawn for every burst.
    heard: share of bursts the detector recognizes. cal_error: phase left over after calibration, in radians.
    """
    still, looks = pilot_path.draw(rng), []
    for b, wave in link.bursts(seconds, rng):
        if rng.random() > heard:
            continue
        is_drone = b.kind == "elrs_rx"
        (bearing, dist), rays, radio = (drone(b.start_s), drone_path.draw(rng), DRONE_RADIO) if is_drone else \
                                       (pilot, still, PILOT_RADIO)
        snr = 10 ** ((radio.snr_db(dist) + b.snr_db - link.snr_db) / 10)
        x = wave(fs, rng)
        h = channel(b.freq_hz, bearing, rays)
        # The burst fills 500 kHz of the snippet, and only noise inside the burst's band is kept
        x1, x2 = (hk * x for hk in h)
        if not noise_free:
            sd = np.sqrt(fs / b.bw_hz / snr / 2)
            x1, x2 = (y + sd * (rng.standard_normal(len(x)) + 1j * rng.standard_normal(len(x))) for y in (x1, x2))
        looks.append(Look(b.start_s, b.freq_hz, complex(np.vdot(x1, x2) / len(x) * np.exp(1j * cal_error)),
                          float(np.mean(np.abs(x1) ** 2)) * 10 ** (radio.snr_db(dist) / 10), b.kind))
    return looks


def bearing(looks):
    """Bearing in radians that best explains every burst at once, each weighted equally, and the agreement (0 to 1)."""
    z = np.array([k.z for k in looks])
    z = z / np.abs(z)
    f = np.array([k.freq_hz for k in looks])
    score = np.real(z[:, None] * np.exp(-1j * phase(f[:, None], np.sin(GRID)[None]))).mean(axis=0)
    n = int(np.argmax(score))
    return float(GRID[n]), float(score[n])


def split(looks, mode):
    """Sort bursts into (handset, drone) by finding the one slot in every N that arrives differently.

    A handset sends nothing in the telemetry slot, so all bursts there come from the drone. The test compares each
    slot with all others in phase and in power, scaled by the spread inside the slots. None when no slot stands out.
    """
    m = ELRS_MODES[mode]
    t = np.array([k.t for k in looks])
    slot = np.round((t - t[0]) / m["interval"]).astype(int) % m["tlm"]
    z = np.array([k.z for k in looks])
    f = np.array([k.freq_hz for k in looks])
    u = z / np.abs(z) * np.exp(-1j * phase(f, np.sin(bearing(looks)[0])))
    v = np.c_[u.real, u.imag, np.log([k.power for k in looks])]
    v = (v - np.median(v, axis=0)) / (1.4826 * np.median(np.abs(v - np.median(v, axis=0)), axis=0) + 0.02)
    v = np.clip(v, -8, 8)  # one odd burst must not decide
    best = max((s for s in np.unique(slot) if np.sum(slot == s) >= 3), default=None,
               key=lambda s: np.linalg.norm(v[slot == s].mean(axis=0)) * np.sqrt(np.sum(slot == s)))
    if best is None or np.linalg.norm(v[slot == best].mean(axis=0)) * np.sqrt(np.sum(slot == best)) < 6:
        return looks, None
    return [k for k, s in zip(looks, slot) if s != best], [k for k, s in zip(looks, slot) if s == best]
