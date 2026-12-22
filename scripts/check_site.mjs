// Checks every demo page in Chrome at desktop and phone widths, online or packed:
//   node scripts/check_site.mjs http://127.0.0.1:8000/ [folder containing playwright-core]
//   node scripts/check_site.mjs file:///.../build/sentinel-offline/ [folder]
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { launch } from "./browser.mjs";

const base = new URL(process.argv[2] || "http://127.0.0.1:8000/"), browser = await launch(process.argv[3]);
const save = async (page, selector) => {
  const [file] = await Promise.all([page.waitForEvent("download"), page.click(selector)]);
  return readFile(await file.path(), "utf8");
};
const text = (page, id) => page.textContent("#" + id);
const settle = page => page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
// Share of a canvas that differs from the last one kept, ignoring antialiasing. keep() stores the current picture.
const compare = (page, id, store) => page.locator("#" + id).evaluate((c, store) => {
  const copy = document.createElement("canvas");
  copy.width = c.width; copy.height = c.height;
  const ctx = copy.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(c, 0, 0);
  const now = ctx.getImageData(0, 0, c.width, c.height).data, kept = (window.kept ??= {})[c.id];
  if (store || !kept) { window.kept[c.id] = now; return 0; }
  return now.reduce((n, v, i) => n + (Math.abs(v - kept[i]) > 8), 0) / now.length;
}, store);
const keep = (page, id) => compare(page, id, true), changed = (page, id) => compare(page, id, false);

