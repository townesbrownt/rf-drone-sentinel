// Serve docs/ on loopback first. The optional second argument is a folder with playwright-core installed.
import { launch } from "./browser.mjs";

const base = new URL(process.argv[2] || "http://127.0.0.1:8000/");
if (base.hostname !== "127.0.0.1" || base.protocol !== "http:") throw Error("Use a loopback server");
const browser = await launch(process.argv[3]);
try {
  const p = await browser.newPage({ viewport: { width: 1280, height: 940 }, reducedMotion: "reduce" });
  await p.route("**/*", r => r.request().url().startsWith(base.href) ? r.continue() : r.abort());
  await p.goto(new URL("index.html", base).href);
  await p.waitForFunction(() => document.querySelector("#tNow").textContent === "250 ms");
  await p.evaluate(async () => {
    await document.fonts.ready;
    await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
  });
  await p.screenshot({ path: "docs/img/monitor.png", clip: { x: 0, y: 0, width: 1280, height: 1050 } });
} finally {
  await browser.close();
}
