import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { atTime, scenario, snapshot, separation } from "../docs/app/replay.js";

const data = JSON.parse(readFileSync(new URL("../docs/demo/locate.json", import.meta.url)));
assert.equal(atTime([], 0), -1);
for (const mode of ["both", "gap", "silent", "single"]) {
  const d = scenario(data, mode);
  for (const t of [0, 0.03, 6.9, 7, 9.5, 12, 14, 20]) {
    const pairs = snapshot(d.tracks, t);
    for (const pair of pairs) {
      for (const { h } of Object.values(pair)) assert.ok(h[0] <= t);
      if (mode === "single" || t === 0) assert.deepEqual(pair, {});
      if (mode === "gap" && t === 9.5) {
        assert.equal(pair.drone.stale, true);
        assert.equal(pair.drone.speed, null);
        assert.equal(pair.pilot.stale, false);
        assert.equal(separation(pair), null);
      }
      if (mode === "gap" && t === 14) assert.ok(separation(pair) > 0);
    }
    if (mode === "silent") assert.deepEqual(pairs[1], {});
  }
  for (const index of Object.keys(d.hyperbolas)) assert.ok(d.fixes[index][7]);
  if (mode === "single") assert.equal(d.fixes.length, 0);
  if (mode === "silent") assert.ok(d.fixes.every(f => f[6] === 0));
}
assert.equal(data.sensors.length, 5);
assert.equal(data.tracks.length, 4);
