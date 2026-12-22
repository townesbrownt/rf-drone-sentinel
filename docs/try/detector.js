// The FPGA detector in JavaScript, one 256-sample block at a time. Same integers as the Python specification
// (sentinel.fixed, detect_fx, display_fx) and so as rtl/sentinel_top.sv; tests/test_try_js.py checks every step.
// All values stay below 2^53, so doubles hold them exactly.

const N = 256, AVG = 8;

export class Channelizer {
  constructor(spec) {
    this.h = Float64Array.from(spec.coef); this.taps = spec.coef.length / N; this.firInv = 2 ** -spec.fir_shift;
    this.wr = Float64Array.from(spec.tw_re); this.wi = Float64Array.from(spec.tw_im);
    this.one = 2 ** (spec.b_tw - 1); this.lim = 2 ** (spec.b_fft - 1);
    this.wr[0] = this.one; this.wi[0] = 0; this.wr[64] = 0; this.wi[64] = -this.one;  // trivial twiddles are exact
    this.hi = new Float64Array(this.taps * N); this.hq = new Float64Array(this.taps * N);
    this.n = 0; this.re = new Float64Array(N); this.im = new Float64Array(N);
    this.yi = new Float64Array(N); this.yq = new Float64Array(N);
    this.rev = Uint8Array.from({ length: N }, (_, k) => parseInt(k.toString(2).padStart(8, "0").split("").reverse().join(""), 2));
  }

  // One block of samples in; true when yi/yq hold a frame (natural FFT order)
  push(i, q, at) {
    const { h, hi, hq, taps, re, im, wr, wi, rev, yi, yq, firInv, lim } = this, inv = 0.5 / this.one;
    const slot = this.n++ % taps;
    for (let k = 0; k < N; k++) { hi[slot * N + k] = i[at + k]; hq[slot * N + k] = q[at + k]; }
    if (this.n < taps) return false;
    re.fill(0); im.fill(0);
    for (let p = 0; p < taps; p++) {
      const from = (slot + 1 + p) % taps * N, c = p * N;
      for (let k = 0; k < N; k++) { re[k] += hi[from + k] * h[c + k]; im[k] += hq[from + k] * h[c + k]; }
    }
    for (let k = 0; k < N; k++) { re[k] = round(re[k], firInv, lim); im[k] = round(im[k], firInv, lim); }
    for (let span = N / 2, step = 1; span >= 1; span >>= 1, step <<= 1) {
      for (let base = 0; base < N; base += 2 * span) {
        for (let a = base, w = 0; a < base + span; a++, w += step) {
          const b = a + span, ar = re[a], ai = im[a], br = re[b], bi = im[b], dr = ar - br, di = ai - bi;
          re[a] = round(ar + br, 0.5, lim); im[a] = round(ai + bi, 0.5, lim);
          re[b] = round(dr * wr[w] - di * wi[w], inv, lim);
          im[b] = round(dr * wi[w] + di * wr[w], inv, lim);
        }
      }
    }
    for (let k = 0; k < N; k++) { yi[k] = re[rev[k]]; yq[k] = im[rev[k]]; }
    return true;
  }
}

// x * inv (a negative power of two, so exact), rounded to nearest, ties to even, then saturated. Adding 1.5 * 2^52
// pushes the fraction out of the double, and IEEE 754 addition rounds exactly that way.
const MAGIC = 6755399441055744;
function round(x, inv, lim) {
  const y = x * inv + MAGIC - MAGIC;
  return y < -lim ? -lim : y >= lim ? lim - 1 : y;
}

const bits = v => v < 4294967296 ? 32 - Math.clz32(v) : 64 - Math.clz32(Math.floor(v / 4294967296));
const encode = p => { const e = Math.max(bits(p) - 10, 0); return e * 1024 + Math.floor(p / 2 ** e); };
const decode = c => (c % 1024) * 2 ** (c >> 10);
const log = c => (c >> 10) * 512 + (c % 1024);

export class Cells {
  constructor(spec) {
    Object.assign(this, { grow_t: spec.grow, seed_t: spec.seed, n: 0 });
    this.sum = new Float64Array(N); this.code = new Int32Array(N); this.sorted = new Int32Array(33);
    this.floor = new Int32Array(N); this.grow = new Uint8Array(N); this.seed = new Uint8Array(N);
    this.ex = new Float64Array(N); this.level = new Uint8Array(N);
  }

