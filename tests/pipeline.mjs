// Use the real source and receiver with asynchronous transferable messages.
// Check each block before the consumer applies any simulated receiver fault.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { pipeline, play } from "../docs/try/worker.js";
import { Band, scene } from "../docs/try/signals.js";

const spec = JSON.parse(readFileSync(new URL("../docs/try/spec.json", import.meta.url)));
const settings = { drones: 2, mode: "random", snr: 10, loss: 0.1, kDb: 6, traffic: 2, trafficSnr: 35 };
const noop = () => {};
let serial = 0;
for (const [seconds, receiver, fault] of [
  [0.002, "normal"],
  [0.009, "normal"],
  [0.12, "gaps"],
  [0.04, "overload"],
  [0.04, "normal", "order"],
]) {
  const seed = 87312 + serial++;
  const job = { seconds, settings: { ...settings, receiver }, seed };
  const reference = new Band(spec, scene(spec, job.settings, seconds, seed), seed);
  const blocks = Math.ceil((seconds * 32e6) / 65536);
  let outstanding = 0,
    peak = 0,
    consumed = 0,
    terminated = false,
    port;
  globalThis.self = {
    postMessage(data, transfer) {
      const message = structuredClone(data, { transfer });
      assert.equal(data.i.byteLength, 0);
      const i = new Int16Array(65536),
        q = new Int16Array(65536);
      reference.read(i, q);
      assert.deepEqual(message.i, i);
      assert.deepEqual(message.q, q);
      if (fault && message.n === 2) message.n++;
      outstanding--;
      port.onmessage({ data: message });
    },
  };
  await import(`../docs/try/producer.js?case=${serial}`);
  class Source {
    constructor() {
      port = this;
    }
    postMessage(data, transfer) {
      const message = structuredClone(data, { transfer });
      assert.equal(data.q.byteLength, 0);
      peak = Math.max(peak, ++outstanding);
      setImmediate(() => {
        if (!terminated) self.onmessage({ data: message });
      });
    }
    terminate() {
      terminated = true;
    }
  }
  const run = pipeline(spec, job, () => consumed++, Source);
  if (fault) {
    await assert.rejects(run, /Unexpected signal block/);
    assert.equal(consumed, 1);
  } else {
    assert.deepEqual(await run, play(spec, job.settings, seconds, seed));
    assert.equal(consumed, blocks);
    assert.equal(peak, Math.min(blocks, 4));
    assert.equal(outstanding, 0);
  }
  assert.ok(terminated);
}
delete globalThis.self;
class Blocked {
  constructor() {
    throw Error("Nested workers unavailable");
  }
}
assert.equal(await pipeline(spec, { settings, seconds: 0.01, seed: 0 }, noop, Blocked), undefined);
