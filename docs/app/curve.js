// "Find its limit": replays the current settings at several signal strengths and draws the share of packets recognised.
import { $, C, MONO, fonts, rgba, say, textScale } from "./page.js";

const STRENGTHS = [-9, -6, -3, 0, 3, 6, 9], SCENES = 3, SECONDS = 1;
const dB = v => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v) + " dB";

export function curve(settings) {
  const canvas = $("curve"), ctx = canvas.getContext("2d"), W = canvas.width;
  let now = null, before = null, workers = [], ready = true;

  function draw() {
    const k = textScale(canvas), H = canvas.height = k > 1.6 ? 820 : 380;  // taller on a phone
    const size = 15 * k, L = 58 * k, R = W - 24, T = 26, B = H - 40 * k;
    const x = s => L + (s - STRENGTHS[0] + 0.7) / (STRENGTHS.at(-1) - STRENGTHS[0] + 1.4) * (R - L), y = p => B - p * (B - T);
    ctx.fillStyle = C.bg; ctx.fillRect(0, 0, W, H);
    ctx.font = `${size}px ${MONO}`; ctx.lineWidth = 1; ctx.fillStyle = C.muted;
    for (const p of [0, 0.5, 1]) {
      ctx.strokeStyle = C.line; ctx.beginPath(); ctx.moveTo(L, y(p)); ctx.lineTo(R, y(p)); ctx.stroke();
      ctx.textAlign = "right"; ctx.fillText(p * 100 + "%", L - 10, y(p) + size * 0.35);
    }
    ctx.textAlign = "center";
    for (const s of STRENGTHS) ctx.fillText(k > 1.6 ? String(s).replace("-", "−") : dB(s), x(s), H - 14 * k);
    const line = (points, colour, width) => {
      const done = points.filter(p => p.sent);
      ctx.strokeStyle = colour; ctx.lineWidth = width; ctx.lineJoin = "round"; ctx.beginPath();
      done.forEach((p, i) => ctx[i ? "lineTo" : "moveTo"](x(p.snr), y(p.found / p.sent)));
      ctx.stroke();
      return done;
    };
    if (before) {
      const end = line(before, rgba(C.text, 0.4), 2).at(-1);
      if (end) { ctx.fillStyle = C.muted; ctx.textAlign = "right"; ctx.fillText("last run", x(end.snr) - 6, y(end.found / end.sent) + size * 1.5); }
    }
    if (!now) {
      ctx.fillStyle = C.muted; ctx.textAlign = "center"; ctx.fillText("The curve will appear here", (L + R) / 2, y(0.5) - size);
      return;
    }
    for (const p of line(now, C.drone, 3)) {
      const [lo, hi] = [Math.min(...p.shares), Math.max(...p.shares)];
      ctx.strokeStyle = rgba(C.drone, 0.55); ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(x(p.snr), y(lo)); ctx.lineTo(x(p.snr), y(hi)); ctx.stroke();
      ctx.fillStyle = C.drone; ctx.beginPath(); ctx.arc(x(p.snr), y(p.found / p.sent), 7, 0, 2 * Math.PI); ctx.fill();
    }
  }

  function table() {
    $("curveData").hidden = !now;
    $("curveRows").replaceChildren(...(now ?? []).filter(p => p.rounds).map(p => {
      const tr = document.createElement("tr");
      for (const text of [dB(p.snr), p.sent ? `${Math.round(100 * p.found / p.sent)}% (${p.found} of ${p.sent})` : "none sent", `${p.caught} of ${p.rounds}`])
        tr.append(Object.assign(document.createElement("td"), { textContent: text }));
      return tr;
    }));
  }

  function stop(note) {
    for (const w of workers) w.terminate();
    workers = [];
    $("sweep").disabled = !ready;
    say("sweep", "Measure the curve"); say("sweepNote", note);
  }

  function start() {
    if (workers.length) return stop("Stopped. The points so far are kept.");
    if (now?.every(p => p.rounds === SCENES)) before = now;
    now = STRENGTHS.map(snr => ({ snr, sent: 0, found: 0, rounds: 0, caught: 0, shares: [] }));
    const base = { ...settings(), receiver: "normal" }, first = crypto.getRandomValues(new Uint32Array(1))[0], began = performance.now();
    // Middle strengths first, where the curve bends. The same scenes at every strength, so the points compare fairly.
    const order = [...now.keys()].sort((a, b) => Math.abs(a - 3) - Math.abs(b - 3));
    const jobs = Array.from({ length: SCENES }, (_, n) => order.map(k => ({ k, seed: (first + n) >>> 0 }))).flat(), total = jobs.length;
    let done = 0;
    say("sweep", "Stop"); say("sweepNote", `0 of ${total} rounds`);
    draw(); table();
    // Leave at least one processor core free, and never use more than three.
    const count = Math.max(1, Math.min(3, (navigator.hardwareConcurrency || 2) - 1));
    workers = Array.from({ length: count }, () => {
      const w = new Worker(new URL("../try/worker.js", import.meta.url), { type: "module" });
      let job;
      const next = () => { job = jobs.shift(); if (job) w.postMessage({ quiet: true, settings: { ...base, snr: STRENGTHS[job.k] }, seconds: SECONDS, seed: job.seed }); };
      w.onerror = () => stop("Could not run. Reload the page and try again.");
      w.onmessage = ({ data: { result, error } }) => {
        if (error) return w.onerror();
        const p = now[job.k];
        p.sent += result.packets.length; p.found += result.found; p.rounds++; if (result.packets.length) p.shares.push(result.found / result.packets.length); p.caught += result.caught !== null;
        draw(); table();
        if (++done === total) return stop(`${total} rounds in ${((performance.now() - began) / 1e3).toFixed(0)} s. Bars show the spread between scenes. Change a setting and measure again to compare.`);
        say("sweepNote", `${done} of ${total} rounds`);
        next();
      };
      next();
      return w;
    });
  }

  $("sweep").onclick = start;
  addEventListener("resize", draw);
  fonts.then(draw);
  return { available(yes) { ready = yes; $("sweep").disabled = !yes && !workers.length; } };
}
