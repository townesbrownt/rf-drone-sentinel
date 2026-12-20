// node scripts/bench_worker.mjs URL-of-docs/ [directory containing playwright-core]
import { createRequire } from "node:module";
import { resolve } from "node:path";
import assert from "node:assert/strict";
const { chromium } = createRequire(resolve(process.argv[3] || ".", "package.json"))("playwright-core");
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  let expected;
  for (const enabled of [false, true]) {
    const page = await browser.newPage();
    if (!enabled) await page.route("**/channel.wasm", route => route.abort());
    await page.goto(new URL("try/spec.json", process.argv[2]).href);
    const runs = await page.evaluate(async () => {
      const worker = new Worker("worker.js", { type: "module" });
      const job = { settings: { drones: 2, mode: "random", snr: 10, loss: 0.1, kDb: 6, traffic: 2, trafficSnr: 35 },
        seconds: 0.25, seed: 76213 };
      const run = () => new Promise((resolve, reject) => {
        const start = performance.now();
        const timer = setTimeout(() => reject(Error("worker timeout")), 15000);
        worker.onerror = e => reject(Error(e.message));
        worker.onmessage = ({ data }) => {
          if (data.error) reject(Error(data.error));
          if (!data.result) return;
          clearTimeout(timer);
          resolve({ ms: performance.now() - start, path: data.channelizer, result: data.result });
        };
        worker.postMessage(job);
      });
      await run();
      const samples = [await run(), await run(), await run()];
      worker.terminate();
      return samples;
    });
    expected ??= runs[0].result;
    for (const run of runs) {
      assert.deepEqual(run.result, expected);
      assert.equal(run.path, enabled ? "SIMD" : "JS");
    }
    console.log(runs[0].path, "250 ms worker round, median ms", runs.map(r => r.ms).sort((a,b) => a-b)[1]);
    await page.close();
  }
} finally { await browser.close(); }
