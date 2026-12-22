// node scripts/bench_pipeline.mjs URL-of-docs/ [directory containing playwright-core]
import { launch } from "./browser.mjs";
const browser = await launch(process.argv[3]);
try {
  const page = await browser.newPage();
  await page.goto(new URL("try/spec.json", process.argv[2]).href);
  const results = await page.evaluate(async () => {
    const settings = { drones: 2, mode: "random", snr: 10, loss: 0.1, kDb: 6, traffic: 2, trafficSnr: 35 };
    const open = { drones: 1, mode: "lora200", snr: 15, loss: 0, kDb: 14, traffic: 0, trafficSnr: 15 };
    function round(serial, seed, receiver = "normal", seconds = 1, preset = "town") {
      return new Promise((resolve, reject) => {
        const start = performance.now();
        const w = new Worker("worker.js", { type: "module" });
        let picture,
          blocks = 0;
        const timer = setTimeout(() => fail("worker timeout"), 20000);
        function stop() {
          clearTimeout(timer);
          w.terminate();
        }
        function fail(error) {
          stop();
          reject(Error(error));
        }
        w.onerror = e => fail(e.message);
        w.onmessage = ({ data }) => {
          if (data.error) return fail(data.error);
          if (data.picture) {
            if (data.health.blocks <= blocks) return fail("non-monotonic progress");
            blocks = data.health.blocks;
            picture = new Uint8Array(data.picture);
          }
          if (!data.result) return;
          const ms = performance.now() - start;
          stop();
          if (!picture || blocks !== Math.ceil((seconds * 32e6) / 65536)) return fail("missing final frame");
          resolve({
            ms,
            picture,
            result: JSON.stringify(data.result),
            path: data.pipeline,
            channel: data.channelizer,
          });
        };
        w.postMessage({ serial, settings: { ...(preset === "open" ? open : settings), receiver }, seed, seconds });
      });
    }
    await round(true, 76213, "normal", 0.25);
    await round(false, 76213, "normal", 0.25);
    const rows = [];
    for (const [seed, receiver, seconds, preset = "town"] of [
      [87312, "normal", 1],
      [87313, "normal", 1],
      [87314, "normal", 1],
      [87312, "normal", 1, "open"],
      [730524, "gaps", 0.25],
      [730524, "overload", 0.25],
    ]) {
      const first = rows.length % 2 === 0;
      const a = await round(first, seed, receiver, seconds, preset),
        b = await round(!first, seed, receiver, seconds, preset);
      if (
        a.result !== b.result ||
        a.picture.length !== b.picture.length ||
        !a.picture.every((v, i) => v === b.picture[i])
      )
        throw Error("serial and buffered results differ");
      const [serial, buffered] = first ? [a, b] : [b, a];
      if (serial.path !== "serial" || buffered.path !== "buffered" || serial.channel !== buffered.channel)
        throw Error("requested worker paths were not exercised");
      rows.push({
        seed,
        preset,
        receiver,
        seconds,
        serial: Math.round(serial.ms),
        buffered: Math.round(buffered.ms),
        path: buffered.path,
        channel: buffered.channel,
      });
    }
    return rows;
  });
  console.table(results);

  // Exercise the actual form while a round is active, then compare replay
  // with a browser that cannot start the nested source worker.
  await page.addInitScript(() => {
    window.Worker = class extends Worker {
      constructor(...args) {
        super(...args);
        this.addEventListener("message", ({ data }) => {
          if (data.result) window.finishedPath = data.pipeline;
        });
      }
    };
  });
  const shared = new URL("try.html?drones=2&mode=random&snr=10&loss=10&fade=6&traffic=2&tsnr=35", process.argv[2]).href;
  await page.goto(shared);
  await page.click('[data-preset="town"]');
  await page.fill("#seed", "87312");
  await page.click("#go");
  await page.waitForFunction(() => parseInt(document.querySelector("#quality").textContent) > 10);
  await page.click("#go");
  if ((await page.textContent("#head")) !== "Stopped") throw Error("stop failed");
  await page.fill("#seed", "");
  await page.click("#reuse");
  if ((await page.inputValue("#seed")) !== "87312") throw Error("seed changed");
  async function replay() {
    await page.click("#go");
    await page.waitForFunction(() => document.querySelector("#go").textContent === "Run the round");
    if (!(await page.textContent("#quality")).startsWith("489 blocks")) throw Error("incomplete round");
    return page.evaluate(
      () =>
        ["head", "reason", "count", "quality"].map(id => document.getElementById(id).textContent).join("|") +
        document.querySelector("#screen").toDataURL()
    );
  }
  const normal = await replay();
  if (await page.evaluate(() => window.finishedPath) !== "buffered") throw Error("no producer");
  // Restrict only the detector worker. Chrome can load a nested module
  // without going through the page's request interception.
  await page.route("**/try/worker.js", async route => {
    const response = await route.fetch();
    await route.fulfill({ response, headers: { ...response.headers(), "content-security-policy": "worker-src 'none'" } });
  });
  await page.goto(shared + "&seed=87312"); // one worker serves every round, so a new page is needed to block it
  const fallback = await replay();
  if (await page.evaluate(() => window.finishedPath) !== "serial") throw Error("producer was not blocked");
  if (normal !== fallback) throw Error("serial fallback mismatch");
  console.log("Stop, replay and blocked producer passed.");
} finally {
  await browser.close();
}
