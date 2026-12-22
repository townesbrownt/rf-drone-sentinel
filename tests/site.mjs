// The packet clock on the pages must count the same evidence as the detectors that made the decisions.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dialled, reach, shape, votes } from "../docs/app/evidence.js";
import { play } from "../docs/try/worker.js";

const read = name => JSON.parse(readFileSync(new URL("../docs/" + name, import.meta.url)));

// Monitor: counts stored by the Python tracker (scripts/export_demo.py)
const scene = read("demo/scene.json"), rule = scene.clock_rule, bursts = scene.detections;
for (const b of bursts) b.mode = shape(b, rule);
// Every packet an explanation counts must also be drawn on the dial
const drawn = (list, k, r) => {
  const { ids } = dialled(list, k, null, reach(r, list[k].mode));
  assert.ok(votes(list, k, r).hits.every(j => ids.includes(j)) && ids.includes(k), "dial for burst " + k);
};
let explained = 0;
bursts.forEach((b, k) => {
  if (!b.mode) return assert.equal(b.clock, null);
  const { hits, tested } = votes(bursts, k, rule);
  if (!b.clock) return assert.equal(hits.length, 0);
  assert.deepEqual([b.mode, hits.length, tested.length], b.clock.slice(0, 3), "burst " + k);
  drawn(bursts, k, rule);
  explained++;
});
assert.ok(explained > 150);

// Test bench: counts made by the integer tracker during a round
const spec = read("try/spec.json");
const settings = { drones: 2, mode: "lora200", snr: 12, loss: 0.1, kDb: 6, traffic: 2, trafficSnr: 30, receiver: "normal" };
const round = play(spec, settings, 0.3, 87312), tick = spec.tick * 1e-6, frame = 64e-6;
const fx = { tol_s: spec.tol * tick, context_s: spec.window * frame, modes: Object.fromEntries(spec.modes.map(m => [m.name, { interval: m.interval * tick }])) };
round.bursts.forEach((b, k) => {
  if (!b.mode) return;
  const { hits, tested } = votes(round.bursts, k, fx);
  assert.deepEqual([hits.length, tested.length], [b.hits, b.tested], "round burst " + k);
  drawn(round.bursts, k, fx);
  assert.equal(b.drone, b.tested > 0 && b.hits >= b.need && b.hopped);
});
assert.ok(round.bursts.filter(b => b.drone).length > 20);
for (const m of spec.modes) assert.ok(Math.abs(reach(fx, m.name) - m.window * frame) < 1e-4, m.name);
