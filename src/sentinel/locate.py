"""Locating drones and their pilots by time difference of arrival (TDOA). SIMULATION ONLY.

Several receive-only sensors at known places hear the same ExpressLRS burst. Radio waves travel at
c, so the burst reaches each sensor at a slightly different time. Cross-correlating the snippets each
sensor recorded gives the arrival-time differences, and each difference puts the transmitter on one
hyperbola (a hyperboloid in 3D). Where they meet is the transmitter.

ExpressLRS makes this useful twice: the pilot's handset sends almost every packet (elrs_tx), and the
drone's receiver answers in the telemetry slots (elrs_rx). Fixes on the first locate the pilot, fixes
on the second locate the drone, and a telemetry burst always lands on its own handset's packet clock,
which pairs each drone with its pilot.

Everything here is simulated: positions, propagation, receiver noise and clock errors. Nothing
transmits, and nothing decodes a packet: the correlation uses the raw waveform only.

Pipeline (each step is a function below):
    snippets     per-sensor copies of one burst: delay, path loss, clock error, LO phase, noise
    measure_tdoa cross-correlation against the strongest sensor, peak refined to a fraction of a sample
    solve        weighted Gauss-Newton on the hyperbolic equations, seeded by a coarse grid search
    track        constant-velocity Kalman tracks; label pilot / drone; pair them by packet clock
"""

from dataclasses import dataclass, field

import numpy as np

from .sim.emitters import ELRS_MODES, ElrsLink

C = 299_792_458.0  # m/s
F_RF = 915e6
FS = 2e6  # snippet rate: the 500 kHz burst plus margin; a sensor would cut this from its channelizer bins


@dataclass
class Sensor:
    name: str
    pos: np.ndarray  # metres, local east/north/up
    clock_bias_s: float = 0.0  # residual timing offset after calibration (unknown to the solver)


@dataclass
class Radio:
    """Link budget for one transmitter type. Received SNR is computed in the burst bandwidth."""

    tx_dbm: float = 20.0  # 100 mW; ExpressLRS 900 MHz hardware runs 10 mW to 1 W
    path_exp: float = 2.7  # log-distance exponent: ~2 line of sight, 2.7-3.5 suburban ground level
    nf_db: float = 6.0  # sensor noise figure
    bw_hz: float = 500e3

    def snr_db(self, dist_m):
        fspl_1m = 20 * np.log10(4 * np.pi * F_RF / C)  # 31.7 dB
        prx = self.tx_dbm - fspl_1m - 10 * self.path_exp * np.log10(np.maximum(dist_m, 1.0))
        return prx - (-174 + 10 * np.log10(self.bw_hz) + self.nf_db)


PILOT_RADIO = Radio(path_exp=2.7)  # handset near the ground: cluttered path
DRONE_RADIO = Radio(path_exp=2.2)  # receiver in the air: mostly line of sight to the masts


def ring_sensors(n, radius_m=1500.0, heights_m=(15.0, 40.0, 25.0, 60.0, 30.0, 45.0), seed=0, bias_ns=0.0):
    """n sensors roughly evenly spaced on a ring (with some scatter), on masts of different heights."""
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        a = 2 * np.pi * i / n + rng.uniform(-0.2, 0.2)
        r = radius_m * rng.uniform(0.85, 1.1)
        out.append(Sensor(f"S{i + 1}", np.array([r * np.cos(a), r * np.sin(a), heights_m[i % len(heights_m)]]),
                          rng.normal(0, bias_ns * 1e-9)))
    return out


# ---------------------------------------------------------------- simulated scenario

@dataclass
class Pilot:
    pos: np.ndarray

    def at(self, t):
        return np.broadcast_to(self.pos, (len(np.atleast_1d(t)), 3))


@dataclass
class Loop:
    """Drone flying a circle (constant speed and altitude)."""

    centre: np.ndarray
    radius_m: float = 600.0
    alt_m: float = 80.0
    speed_mps: float = 15.0
    phase: float = 0.0

    def at(self, t):
        a = self.phase + self.speed_mps / self.radius_m * np.atleast_1d(t)
        return np.c_[self.centre[0] + self.radius_m * np.cos(a), self.centre[1] + self.radius_m * np.sin(a),
                     np.full(len(a), self.alt_m)]