  // One channelizer frame in; true when an averaged frame (grow, seed, ex, level) is ready
  push(yi, yq) {
    const { sum, code, sorted } = this;
    for (let k = 0; k < N; k++) sum[k] += yi[k] * yi[k] + yq[k] * yq[k];
    if (++this.n % AVG) return false;
    for (let k = 0; k < N; k++) { code[k ^ 128] = encode(sum[k]); sum[k] = 0; }
    for (let j = 0; j < 33; j++) sorted[j] = code[(j - 16) & 255];
    sorted.sort();
    for (let k = 0; k < N; k++) {
      const f = sorted[16], p = code[k], pv = decode(p), fv = decode(f);
      this.floor[k] = f;
      this.grow[k] = pv * 256 > fv * this.grow_t; this.seed[k] = pv * 256 > fv * this.seed_t;
      this.ex[k] = pv - fv;
      this.level[k] = Math.min(15, Math.max(0, (log(p) - log(f) - 512) >> 8));
      const out = code[(k - 16) & 255], add = code[(k + 17) & 255];  // slide the window: one out, one in
      let j = sorted.indexOf(out);
      while (j < 32 && sorted[j + 1] < add) { sorted[j] = sorted[j + 1]; j++; }
      while (j > 0 && sorted[j - 1] > add) { sorted[j] = sorted[j - 1]; j--; }
      sorted[j] = add;
    }
    return true;
  }
}

export class Extractor {
  constructor(spec) {
    this.c = spec; this.slots = Array(spec.slots).fill(null);
    this.acc = new Float64Array(N); this.on = new Int32Array(N); this.t = 0; this.dropped = 0;
  }

  // One averaged frame in; returns the bursts that ended
  push(grow, seed, ex) {
    const { c, slots, acc, on } = this, t = this.t++, out = [], steady = new Uint8Array(N), runs = [];
    for (let k = 0; k < N; k++) steady[k] = on[k] >= c.steady;
    for (let k = 0; k < N; k++) {
      const near = grow[k] || (k > 0 && grow[k - 1]) || (k < N - 1 && grow[k + 1]);
      on[k] = near ? Math.min(on[k] + 1, c.steady + c.decay) : Math.max(on[k] - c.decay, 0);
      if (!grow[k] || steady[k]) continue;
      const r = runs[runs.length - 1];
      if (r && k - r[1] <= 2) { r[1] = k; r[2] ||= !!seed[k]; } else runs.push([k, k, !!seed[k]]);
    }
    for (const [a, b, s] of runs) {
      let x = null;
      for (let i = 0; i < slots.length; i++) {
        const y = slots[i];
        if (!y || y.k0 > b + 1 || a > y.k1 + 1) continue;
        if (!x) { x = y; continue; }
        slots[i] = null;
        x.k0 = Math.min(x.k0, y.k0); x.k1 = Math.max(x.k1, y.k1); x.first = Math.min(x.first, y.first); x.seeded ||= y.seeded;
      }
      if (x) { x.k0 = Math.min(x.k0, a); x.k1 = Math.max(x.k1, b); x.last = t; x.seeded ||= s; }
      else if (slots.includes(null)) slots[slots.indexOf(null)] = { k0: a, k1: b, first: t, last: t, seeded: s };
      else this.dropped++;
    }
    const cover = new Uint8Array(N);
    for (let i = 0; i < slots.length; i++) {
      const x = slots[i];
      if (!x) continue;
      if (t - x.last > c.gap || t - x.first >= c.max_len - 1) {
        slots[i] = null;
        const length = x.last - x.first + 1;
        let peak = 0, lo = -1, hi = -1;
        for (let k = x.k0; k <= x.k1; k++) peak = Math.max(peak, acc[k]);
        for (let k = x.k0; k <= x.k1; k++) if (4 * acc[k] >= peak) { if (lo < 0) lo = k; hi = k; }
        if (x.seeded && length >= c.min_len && peak > 0) out.push({ start: x.first, length, lo, hi, closed: t });
      } else cover.fill(1, x.k0, x.k1 + 1);
    }
    for (let k = 0; k < N; k++) acc[k] = cover[k] ? acc[k] + (steady[k] ? 0 : ex[k]) : 0;
    return out;
  }
}

export class Tracker {
  constructor(spec) { this.c = spec; this.hist = []; this.last = [-Infinity, -Infinity]; this.f = null; this.diff = -Infinity; }

  // One burst in; sets b.mode, b.drone and b.alert, and why: b.hits of b.tested earlier packets on its beat, b.need required
  push(b) {
    const { c, hist } = this, width = b.hi - b.lo + 1, f = b.lo + b.hi;
    b.mode = width < c.widths[0] || width > c.widths[1] ? -1 : c.modes.findIndex(m => b.length >= m.len_min && b.length <= m.len_max);
    b.drone = b.alert = b.hopped = false; b.tested = b.hits = b.need = 0;
    if (b.mode < 0) return b;
    const m = c.modes[b.mode], phase = b.start * c.tick % m.interval;
    let n = 0, hits = 0, hopped = false;
    for (let j = hist.length - 1; j >= Math.max(0, hist.length - c.history); j--) {
      const h = hist[j], age = b.start - h.start;
      if (age > m.window + c.max_len || n === c.max_n) break;
      if (h.mode !== b.mode || age < 0 || age > m.window) continue;
      n++;
      const d = Math.abs(phase - h.phase);
      if (Math.min(d, m.interval - d) <= c.tol && 2 * age * c.tick >= m.interval) { hits++; hopped ||= Math.abs(f - h.f) >= c.min_hop; }
    }
    b.tested = n; b.hits = hits; b.need = c.min_hits[b.mode][n]; b.hopped = hopped;
    b.drone = n > 0 && hits >= b.need && hopped;
    hist.push({ mode: b.mode, start: b.start, phase, f });
    if (hist.length > 2 * c.history) hist.splice(0, c.history);
    if (b.drone) {
      if (this.f !== null && Math.abs(f - this.f) >= c.min_hop) this.diff = this.last[1];
      b.alert = b.closed - this.last[0] <= c.window && b.closed - this.diff <= c.window;
      this.last = [this.last[1], b.closed]; this.f = f;
    }
    return b;
  }
}