const PAGES = {
  async index(page) {
    await page.waitForFunction(() => document.querySelector("#tNow").textContent === "250 ms");
    assert.equal(await text(page, "status"), "Drone control link");
    await keep(page, "clock");
    await page.focus("#wf");
    const heads = new Set(), beats = () => page.locator("#links input:checked").count();
    for (let n = 0; n < 30; n++) {
      await page.keyboard.press("ArrowLeft");
      await settle(page);
      heads.add(await text(page, "why").then(t => t.split(/(?<=drone|shape|rhythm|compare|hop)(?=[A-Z0-9])/)[0]));
    }
    assert.ok(heads.has("Called a drone") && heads.size > 1, [...heads].join());
    assert.ok(await changed(page, "clock") > 0.001);
    await page.keyboard.press("Escape");
    // Any burst may be selected, even one shaped like a link that is not here; letting go must bring a beat back
    await page.locator("#scrub").fill("600");
    await page.focus("#wf");
    let without = 0;
    for (let n = 0; n < 12; n++) { await page.keyboard.press("ArrowLeft"); without += !await beats(); }
    assert.ok(without, "expected a burst with another beat");
    await page.keyboard.press("Space");  // resuming lets go of the selection
    await settle(page);
    assert.equal(await beats(), 1);
    assert.match(await text(page, "why"), /^(In step|Listening)/);
    await page.keyboard.press("Space");
    await page.locator("#scrub").fill("250");
    await page.click("#play");
    await page.waitForFunction(() => document.querySelector("#tNow").textContent !== "250 ms");
    await page.click("#play");
    for (const id of ["truth", "names", "others"]) await page.click("#" + id);
    // Clicking a box on the waterfall explains it
    await page.locator("#scrub").fill("250");
    await page.locator("#wf").click({ position: await page.locator("#wf").evaluate(c => ({ x: c.clientWidth * 0.177, y: c.clientHeight * 0.177 })) });
    await settle(page);
    assert.match(await text(page, "why"), /Called a drone|Not /);
  },

  async try(page, width) {
    await page.waitForFunction(() => document.querySelector("#why").textContent.includes("Run a round"));
    if (width !== 1280) return;  // rounds are slow, and the engine does not depend on the width
    await page.click('[data-preset="open"]');
    await page.fill("#seed", "87312");
    const round = async () => {
      await page.click("#go");
      await page.waitForSelector("#share:enabled", { timeout: 30000 });
      return [await text(page, "head"), await text(page, "reason")].join();
    };
    const first = await round();
    assert.match(first, /^Caught in \d+ ms/);
    await keep(page, "screen");
    assert.equal(await round(), first, "the same seed must replay the same round");
    assert.equal(await changed(page, "screen"), 0);
    await page.locator("#rewind").fill("300");
    await settle(page);
    await page.waitForTimeout(200);
    assert.ok(await changed(page, "screen") > 0.001);
    await page.focus("#overlay");
    await page.keyboard.press("ArrowLeft");
    assert.match(await text(page, "why"), /Called a drone.*earlier packets/);
    const reasons = new Set();
    for (let n = 0; n < 60; n++) { await page.keyboard.press("ArrowLeft"); reasons.add((await text(page, "why")).slice(0, 10)); }
    assert.ok(reasons.size > 1, "arrow keys must reach bursts that were not called");
    if (base.protocol !== "file:") {  // a shared link brings back the settings and the seed
      await page.click("#share");
      const url = page.url();
      await page.goto(url);
      assert.equal(await text(page, "head"), "Someone sent you this round");
      assert.equal(await page.inputValue("#seed"), "87312");
      assert.equal(await round(), first);
    }
    await page.click("#sweep");
    await page.waitForSelector("#curveRows tr", { state: "attached", timeout: 30000 });
    await page.click("#sweep");
    assert.match(await text(page, "sweepNote"), /^Stopped/);
    await page.click("#sweep");
    await page.click('[data-preset="none"]');
    await page.click("#sweep");
    assert.ok(await page.isDisabled("#sweep"), "there is no limit to find without a drone");
  },

  async checks(page) {
    for (let repeat = 0; repeat < 2; repeat++) {
      await page.waitForSelector("#saveChecks:enabled");
      assert.equal(await text(page, "benchStatus"), "14 of 14 passed");
      assert.equal(await page.locator("#checkRows tr").count(), 14);
      if (!repeat) await page.click("#runChecks");
    }
    const report = JSON.parse(await save(page, "#saveChecks"));
    assert.ok(report.simulation && report.passed && report.cases.length === 14);
  },

  async locate(page) {
    await page.waitForSelector("#c0 h2");
    await settle(page);
    await keep(page, "map");
    await page.click("#plus");
    await settle(page);
    assert.ok(await changed(page, "map") > 0.001);
    await page.click("#home");
    await settle(page);
    assert.ok(await changed(page, "map") < 0.0005, "Fit must restore the view");
    assert.match(await text(page, "why"), /Same beat/);
    await page.selectOption("#focusLink", "1");
    await settle(page);
    assert.equal(await page.isVisible("#c0"), false);
    for (const [mode, card, clock] of [["gap", /Last .*ago/, /Same beat|Handset only/], ["silent", /No fix/, /No packets|Same beat/],
      ["single", /No fix/, /No packets/], ["both", /Position/, /Same beat/]]) {
      await page.selectOption("#scenario", mode);
      await settle(page);
      assert.match(await text(page, "c1"), card, mode);
      assert.match(await text(page, "why"), clock, mode);
    }
    for (const id of ["truth", "hyp", "raw"]) await page.check("#" + id);
    await page.click("#play");
    await page.waitForFunction(() => document.querySelector("#clockText").textContent !== "9.5 s");
    await page.click("#play");
  },

  async response(page) {
    const levels = { unknown: "Unassessed", concern: "Safety review", alert: "Official warning", danger: "Emergency" };
    for (const [value, label] of Object.entries(levels)) {
      await page.selectOption("#incident", value);
      for (const report of ["quiet", "conflict", "old", "out", "double", "agree"]) {
        await page.selectOption("#exercise", report);
        assert.equal(await text(page, "severity"), label, "reports must never change the incident level");
        assert.equal(await page.locator("#reports div").count(), 3);
        assert.ok((await text(page, "practice")).includes(label));
      }
    }
    const saved = await save(page, "#saveBrief");
    assert.equal(saved, await text(page, "practice"));
    assert.match(saved, /^TRAINING ONLY/);
  },
};

async function visit(name, width) {
  const context = await browser.newContext({ viewport: { width, height: 940 }, reducedMotion: "reduce", offline: base.protocol === "file:" });
  const page = await context.newPage(), errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.setDefaultTimeout(10000);
  await page.goto(new URL(name + ".html", base).href);
  await page.evaluate(() => document.fonts.ready);
  await page.waitForLoadState("networkidle");
  await PAGES[name](page, width);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "page scrolls sideways");
  assert.deepEqual(errors, []);
  await context.close();
  console.log(name, width, "passed");
}

try {
  for (const width of [1280, 390, 320]) await Promise.all(Object.keys(PAGES).map(name => visit(name, width).catch(e => { e.message = `${name} at ${width}: ${e.message}`; throw e; })));
  if (base.protocol !== "file:") for (const [hash, target] of [["acceptance", "checks"], ["response-review", "response"]]) {
    const page = await browser.newPage();
    await page.goto(new URL("locate.html#" + hash, base).href);
    await page.waitForURL("**/" + target + ".html");
  }
  console.log("All pages passed.");
} finally { await browser.close(); }