@dataclass
class Link:
    """One ExpressLRS link: a pilot's handset and the drone it flies."""

    elrs: ElrsLink
    pilot: Pilot
    drone: Loop


@dataclass
class Fix:
    t: float
    pos: np.ndarray  # estimated position (3,)
    cov: np.ndarray  # 3x3 covariance from the solver (horizontal block is what the map draws)
    n_sensors: int
    freq_hz: float
    mode: str
    truth: np.ndarray = field(default=None)  # true transmitter position (simulation bookkeeping only)
    truth_role: str = ""  # "pilot" or "drone" (simulation bookkeeping only)
    truth_link: str = ""
    used: tuple = ()  # indices of the sensors that heard it
    ref: int = 0  # index into `used` of the reference sensor
    range_diff_m: np.ndarray = field(default=None)  # c * measured tdoa per used sensor (hyperbola constants)


def snippets(wave, delays_s, snr_db, rng, fs=FS, pad=256):
    """The same unit-power burst as received by each sensor.

    Delays are applied exactly as a band-limited fractional delay (phase ramp in frequency). Each sensor
    adds its own random LO phase and complex white noise with the scene's convention (SNR in the burst
    bandwidth: noise variance per sample = fs / (bw * snr)). Returns (x [sensors, samples], noise_var).
    """
    s = np.r_[np.zeros(pad, np.complex64), wave, np.zeros(pad, np.complex64)]
    S = np.fft.fft(s)
    f = np.fft.fftfreq(len(s), 1 / fs)
    d = np.asarray(delays_s) - np.min(delays_s)
    x = np.fft.ifft(S[None, :] * np.exp(-2j * np.pi * f[None, :] * d[:, None]), axis=1)
    x *= np.exp(2j * np.pi * rng.uniform(size=(len(d), 1)))
    nv = fs / (500e3 * 10 ** (np.asarray(snr_db) / 10))
    x += np.sqrt(nv / 2)[:, None] * (rng.standard_normal(x.shape) + 1j * rng.standard_normal(x.shape))
    return x, nv


def _refine(X0, Xi, f, tau0, fs=FS):
    """Maximise |r(tau)| near tau0 by Newton's method, r(tau) = sum_k Xi[k] conj(X0[k]) e^{j 2 pi f_k tau}.

    r is band-limited, so this is exact interpolation between samples, not a curve fit.
    """
    cs = Xi * np.conj(X0)
    w = 2j * np.pi * f
    tau = tau0
    for _ in range(3):
        e = cs * np.exp(w * tau)
        r, r1, r2 = e.sum(), (w * e).sum(), (w * w * e).sum()
        g = 2 * np.real(np.conj(r) * r1)
        h = 2 * (np.abs(r1) ** 2 + np.real(np.conj(r) * r2))
        if h >= 0:  # not near a maximum; keep the sample-grid estimate
            break
        step = -g / h
        tau += np.clip(step, -0.5 / fs, 0.5 / fs)
        if abs(step) < 1e-12:
            break
    return tau


def measure_tdoa(x, noise_var, max_lag_s, fs=FS, band_hz=300e3, pad=256, bw_hz=500e3):
    """Arrival time of each snippet minus that of the strongest one, in seconds.

    Returns (ref index, tdoa [sensors], estimated in-band snr per sensor, linear). The SNR is measured
    on the burst samples only (the `pad` samples at each end are noise) and scaled from per-sample to
    the burst bandwidth, the convention timing_sigma expects. The cross-spectrum is cut to the
    burst's band (|f| <= band_hz) first: outside it there is only noise, and because timing information
    is weighted by f^2, that out-of-band noise-times-noise term would otherwise inflate the error (measured:
    3.5x the Cramer-Rao bound at 5 dB without the cut). The peak search is limited to lags the geometry
    allows (the longest sensor baseline over c), which also removes the repeated-preamble sidelobes.
    """
    n = x.shape[1]
    nf = 2 * n
    X = np.fft.fft(x, nf, axis=1)
    f = np.fft.fftfreq(nf, 1 / fs)
    X[:, np.abs(f) > band_hz] = 0
    p = np.mean(np.abs(x[:, pad : n - pad]) ** 2, axis=1)
    snr = np.maximum(p - noise_var, 1e-12) / noise_var * fs / bw_hz
    ref = int(np.argmax(snr))
    max_lag = int(np.ceil(max_lag_s * fs)) + 2
    lags = np.r_[np.arange(0, max_lag + 1), np.arange(-max_lag, 0)]
    out = np.zeros(len(x))
    for i in range(len(x)):
        if i == ref:
            continue
        r = np.fft.ifft(X[i] * np.conj(X[ref]))
        win = np.abs(np.r_[r[: max_lag + 1], r[-max_lag:]])
        k = int(np.argmax(win))
        # r peaks at lag D when x_i(t) = x_ref(t - D): positive means sensor i heard it later
        out[i] = _refine(X[ref], X[i], f, lags[k] / fs, fs)
    return ref, out, snr