// The FPGA's own 640x480 screen, from the same cells and bursts.
export class Screen {
  constructor(spec) {
    this.c = spec; this.rows = []; this.frames = 0; this.alertAt = -Infinity;
    this.text = new Uint8Array(80 * 640);
    spec.overlay.forEach((w, n) => { for (let b = 0; b < 32; b++) this.text[n * 32 + b] = w >>> (31 - b) & 1; });
  }

  get lit() { return this.frames - 1 - this.alertAt < this.c.window; }

  add(level) {
    if (this.frames++ % 32 === 0) this.rows.push({ level: new Uint8Array(N), drone: new Uint8Array(N) });
    const row = this.rows[this.rows.length - 1].level;
    for (let k = 0; k < N; k++) if (level[k] > row[k]) row[k] = level[k];
  }

  mark(b) {
    if (b.alert) this.alertAt = b.closed;
    if (b.drone) for (let r = b.start >> 5; r <= (b.start + b.length - 1) >> 5; r++) this.rows[r].drone.fill(1, b.lo, b.hi + 1);
  }

  // 12-bit colours, 640 x 480, for the picture with row `last` at the top
  picture(out = new Uint16Array(640 * 480), last = this.rows.length - 1, lit = this.lit) {
    const { c, text } = this;
    out.fill(c.bg);
    for (let r = 0; r < 200; r++) {
      const row = this.rows[last - r];
      for (let x = 0; x < 512; x++) {
        const k = x >> 1, v = row ? (row.drone[k] ? c.copper : c.teal)[row.level[k]] : c.teal[0];
        out[(40 + 2 * r) * 640 + 64 + x] = out[(41 + 2 * r) * 640 + 64 + x] = v;
      }
    }
    for (let n = 0; n < text.length; n++) if (text[n]) out[n < 25600 ? n : n + 400 * 640] = c.text;
    for (const [[a, b], on, colour] of [[c.lamp_scan, !lit, c.lit_scan], [c.lamp_drone, lit, c.lit_drone]])
      for (let y = 8; y < 32; y++) for (let x = a; x < b; x++)
        out[y * 640 + x] = text[y * 640 + x] ? (on ? c.bg : c.dim) : on ? colour : c.panel;
    return out;
  }
}

// Samples in, bursts and screen out.
// A separate instance owns each stream's filter history. The scalar channelizer
// remains the reference and handles browsers without WebAssembly SIMD.
export class VectorChannelizer {
  constructor(spec, module) {
    if (spec.coef.length !== 2048 || spec.b_fft !== 18 || spec.b_tw !== 18 || spec.fir_shift !== 12)
      throw Error("Incompatible SIMD format");
    const { memory, buffer, push } = new WebAssembly.Instance(module).exports;
    const offset = buffer();
    const plane = n => new Float64Array(memory.buffer, offset + n * N * 8, N);
    this.i = plane(0); this.q = plane(1);
    new Float64Array(memory.buffer, offset + 2 * N * 8, 2048).set(spec.coef);
    const wr = plane(10), wi = plane(11), ref = new Channelizer(spec);
    for (let span = 128; span >= 2; span /= 2) {
      for (let j = 0; j < span; j++) {
        const w = j * 128 / span;
        wr[span+j] = ref.wr[w] / 262144;
        wi[span+j] = ref.wi[w] / 262144;
      }
    }
    this.yi = plane(12); this.yq = plane(13);
    this.run = push;
  }

  push(i, q, at) {
    this.i.set(i.subarray(at, at + N));
    this.q.set(q.subarray(at, at + N));
    return !!this.run();
  }
}

export class Detector {
  constructor(spec) {
    this.ch = spec.simd ? new VectorChannelizer(spec, spec.simd) : new Channelizer(spec); this.cells = new Cells(spec); this.extract = new Extractor(spec);
    this.tracker = new Tracker(spec); this.screen = new Screen(spec);
  }

  // I and Q as integers, a multiple of 256 samples; returns the bursts that ended
  push(i, q) {
    const out = [], { cells } = this;
    for (let at = 0; at < i.length; at += N) {
      if (!this.ch.push(i, q, at) || !cells.push(this.ch.yi, this.ch.yq)) continue;
      this.screen.add(cells.level);
      for (const b of this.extract.push(cells.grow, cells.seed, cells.ex)) { this.screen.mark(this.tracker.push(b)); out.push(b); }
    }
    return out;
  }
}
