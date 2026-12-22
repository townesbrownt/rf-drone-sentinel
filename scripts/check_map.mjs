// node scripts/check_map.mjs URL-of-docs/ [directory containing playwright-core]
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { resolve } from "node:path";
const { chromium } = createRequire(resolve(process.argv[3] || ".", "package.json"))("playwright-core");
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  for (const width of [1280, 390, 320]) {
    const page = await browser.newPage({ viewport: { width, height: 940 }, reducedMotion: "reduce" });
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    page.setDefaultTimeout(5000);
    const url = new URL(process.argv[2]);
    if (url.protocol === "file:") await page.context().setOffline(true);
    else url.pathname += "locate.html";
    url.search = "?t=6&paused";
    await page.goto(url.href);
    await page.locator("#c0 h2").waitFor();
    await page.evaluate(() => document.fonts.ready);
    const tick = () =>
      page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done()))));
    await tick();
    const difference = async () => {
      await tick();
      return page.locator("#map").evaluate(c => {
        const snap = document.createElement("canvas");
        snap.width=c.width; snap.height=c.height;
        const ctx=snap.getContext("2d");
        ctx.drawImage(c,0,0);
        const pixels=ctx.getImageData(0,0,c.width,c.height).data;
        window.reference ??= pixels;
        let changed=0;
        for(let i=0;i<pixels.length;i++) if (Math.abs(pixels[i]-window.reference[i])>8) changed++;
        return changed/pixels.length;
      });
    };
    await difference();
    const ink = await page.locator("#c0").evaluate(el=>getComputedStyle(el).color);
    assert.equal(ink,await page.locator("#c1").evaluate(el=>getComputedStyle(el).color));
    if (process.env.MAP_PREVIEW && width === 1280)
      await page.screenshot({path:process.env.MAP_PREVIEW});
    await page.click("#plus");
    assert.ok(await difference() > 0.01);
    await page.click("#home");
    const residual = await difference();
    assert.ok(residual < 0.0005, "reset pixel difference " + residual);
    await page.selectOption("#focusLink", "1");
    await tick();
    assert.equal(await page.isVisible("#c0"), false);
    for (const mode of ["gap", "silent", "single", "both"]) {
      await page.selectOption("#scenario", mode);
      await tick();
      const text = await page.innerText("#c1");
      if (mode === "gap") assert.match(text, /Last .*ago/);
      if (mode === "silent" || mode === "single") assert.match(text, /No fix/);
      if (mode === "both") assert.match(text, /Position/);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    }
    await page.check("#truth");
    await page.check("#hyp");
    await page.check("#raw");
    await page.click("#play");
    await page.waitForFunction(() => !document.querySelector("#clock").textContent.includes("9.5"));
    await page.click("#play");
    await page.click(".handoff summary");
    const save = async selector => {
      const [file] = await Promise.all([page.waitForEvent("download"),page.click(selector)]);
      return (await import("node:fs/promises")).readFile(await file.path(),"utf8");
    };
    for (const [value, label] of Object.entries({
      unknown: "Unassessed", concern: "Safety review", alert: "Official warning", danger: "Emergency"
    })) {
      await page.selectOption("#incident",value);
      for (const exercise of ["quiet","conflict","old","out","double","agree"]) {
        await page.selectOption("#exercise",exercise);
        assert.equal(await page.innerText("#severity"),label);
        assert.equal(await page.locator("#reports div").count(),3);
        const brief = await page.textContent("#practice");
        assert.ok(brief.includes(label) && brief.includes("TRAINING ONLY"),JSON.stringify({brief,label,errors}));
        assert.ok((await page.innerText("#reviewNote")).length > 20);
      }
    }
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
    assert.equal(await save("#saveBrief"),await page.textContent("#practice"));
    for (let repeat=0;repeat<2;repeat++){
      await page.click("#runChecks");
      await page.waitForSelector("#saveChecks:enabled");
      assert.equal(await page.innerText("#benchStatus"),"14 of 14 passed");
      assert.equal(await page.locator("#checkRows details").count(),14);
    }
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
    const report=JSON.parse(await save("#saveChecks"));
    assert.ok(report.simulation && report.passed && report.cases.length===14);
    assert.deepEqual(errors, []);
    console.log(width, "passed");
    await page.close();
  }
} finally {
  await browser.close();
}