def rms_bandwidth(wave, fs=FS):
    W = np.abs(np.fft.fft(wave)) ** 2
    f = np.fft.fftfreq(len(wave), 1 / fs)
    return np.sqrt(np.sum(f**2 * W) / np.sum(W))


def timing_sigma(snr, n_samples, beta_hz, clock_jitter_s):
    """Per-sensor arrival-time standard deviation: Cramer-Rao bound for time of arrival of a known-shape
    burst with RMS bandwidth beta at in-band SNR snr (n samples at FS), plus sensor clock jitter.

    Against a noise-free reference, measure_tdoa reaches this bound (checked: 9.4 vs 9.3 ns at 5 dB).
    Between two noisy sensors the variances add, plus a small noise-times-noise term ignored here."""
    snr_sample = snr * 500e3 / FS
    return np.sqrt(1 / (8 * np.pi**2 * beta_hz**2 * n_samples * np.maximum(snr_sample, 1e-6)) + clock_jitter_s**2)


def _ranges(p, S):
    d = p[..., None, :] - S
    return np.sqrt(np.einsum("...k,...k->...", d, d))


_GRID_CACHE = {}
_SEED_Z = (2.0, 60.0, 150.0, 400.0)  # seed altitudes (m): ground, low, typical, high


def _grid_ranges(S, extent_m, grid_m):
    """Ranges from every seed-grid point (several altitudes) to every sensor, cached per sensor set."""
    key = (S.tobytes(), extent_m, grid_m)
    if key not in _GRID_CACHE:
        if len(_GRID_CACHE) > 64:
            _GRID_CACHE.clear()
        g = np.arange(-extent_m, extent_m + grid_m, grid_m)
        P = np.stack(np.meshgrid(g, g, _SEED_Z, indexing="ij"), -1).reshape(-1, 3)
        _GRID_CACHE[key] = (P, _ranges(P, S))
    return _GRID_CACHE[key]


