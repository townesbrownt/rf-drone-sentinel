import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Channelizer, VectorChannelizer } from "../docs/try/detector.js";
import { rng } from "../docs/try/signals.js";

const file = name => readFileSync(new URL("../docs/try/" + name, import.meta.url));
const spec = JSON.parse(file("spec.json"));
const module = new WebAssembly.Module(file("channel.wasm"));
const random = rng(71321);
assert.throws(() => new VectorChannelizer({ ...spec, b_fft: 17 }, module));
for (const sample of [
  () => 0, () => 2047, () => -2048,
  j => j % 2 ? -2048 : 2047,
  j => j === 257 ? 2047 : 0,
  () => random.int(-2048, 2048),
  () => random.int(-32768, 32768),
]) {
  const ref = new Channelizer(spec), simd = new VectorChannelizer(spec, module);
  const i = Int16Array.from({ length: 256 * 96 }, (_, j) => sample(j));
  const q = Int16Array.from(i, (_, j) => sample(j+1));
  for (let at = 0; at < i.length; at += 256) {
    const ready = ref.push(i, q, at);
    assert.equal(simd.push(i, q, at), ready);
    if (!ready) continue;
    for (let k = 0; k < 256; k++) {
      assert.ok(simd.yi[k] === ref.yi[k] && simd.yq[k] === ref.yq[k], `at ${at}, bin ${k}`);
    }
  }
}
