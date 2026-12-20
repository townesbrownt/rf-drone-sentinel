// The band simulator in JavaScript: 32 MS/s of 899-931 MHz, made in pieces so memory stays small.
// Same emitters, packet timing and noise convention as src/sentinel/sim (random choices differ).
// shortcut: each burst fades as a whole instead of per frequency, revisit if wider signals are added.

export const FS = 32e6, FC = 915e6;
const TWO_PI = 2 * Math.PI, LUT = 16384;
const SIN = Float32Array.from({ length: LUT }, (_, n) => Math.sin(TWO_PI * n / LUT));

export function rng(seed) {  // mulberry32: small, seedable, good enough for scene choices
  let s = seed >>> 0;
  const next = () => { s = s + 0x6D2B79F5 | 0; let t = Math.imul(s ^ s >>> 15, 1 | s); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
  next.int = (a, b) => a + Math.floor(next() * (b - a));  // a <= x < b
  next.uniform = (a, b) => a + next() * (b - a);
  next.normal = () => Math.sqrt(-2 * Math.log(1 - next())) * Math.cos(TWO_PI * next());
  next.shuffle = a => { for (let n = a.length - 1; n > 0; n--) { const j = next.int(0, n + 1); [a[n], a[j]] = [a[j], a[n]]; } return a; };
  return next;
}

// Instantaneous frequency of sample n, in Hz from the carrier.
function lora(sf, bw, toa, r) {
  const sym = Math.round(FS * 2 ** sf / bw), m = 2 ** sf;
  const payload = Array.from({ length: Math.max(1, Math.round(toa * bw / m - 12.25)) }, () => r.int(0, m));
  const head = [...Array(8).fill(0), 8, 16], chirp = (n, s) => (((n / sym + s / m) % 1) - 0.5) * bw;
  const down0 = 10 * sym, pay0 = down0 + 2 * sym + sym / 4;
  return { n: pay0 + payload.length * sym, sweep: {sym, m, bw, head, payload, down0, pay0}, freq: n => n < down0 ? chirp(n % sym, head[Math.floor(n / sym)])
    : n < pay0 ? -chirp((n - down0) % sym, 0) : chirp((n - pay0) % sym, payload[Math.floor((n - pay0) / sym)]) };
}

function fsk(seconds, rate, dev, r, smooth = 0) {  // smooth: part of a bit spent changing frequency (GFSK)
  const bits = Array.from({ length: Math.floor(seconds * rate) }, () => r() < 0.5 ? -1 : 1), n = Math.round(bits.length * FS / rate);
  return { n, bit: !smooth && Number.isInteger(FS / rate) ? FS / rate : 0, freq: k => {
    const x = k * rate / FS, b = Math.min(Math.floor(x), bits.length - 1), at = x - b;
    if (!smooth || at > smooth || b === 0) return dev * bits[b];
    return dev * (bits[b - 1] + (bits[b] - bits[b - 1]) * (0.5 - 0.5 * Math.cos(Math.PI * at / smooth)));
  } };
}

export function rfid(seconds, r) {  // 1 ms of reader commands (25 us symbols, 90 % depth), then 3 ms of plain carrier
  const bits = Array.from({ length: Math.ceil(seconds / 25e-6) + 1 }, () => r() < 0.5), rms = Math.sqrt(0.25 * 0.505 + 0.75);
  const level = j => j >= 0 && j % 160 < 40 && !bits[j] ? 0.1 : 1;
  return { n: Math.round(seconds * FS), reader: true, freq: () => 0, amp: n => {  // edges take 200 samples, so the signal stays in its channel
    const j = Math.floor(n / 800), b = level(j);
    return (n % 800 < 200 ? level(j - 1) + (b - level(j - 1)) * (n % 800) / 200 : b) / rms;
  } };
}

function fading(kDb, r) {  // Rician: a direct path and 6 scattered ones with their own delay and Doppler
  const k = 10 ** (kDb / 10), delay = 10 ** r.uniform(-8, -6.3), doppler = r.uniform(5, 60);
  const paths = Array.from({ length: 7 }, (_, n) => ({ g: n ? Math.sqrt(1 / (k + 1) / 6) : Math.sqrt(k / (k + 1)),
    tau: n ? -delay * Math.log(1 - r()) : 0, fd: doppler * Math.cos(r.uniform(0, TWO_PI)), ph: r.uniform(0, TWO_PI) }));
  return (t, f) => {
    let a = 0, b = 0;
    for (const p of paths) { const w = TWO_PI * ((p.fd * t - f * p.tau) % 1) + p.ph; a += p.g * Math.cos(w); b += p.g * Math.sin(w); }
    return Math.hypot(a, b);
  };
}

// settings: drones, mode (name or "random"), snr, traffic (0-2), trafficSnr, kDb (null = no fading), loss (0-1)
export function scene(spec, s, seconds, seed) {
  const r = rng(seed), list = [];
  const add = (kind, f, t, snr, bw, wave, fade, toa) => { if (t < seconds) list.push({ kind, f, t, snr, bw, wave, fade, toa }); };
  const fade = () => s.kDb === null ? null : fading(s.kDb, r);
  const poisson = (mean, make) => { const g = fade(); for (let t = -mean * Math.log(1 - r()); t < seconds; t -= mean * Math.log(1 - r())) make(t, g); };
  for (let d = 0; d < s.drones; d++) {
    const name = s.mode === "random" ? spec.modes[r.int(0, spec.modes.length)].name : s.mode, m = spec.packets[name];
    const others = Array.from({ length: 40 }, (_, c) => c).filter(c => c !== 20), g = fade(), cfo = r.uniform(-10e3, 10e3);
    const hops = Array.from({ length: 6 }, () => [20, ...r.shuffle([...others])]).flat();  // invented sequence, never a real link's
    const clock = 1 + r.uniform(-50e-6, 50e-6), t0 = r.uniform(0, m.interval);
    for (let n = 0; t0 + n * m.interval * clock < seconds; n++) {
      const t = Math.max(0, t0 + n * m.interval * clock + 20e-6 * r.normal());
      if (r() < s.loss) continue;
      const f = 903.5e6 + 0.6e6 * hops[Math.floor(n / m.hop) % 240] + cfo, reply = n % m.tlm === m.tlm - 1;
      add("drone", f, t, s.snr - (reply ? 6 : 0), 500e3, () => m.mod === "lora" ? lora(m.sf, 500e3, m.toa, r) : fsk(m.toa, 300e3, 100e3, r, 0.8), g, m.toa);
    }
  }
  if (s.traffic) {
    const many = s.traffic, snr = () => s.trafficSnr - r.uniform(0, 10), up = [snr(), snr(), snr()], cf = () => r.uniform(-10e3, 10e3);
    for (let n = 0; n < (many > 1 ? 3 : 1); n++) {
      poisson(0.2, (t, g) => {  // LoRaWAN node
        const sf = r.int(7, 11), sym = 2 ** sf / 125e3, toa = (12.25 + r.int(20, Math.min(40, Math.floor(0.4 / sym - 12.25)) + 1)) * sym;
        add("lorawan", 902.3e6 + 0.2e6 * r.int(0, 64), t, up[n], 125e3, () => lora(sf, 125e3, toa, r), g);
      });
      const meter = snr(), off = cf();
      poisson(0.1, (t, g) => { const d = r.uniform(5e-3, 30e-3); add("meter", 902.4e6 + 0.4e6 * r.int(0, 63) + off, t, meter, 100e3, () => fsk(d, 50e3, 25e3, r), g); });
    }
    const z = snr();
    poisson(0.3, (t, g) => { const d = r.uniform(2e-3, 15e-3); add("zwave", r() < 0.5 ? 908.4e6 : 916e6, t, z, 80e3, () => fsk(d, 40e3, 20e3, r), g); });
    if (many > 1) {
      const dwell = r.uniform(0.1, 0.4), order = r.shuffle(Array.from({ length: 50 }, (_, c) => c)), rs = snr(), g = fade();
      for (let n = 0; n * dwell < seconds; n++)
        add("rfid", 902.75e6 + 0.5e6 * order[n], n * dwell, rs, 500e3, () => rfid(Math.min(dwell, seconds - n * dwell), r), g);
      const gs = snr();
      poisson(0.1, (t, h) => {  // LoRaWAN gateway: the same width and spacing as ExpressLRS
        const sf = r.int(7, 11), toa = (12.25 + r.int(13, 41)) * 2 ** sf / 500e3;
        add("gateway", 923.3e6 + 0.6e6 * r.int(0, 8), t, gs, 500e3, () => lora(sf, 500e3, toa, r), h);
      });
    }
  }
  return list.sort((a, b) => a.t - b.t);
}

export class Band {
  constructor(spec, bursts, seed, noise = true) {
    this.spec = spec; this.next = 0; this.active = []; this.bursts = bursts; this.n0 = 0; this.r = rng(seed ^ 0x5bd1e995);
    this.noise = Float32Array.from({ length: noise ? 1 << 20 : 0 }, () => this.r.normal() / 2);  // two draws per sample sum to power 1/2
  }

  // The next `len` samples as 12-bit integers
  read(i, q) {
    const len = i.length, { noise, spec } = this;
    if (this.re?.length !== len) {
      this.re = new Float32Array(len);
      this.im = new Float32Array(len);
    }
    const { re, im } = this;
    if (!noise.length) { re.fill(0); im.fill(0); }
    if (noise.length) for (let at = 0; at < len; at += 4096) {  // sums of random stretches of one table
      const o = [0, 0, 0, 0].map(() => this.r.int(0, noise.length - 4096));
      for (let n = 0; n < Math.min(4096, len - at); n++) { re[at + n] = noise[o[0] + n] + noise[o[1] + n]; im[at + n] = noise[o[2] + n] + noise[o[3] + n]; }
    }
    for (; this.next < this.bursts.length && this.bursts[this.next].t * FS < this.n0 + len; this.next++) {
      const b = this.bursts[this.next], w = b.wave();
      this.active.push({ b, w, at: Math.round(b.t * FS), done: 0, phase: this.r() * LUT, amp: Math.sqrt(10 ** (b.snr / 10) * b.bw / FS) });
    }
    for (const a of this.active) this.mix(a, re, im);
    this.active = this.active.filter(a => a.done < a.w.n);
    this.n0 += len;
    // Split at the fractional half so the JIT can avoid a branch on each
    // random sign. Adding 0.5 before flooring can misround just below 0.5.
    const clip = x => {
      const lower = Math.floor(x);
      return Math.max(-2048, Math.min(2047, lower + Number(x - lower >= 0.5)));
    };
    for (let n = 0; n < len; n++) { i[n] = clip(re[n] * spec.in_scale); q[n] = clip(im[n] * spec.in_scale); }
  }

  // Keep the original phase additions and Float32 rounding. Only the parameters
  // shared by a run of samples move outside the inner loop.
  mix(a, re, im) {
    const { b, w } = a, step = LUT / FS, mid = b.f - FC;
    let pos = a.done, phase = a.phase, n = a.at + pos - this.n0;
    const stop = Math.min(w.n, pos + re.length - n);
    while (pos < stop) {
      const gain = a.amp * (b.fade ? b.fade((this.n0 + n) / FS, b.f) : 1);
      const end = Math.min(stop, pos + (gain ? 1024 - pos % 1024 : 1));
      if (w.sweep) {
        const { sym, m, bw, head, payload, down0, pay0 } = w.sweep;
        // Both supported bandwidths give a power of two samples per chirp.
        while (pos < end) {
          const down = pos >= down0 && pos < pay0;
          const rel = pos < pay0 ? pos : pos - pay0;
          const symbol = Math.floor(rel / sym);
          const code = down ? 0 : (pos < down0 ? head : payload)[symbol];
          const shift = rel - pos + code * (sym / m);
          const slope = (down ? -bw : bw) / sym;
          const until = Math.min(end, pos + sym - rel % sym, down ? pay0 : Infinity);
          for (; pos < until; pos++, n++) {
            const freq = (((pos + shift) & (sym - 1)) - sym / 2) * slope;
            phase += (mid + freq) * step;
            const p = Math.floor(phase);
            re[n] += gain * SIN[p + LUT / 4 & LUT - 1]; im[n] += gain * SIN[p & LUT - 1];
          }
        }
      } else if (w.bit || w.reader) {
        while (pos < end) {
          const delta = (mid + w.freq(pos)) * step, span = w.bit || 800;
          const until = Math.min(end, pos + span - pos % span);
          // The first 200 samples of each reader symbol can be a ramp.
          const flat = w.reader ? gain * w.amp(pos - pos % span + 200) : gain;
          for (; pos < until; pos++, n++) {
            const g = w.reader && pos % span < 200 ? gain * w.amp(pos) : flat;
            phase += delta;
            const p = Math.floor(phase);
            re[n] += g * SIN[p + LUT / 4 & LUT - 1]; im[n] += g * SIN[p & LUT - 1];
          }
        }
      } else {
        for (; pos < end; pos++, n++) {
          const g = w.amp ? gain * w.amp(pos) : gain;
          phase += (mid + w.freq(pos)) * step;
          const p = Math.floor(phase);
          re[n] += g * SIN[p + LUT / 4 & LUT - 1]; im[n] += g * SIN[p & LUT - 1];
        }
      }
    }
    a.done = pos;
    a.phase = phase;
  }
}