def solve(S, ref, tdoa, sigma, z_bounds=(0.0, 1500.0), extent_m=6000.0, grid_m=100.0):
    """Weighted least-squares transmitter position from arrival-time differences.

    S: sensor positions [m, 3]. tdoa[i] = t_i - t_ref (tdoa[ref] = 0). sigma: per-sensor timing std.
    Errors share the reference sensor's error, so the difference covariance is diag(s_i^2) + s_ref^2.
    Seeded by a grid search (several altitudes), then Gauss-Newton in 3D with altitude clamped to z_bounds.
    Returns (pos, cov) or (None, None) if fewer than 4 sensors (3 unknowns need 3 differences).
    """
    others = [i for i in range(len(S)) if i != ref]
    if len(others) < 3:
        return None, None
    d = C * np.asarray(tdoa)[others]
    s2 = (C * np.asarray(sigma)) ** 2
    Wm = np.linalg.inv(np.diag(s2[others]) + s2[ref])

    P, RG = _grid_ranges(S, extent_m, grid_m)
    r = RG[:, others] - RG[:, [ref]] - d
    cost_grid = np.einsum("ni,ij,nj->n", r, Wm, r).reshape(-1, len(_SEED_Z))
    seeds = P.reshape(-1, len(_SEED_Z), 3)[np.argmin(cost_grid, axis=0), np.arange(len(_SEED_Z))]

    def lin(p):
        R = _ranges(p, S)
        U = (p - S) / R[:, None]
        return R[others] - R[ref] - d, U[others] - U[ref]

    def descend(p):
        r, J = lin(p)
        cost, lam = float(r @ Wm @ r), 1e-3
        for _ in range(30):
            A = J.T @ Wm @ J
            step = np.linalg.solve(A + lam * np.diag(np.diag(A)), -J.T @ Wm @ r)
            q = p + step
            q[2] = np.clip(q[2], *z_bounds)
            rq, Jq = lin(q)
            cq = float(rq @ Wm @ rq)
            if cq < cost:
                p, r, J, cost, lam = q, rq, Jq, cq, lam / 3
                if np.linalg.norm(step) < 1e-3:
                    break
            else:
                lam *= 10
                if lam > 1e8:
                    break
        return cost, p, J

    # Ground sensors leave altitude weakly determined, so the cost has a long shallow valley in z and a
    # local minimum pinned at the ground; start from the best seed at each altitude and keep the lowest.
    _, p, J = min((descend(s.copy()) for s in seeds), key=lambda c: c[0])
    return p, np.linalg.pinv(J.T @ Wm @ J)


def simulate_fixes(links, sensors, duration_s, clock_jitter_ns=20.0, min_snr_db=3.0, p_recognised=0.72,
                   nlos_ns=0.0, seed=0, fs=FS):
    """Run every ELRS burst of every link through the sensors and the solver.

    A sensor contributes only if the burst reaches it at >= min_snr_db (the detector's Pd is ~1 there,
    README M2 table). A burst is used only with a probability p_recognised: the packet-clock tracker
    recognises about 72% of ELRS bursts in the classification benchmark, and only those are located.

    nlos_ns: crude non-line-of-sight model. When the direct path is blocked the first arrival comes late,
    never early, so each sensor gets an extra delay drawn from an exponential with this mean: fixed per
    sensor for the standing pilot (the same buildings are always in the way), redrawn per burst for the
    moving drone. The solver is not told.
    """
    rng = np.random.default_rng(seed)
    nlos_rng = np.random.default_rng(seed + 7919)
    pilot_nlos = {lk.elrs.name: nlos_rng.exponential(nlos_ns * 1e-9, len(sensors)) if nlos_ns else
                  np.zeros(len(sensors)) for lk in links}
    S = np.array([s.pos for s in sensors])
    bias = np.array([s.clock_bias_s for s in sensors])
    max_lag = max(np.linalg.norm(a - b) for a in S for b in S) / C
    fixes, beta_cache = [], {}
    for link in links:
        mode = link.elrs.mode
        for burst, wave_fn in link.elrs.bursts(duration_s, rng):
            if rng.uniform() > p_recognised:
                continue
            role = "drone" if burst.kind == "elrs_rx" else "pilot"
            src = (link.drone if role == "drone" else link.pilot).at(burst.start_s)[0]
            dist = np.linalg.norm(S - src, axis=1)
            radio = DRONE_RADIO if role == "drone" else PILOT_RADIO
            radio_tx = burst.snr_db - link.elrs.snr_db  # telemetry is sent weaker (scene's rx_snr offset)
            snr_db = radio.snr_db(dist) + radio_tx
            heard = np.flatnonzero(snr_db >= min_snr_db)
            if len(heard) < 4:
                continue
            wave = wave_fn(fs, rng)
            if mode not in beta_cache:
                beta_cache[mode] = rms_bandwidth(wave, fs)
            if role == "pilot":
                excess = pilot_nlos[link.elrs.name][heard]
            else:
                excess = nlos_rng.exponential(nlos_ns * 1e-9, len(heard)) if nlos_ns else 0.0
            delays = dist[heard] / C + excess + bias[heard] + rng.normal(0, clock_jitter_ns * 1e-9, len(heard))
            x, nv = snippets(wave, delays, snr_db[heard], rng, fs)
            ref, tdoa, snr_hat = measure_tdoa(x, nv, max_lag, fs)
            sig = timing_sigma(snr_hat, len(wave), beta_cache[mode], clock_jitter_ns * 1e-9)
            pos, cov = solve(S[heard], ref, tdoa, sig)
            if pos is None:
                continue
            fixes.append(Fix(burst.start_s, pos, cov, len(heard), burst.freq_hz, mode, src, role, link.elrs.name,
                             tuple(int(i) for i in heard), ref, C * tdoa))
    fixes.sort(key=lambda f: f.t)
    return fixes


