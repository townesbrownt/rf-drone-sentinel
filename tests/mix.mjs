import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Band, scene, FS, FC } from "../docs/try/signals.js";

const spec = JSON.parse(readFileSync(new URL("../docs/try/spec.json", import.meta.url)));
const LUT = 16384;
const SIN = Float32Array.from({ length: LUT }, (_, n) => Math.sin((2 * Math.PI * n) / LUT));

// Original scalar mixer, independent of the optimized waveform metadata.
class Scalar extends Band {
  mix(a, re, im) {
    const len = re.length;
    const { b, w } = a,
      step = LUT / FS,
      mid = b.f - FC;
    let n = a.at + a.done - this.n0;
    for (let gain = 0; n < len && a.done < w.n; n++, a.done++) {
      if (a.done % 1024 === 0 || !gain) gain = a.amp * (b.fade ? b.fade((this.n0 + n) / FS, b.f) : 1);
      const g = w.amp ? gain * w.amp(a.done) : gain;
      a.phase += (mid + w.freq(a.done)) * step;
      const p = Math.floor(a.phase);
      re[n] += g * SIN[(p + LUT / 4) & (LUT - 1)];
      im[n] += g * SIN[p & (LUT - 1)];
    }
  }
}

const seen = new Set();
for (const [mode, seed, noise] of [
  ["random", 76213, true],
  ["fsk1000", 483, false],
  ["lora25", 96, false],
]) {
  const settings = { drones: 2, mode, snr: 10, loss: 0.1, kDb: noise ? 6 : null, traffic: 2, trafficSnr: 35 };
  const seconds = noise ? 0.25 : 0.08;
  const make = Type => new Type(spec, scene(spec, settings, seconds, seed), seed, noise);
  const fast = make(Band),
    ref = make(Scalar);
  // At exactly zero gain the scalar mixer retries the fade on the next sample.
  if (!noise) for (const band of [fast, ref]) band.bursts[0].fade = t => (t === 0 ? 0 : 1);
  fast.bursts.forEach(b => seen.add(b.kind));
  for (let j = 0; fast.n0 < seconds * FS; j++) {
    const len = [65536, 65536, 113, 65521][j % 4];
    const read = band => {
      const i = new Int16Array(len),
        q = new Int16Array(len);
      if (band === ref) {
        band.re = undefined;
        band.im = undefined;
      }
      band.read(i, q);
      if (band === ref) {
        const clip = x => Math.max(-2048, Math.min(2047, Math.round(x * spec.in_scale)));
        i.set(band.re.map(clip));
        q.set(band.im.map(clip));
      }
      return [i, q, band.re, band.im];
    };
    const expected = read(ref);
    read(fast).forEach((a, k) =>
      assert.ok(Buffer.from(a.buffer).equals(Buffer.from(expected[k].buffer)), `${mode}, block ${j}, array ${k}`)
    );
    assert.deepEqual(
      fast.active.map(a => a.phase),
      ref.active.map(a => a.phase)
    );
  }
}
assert.deepEqual([...seen].sort(), ["drone", "gateway", "lorawan", "meter", "rfid", "zwave"]);
