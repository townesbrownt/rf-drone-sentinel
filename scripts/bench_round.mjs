// node scripts/bench_round.mjs — fixed input across runs. No graphics or network requests.
import { readFileSync } from "node:fs";
import { Detector } from "../docs/try/detector.js";
import { Band, scene, FS } from "../docs/try/signals.js";
import { play } from "../docs/try/worker.js";
import { CaptureHealth } from "../docs/try/health.js";
import assert from "node:assert/strict";

const spec = JSON.parse(readFileSync(new URL("../docs/try/spec.json", import.meta.url)));
const settings = { drones: 2, mode: "random", snr: 10, loss: 0.1, kDb: 6, traffic: 2, trafficSnr: 35 };
const seed = 76213,
  seconds = 0.25,
  size = 65536,
  chunks = Math.ceil((seconds * FS) / size);
function run() {
  const start = performance.now();
  const band = new Band(spec, scene(spec, settings, seconds, seed), seed),
    d = new Detector(spec);
  const i = new Int16Array(size),
    q = new Int16Array(size),
    health = new CaptureHealth();
  let signal = 0,
    monitor = 0,
    filter = 0,
    downstream = 0,
    bursts = 0;
  for (let n = 0; n < chunks; n++) {
    let t = performance.now();
    band.read(i, q);
    signal += performance.now() - t;
    t = performance.now();
    health.push(i, q);
    monitor += performance.now() - t;
    // Time a separate channelizer on a fresh detector below, avoiding timers inside FFT loops.
    t = performance.now();
    bursts += d.push(i, q).length;
    downstream += performance.now() - t;
  }
  const total = performance.now() - start;
  const probe = new Detector(spec),
    t = performance.now();
  for (let n = 0; n < chunks; n++) for (let at = 0; at < size; at += 256) probe.ch.push(i, q, at);
  filter = performance.now() - t;
  return { signal, monitor, detector: downstream, channelizerProbe: filter, total, bursts };
}
const full = () => play(spec, settings, seconds, seed);
const gold = full();
if (!process.argv.includes("--scalar"))
  spec.simd = new WebAssembly.Module(readFileSync(new URL("../docs/try/channel.wasm", import.meta.url)));
console.log(spec.simd ? "SIMD" : "Scalar");
run();
const samples = [];
for (let j = 0; j < 3; j++) {
  const result = run(),
    t = performance.now(),
    outcome = full();
  result.round = performance.now() - t;
  assert.deepEqual(outcome, gold);
  samples.push(result);
}
console.log("250 ms synthetic busy scene, median ms except burst count. Probe repeats last block.");
for (const k of Object.keys(samples[0]))
  console.log(
    k,
    samples
      .map(s => s[k])
      .sort((a, b) => a - b)[1]
      .toFixed(2)
  );