# ---------------------------------------------------------------- tracking

@dataclass
class Track:
    id: int
    x: np.ndarray  # state [e, n, ve, vn]
    P: np.ndarray
    z: float  # running altitude estimate (weighted)
    z_w: float
    t: float
    times: list = field(default_factory=list)
    hist: list = field(default_factory=list)  # (t, e, n) after each update
    cov_hist: list = field(default_factory=list)  # horizontal 2x2 covariance after each update
    fixes: list = field(default_factory=list)
    role: str = ""
    partner: int = -1


def _predict(tr, t, q):
    dt = max(t - tr.t, 0.0)
    F = np.eye(4)
    F[0, 2] = F[1, 3] = dt
    Q = q * np.array([[dt**3 / 3, 0, dt**2 / 2, 0], [0, dt**3 / 3, 0, dt**2 / 2],
                      [dt**2 / 2, 0, dt, 0], [0, dt**2 / 2, 0, dt]])
    return F @ tr.x, F @ tr.P @ F.T + Q


def track(fixes, accel_mps2=3.0, gate=13.8, birth_gate=100.0, confirm=5, drop_s=3.0, max_cov_m=300.0):
    """Group fixes into constant-velocity Kalman tracks (horizontal), then label and pair them.

    gate: Mahalanobis distance squared (13.8 = 99.9% for 2 dof). A fix that fits no track starts a
    tentative one, unless it lies within birth_gate (10 sigma) of a confirmed track: then it is an outlier
    of that track (fixes from poor geometry have heavier tails than their ellipses), not a new
    transmitter. The cost: a drone within about 10 sigma of its own pilot, as at takeoff, is not separated
    until it flies clear. A track silent for drop_s takes no new fixes; tracks with fewer than `confirm` fixes
    are dropped from the output. Fixes whose own horizontal 1-sigma exceeds max_cov_m are too poorly conditioned to use.

    Labels: a pilot's handset sends almost every packet and the drone only the telemetry slots, so
    the track with more fixes in a pair is the pilot. Pairs come from the packet clock: a drone's
    telemetry bursts land on its own handset's packet grid.
    """
    q = accel_mps2**2
    H = np.eye(2, 4)
    tracks, nxt = [], 0
    for fx in fixes:
        Rm = fx.cov[:2, :2]
        if np.sqrt(np.max(np.linalg.eigvalsh(Rm))) > max_cov_m:
            continue
        best, best_d, outlier = None, gate, False
        for tr in tracks:
            if fx.t - tr.t > drop_s:
                continue
            x, P = _predict(tr, fx.t, q)
            S_ = H @ P @ H.T + Rm
            v = fx.pos[:2] - H @ x
            dm = float(v @ np.linalg.solve(S_, v))
            if dm < best_d:
                best, best_d, bx, bP, bS, bv = tr, dm, x, P, S_, v
            outlier |= len(tr.fixes) >= confirm and dm < birth_gate
        if best is None and outlier:
            continue
        if best is None:
            P0 = np.diag([Rm[0, 0], Rm[1, 1], 30.0**2, 30.0**2])
            P0[:2, :2] = Rm
            best = Track(nxt, np.r_[fx.pos[:2], 0, 0], P0, fx.pos[2], 0.0, fx.t)
            nxt += 1
            tracks.append(best)
        else:
            K = bP @ H.T @ np.linalg.inv(bS)
            best.x, best.P = bx + K @ bv, (np.eye(4) - K @ H) @ bP
            best.t = fx.t
        wz = 1 / max(fx.cov[2, 2], 1.0)
        best.z = (best.z * best.z_w + fx.pos[2] * wz) / (best.z_w + wz)
        best.z_w += wz
        best.times.append(fx.t)
        best.hist.append((fx.t, *best.x[:2]))
        best.cov_hist.append(best.P[:2, :2].copy())
        best.fixes.append(fx)
    tracks = [tr for tr in tracks if len(tr.fixes) >= confirm]
    _label(tracks)
    return tracks


def _on_clock(t_a, t_b, interval, tol=80e-6):
    """Fraction of times in t_a lying on the packet grid set by times t_b (+/- tol)."""
    if not len(t_a) or not len(t_b):
        return 0.0
    tb = np.asarray(t_b)
    hits = 0
    for t in t_a:
        k = np.argmin(np.abs(tb - t))
        ph = (t - tb[k]) / interval
        hits += abs(ph - round(ph)) * interval < tol
    return hits / len(t_a)


def _label(tracks):
    """Pair tracks whose bursts share a packet clock, then call the busier one of each pair the pilot."""
    used = set()
    pairs = []
    for i, a in enumerate(tracks):
        for j, b in enumerate(tracks):
            if j <= i or a.fixes[0].mode != b.fixes[0].mode:
                continue
            interval = ELRS_MODES[a.fixes[0].mode]["interval"]
            small, big = (a, b) if len(a.fixes) < len(b.fixes) else (b, a)
            pairs.append((_on_clock(small.times, big.times, interval), i, j))
    for score, i, j in sorted(pairs, reverse=True):
        if score < 0.8 or i in used or j in used:
            continue
        a, b = tracks[i], tracks[j]
        pilot, drone = (a, b) if len(a.fixes) >= len(b.fixes) else (b, a)
        pilot.role, drone.role = "pilot", "drone"
        pilot.partner, drone.partner = drone.id, pilot.id
        used |= {i, j}
    for tr in tracks:  # unpaired: decide by motion (a handset barely moves)
        if not tr.role:
            tr.role = "drone" if np.hypot(*tr.x[2:]) > 2.0 else "pilot"


# ---------------------------------------------------------------- benchmark scenario and scoring

def benchmark(n_sensors=5, bias_ns=5.0):
    """Fixed scenario: 5 masts on a ~1.5 km ring, two ExpressLRS links, each a pilot standing still
    and a drone flying a loop. Same arguments, same scenario."""
    sensors = ring_sensors(n_sensors, bias_ns=bias_ns)
    links = [
        Link(ElrsLink("elrs0", "lora200", seed=11), Pilot(np.array([-400.0, 300.0, 1.5])),
             Loop(np.array([300.0, -200.0]), 600.0, 80.0, 15.0)),
        Link(ElrsLink("elrs1", "lora100", seed=22), Pilot(np.array([900.0, 700.0, 1.5])),
             Loop(np.array([-500.0, -500.0]), 400.0, 120.0, 20.0, phase=2.0)),
    ]
    return sensors, links


def horizontal_errors(fixes, role=None):
    return np.array([np.linalg.norm(f.pos[:2] - f.truth[:2]) for f in fixes if role in (None, f.truth_role)])


def inside_95(fixes):
    """Fraction of fixes whose true position lies inside the solver's own 95% horizontal ellipse
    (5.99 = chi-square 95% for 2 dof). Near 0.95 means the reported uncertainty can be trusted."""
    if not fixes:
        return float("nan")
    m = [(f.pos[:2] - f.truth[:2]) @ np.linalg.solve(f.cov[:2, :2], f.pos[:2] - f.truth[:2]) for f in fixes]
    return float(np.mean(np.array(m) <= 5.99))


def track_truth(tr):
    """Majority true (link, role) of a track's fixes: simulation bookkeeping for scoring only."""
    keys = [(f.truth_link, f.truth_role) for f in tr.fixes]
    return max(set(keys), key=keys.count)


def ellipse(cov2, p=0.95):
    """Semi-axes (m) and angle (rad) of the p-probability ellipse of a 2x2 covariance."""
    k = -2 * np.log(1 - p)
    w, v = np.linalg.eigh(cov2)
    return float(np.sqrt(k * w[1])), float(np.sqrt(k * max(w[0], 0))), float(np.arctan2(v[1, 1], v[0, 1]))
