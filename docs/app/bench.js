// Test bench: sets up a round, runs it in try/worker.js, then lets you rewind it and ask about any burst.
import { $, C, calm, fonts, params, rgba, say } from "./page.js";
import { pick } from "./band.js";
import { curve } from "./curve.js";
import { beat, dialled, reach, votes } from "./evidence.js";
import { drawClock, explain } from "./packet-clock.js";

const SECONDS = 1, ROW_S = 2.048e-3, ROWS_SHOWN = 200, LEFT = 56;  // LEFT crops the screen's blank side margins
const form = $("setup"), screen = $("screen").getContext("2d"), overlay = $("overlay").getContext("2d");
const PRESETS = {
  open: { drones: 1, mode: "lora200", snr: 15, loss: 0, fade: "14", traffic: 0, tsnr: 15 },
  town: { drones: 2, mode: "random", snr: 10, loss: 10, fade: "6", traffic: 2, tsnr: 35 },
  far: { drones: 1, mode: "lora50", snr: 1, loss: 20, fade: "14", traffic: 1, tsnr: 15 },
  none: { drones: 0, mode: "random", snr: 10, loss: 0, fade: "6", traffic: 2, tsnr: 40 },
};
const FIELDS = ["mode", "snr", "loss", "fade", "tsnr", "receiver"], RADIOS = ["drones", "traffic"];
const score = { det: 0, you: 0 };
let worker, running = false, rule = null, round = null, row = 0, chosen = null;

// Settings: form, engine and shared link all go through these
const radio = name => form.querySelector(`input[name=${name}]:checked`).value;
const settings = () => ({ receiver: $("receiver").value, drones: +radio("drones"), mode: $("mode").value, snr: +$("snr").value, loss: $("loss").value / 100,
  kDb: $("fade").value === "" ? null : +$("fade").value, traffic: +radio("traffic"), trafficSnr: +$("tsnr").value });
const values = () => Object.fromEntries([...FIELDS.map(id => [id, $(id).value]), ...RADIOS.map(n => [n, radio(n)])]);
function fill(v) {
  for (const id of FIELDS) if (v[id] !== undefined) {
    const el = $(id), old = el.value;
    el.value = v[id];
    if (el.value === "" && v[id] !== "") el.value = old;  // a link with an unknown option keeps the default
  }
  for (const n of RADIOS) for (const input of form.querySelectorAll(`input[name=${n}]`)) if (input.value === String(v[n])) input.checked = true;
  labels();
}
const dB = v => (v > 0 ? "+" : "") + v + " dB";
function labels() {
  say("snrOut", dB(+$("snr").value)); say("tsnrOut", dB(+$("tsnr").value)); say("lossOut", $("loss").value + "%");
  const none = radio("drones") === "0";
  for (const id of ["mode", "snr", "loss"]) $(id).disabled = none;
  $("tsnr").disabled = radio("traffic") === "0";
  limit.available(!none);
}

// The detector's screen
const paint = picture => screen.putImageData(new ImageData(new Uint8ClampedArray(picture), 640, 480), -LEFT, 0);
const top = t => 40 + 2 * (row + 1 - t / ROW_S);
const place = b => ({ x: 64 - LEFT + 2 * b.lo, y: top(b.t1), w: 2 * (b.hi - b.lo + 1), h: Math.max(2, (b.t1 - b.t0) / ROW_S * 2) });
const onScreen = b => b.t1 <= (row + 1) * ROW_S && b.t1 >= (row + 1 - ROWS_SHOWN) * ROW_S;
function outline() {
  overlay.clearRect(0, 0, 528, 480);
  if (!round) return;
  overlay.save(); overlay.beginPath(); overlay.rect(0, 40, 528, 400); overlay.clip();
  if ($("showTruth").checked) {
    overlay.strokeStyle = C.text; overlay.lineWidth = 1.5;
    for (const p of round.packets) {
      const x = 64 - LEFT + 2 * ((p.f - 899e6) / 125e3 + 0.5), w = 2 * p.bw / 125e3 + 4;
      overlay.strokeRect(x - w / 2, top(p.t + p.toa) - 2, w, 2 * p.toa / ROW_S + 4);
    }
  }
  if (chosen !== null) {
    const b = place(round.bursts[chosen]);
    overlay.strokeStyle = rgba(C.drone, 0.7); overlay.lineWidth = 1; overlay.beginPath();
    for (const k of evidence().hits) { const r = place(round.bursts[k]); overlay.moveTo(b.x + b.w / 2, b.y + b.h); overlay.lineTo(r.x + r.w / 2, r.y + r.h); }
    overlay.stroke();
    overlay.strokeStyle = C.text; overlay.lineWidth = 2; overlay.strokeRect(b.x - 3, b.y - 3, b.w + 6, b.h + 6);
  }
  overlay.restore();
}
const evidence = () => chosen !== null && round.bursts[chosen].mode ? votes(round.bursts, chosen, rule) : { hits: [], tested: [] };

function reason(b) {
  if (!b.mode) return ["Not a drone: wrong shape", `It measures ${Math.round(b.bw / 1e3)} kHz by ${((b.t1 - b.t0) * 1e3).toFixed(1)} ms. No ExpressLRS packet has that width and length.`];
  const every = beat(rule.modes[b.mode].interval), tally = `${b.hits} of the ${b.tested} earlier packets with this shape ${b.hits === 1 ? "falls" : "fall"} on its ${every} beat`;
  if (b.drone) return ["Called a drone", `${tally}. The detector needed ${b.need} and a change of channel.`];
  if (!b.tested) return ["Not called yet: nothing to compare", "It has the shape of an ExpressLRS packet, but there is no earlier one to check its beat against."];
  if (b.hits >= b.need) return ["Not called yet: no hop", `${tally}, but the link has not changed channel yet.`];
  return ["Not called: weak rhythm", `${tally}. The detector needs ${b.need}, so that chance alone would pass less than once in 10,000 tries.`];
}

function dial() {
  if (!rule) return;
  const calls = round?.bursts.filter(b => b.drone && b.closed) ?? [], now = (row + 1) * ROW_S;
  const b = chosen !== null ? round.bursts[chosen] : calls.findLast(x => x.t1 <= now) ?? calls[0];
  const mode = b?.mode ?? calls[0]?.mode ?? "lora200", { interval } = rule.modes[mode], span = reach(rule, mode);
  const { at, ids } = dialled(round?.bursts ?? [], chosen, now, span), on = new Set(evidence().hits);
  const marks = ids.map(k => {
    const x = round.bursts[k], hit = chosen !== null ? on.has(k) || k === chosen : x.drone && x.mode === mode, same = x.mode === mode;
    return { t0: x.t0, colour: hit ? C.drone : same ? C.teal : C.text, size: hit ? 8 : same ? 7 : 4, alpha: hit || same ? 1 : 0.28 };
  });
  drawClock($("clock"), { interval, tol: rule.tol_s, now: at, span, marks, focus: chosen !== null ? b : null, hands: b?.mode === mode && marks.length ? [{ t0: b.t0, colour: C.drone }] : [] });
  explain($("why"), !round ? ["Run a round to fill the clock", "One turn is one packet interval. A drone link’s packets line up like a clock hand. Everything else scatters."]
    : chosen !== null ? reason(b)
    : calls.length ? ["The beat it found", `Copper packets land at the same point of a ${beat(interval)} cycle. Pale dots are other bursts. Rewind the round, or select a burst on the screen to see how it was judged.`]
    : ["No beat found", "Nothing kept time well enough to be called a drone. Select a burst on the screen to see how it was judged."], chosen !== null);
}

function show(to) {  // rewind to a row, 2 ms each
  row = Math.max(0, Math.min(round.rows - 1, Math.round(to)));
  $("rewind").value = row / (round.rows - 1) * 1000;
  worker.postMessage({ rewind: row });
}
function choose(k) {
  chosen = k;
  if (k !== null && !onScreen(round.bursts[k])) show(round.bursts[k].t1 / ROW_S + 20);
  outline(); dial();
}

// Verdict
function announce(kind, head, why) { $("head").className = kind; say("head", head); say("reason", why); }
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
function quality(h) {
  say("quality", `${h.blocks} blocks, ${h.gaps} blank, ${h.overload} at limit`);
  $("diagnostics").classList.toggle("warning", !!(h.gaps || h.overload));
}
function verdict(r, s) {
  quality(r.health);
  if (r.health.gaps || r.health.overload) {
    const seen = r.caught !== null ? "A link was detected." : r.falseAlarm ? "False alert." : "No confirmed link.";
    const advice = r.health.overload ? "Reduce receiver gain." : "Check the sample stream for gaps.";
    return announce("clear", "Unreliable capture", `${seen} ${advice} No score. Reuse this seed with normal input to compare.`);
  }
  const seen = `It recognised ${r.found} of ${plural(r.packets.length, "drone packet")}.`;
  const wrong = r.wrong ? ` It also marked ${plural(r.wrong, "burst")} as a drone by mistake${r.wrongAlerts ? ", and that repeated the alert" : ""}.` : "";
  if (r.falseAlarm) {
    score.you++; announce("clear", "You beat it: false alarm", `It raised an alert on something that was not a drone. ${s.drones ? seen : ""}`);
  } else if (!s.drones) {
    score.det++; announce("alert", "Not fooled", r.others ? `${plural(r.others, "burst")} from other radios and no false alarm.${wrong}` : "An empty band and no false alarm. Try adding some other radios.");
  } else if (r.caught !== null) {
    score.det++; announce("alert", `Caught in ${Math.round(r.caught * 1e3)} ms`, `That is the time from the first drone packet to the alert. ${seen}${wrong}`);
  } else if (!r.packets.length) {
    announce("", "Nothing to catch", "Every packet was lost before it could be heard, so this round does not count.");
  } else {
    score.you++;
    const why = s.snr < 2 ? "The signal was too close to the noise to see. On a real drone that usually means it is far away."
      : s.loss >= 0.5 ? "Too few packets arrived to prove a steady packet clock." : "Too few packets stood clear of fading and other radios to prove a steady packet clock.";
    announce("clear", "You beat it", `${seen} ${why}${wrong}`);
  }
  say("sDet", String(score.det)); say("sYou", String(score.you));
}

// Rounds
const HELP = "This page needs a current browser. Serve it over http, or build the offline copy.";
function idle() { running = false; form.noValidate = false; say("go", "Run the round"); }
function fail(text) { idle(); worker?.terminate(); worker = null; announce("", "Could not run", text); }
function connect() {  // one worker serves every round, so the detector stays loaded and warm
  if (worker) return worker;
  try { worker = new Worker(new URL("../try/worker.js", import.meta.url), { type: "module" }); } catch { fail(HELP); return null; }
  worker.onerror = () => fail(HELP);
  worker.onmessage = ({ data: m }) => {
    if (m.error) return fail(m.error);
    if (m.rule) { rule = m.rule; dial(); }
    if ("row" in m && (!round || m.row !== row)) return;  // an older rewind request
    if (m.picture) paint(m.picture);
    if ("row" in m) { outline(); dial(); }
    if (m.t) {
      quality(m.health);
      $("bar").style.width = Math.min(100, 100 * m.t / SECONDS) + "%";
      say("count", `${Math.min(1000, Math.round(m.t * 1e3))} ms, ${m.bursts} detections, ${m.drone} marked as drone`);
      $("rewind").dataset.rows = m.rows;
    }
    if (m.result) {
      idle();
      round = { ...m.result, rows: +$("rewind").dataset.rows };
      row = round.rows - 1;
      $("rewind").disabled = $("share").disabled = false; $("rewind").value = 1000;
      outline(); dial(); verdict(m.result, played);
    }
  };
  worker.postMessage(null);
  return worker;
}
let played, seed;
function run() {
  played = settings();
  seed = $("seed").value === "" ? crypto.getRandomValues(new Uint32Array(1))[0] : Number($("seed").value);
  say("sample", `Seed ${seed}, ${$("receiver").selectedOptions[0].textContent.toLowerCase()} input`);
  quality({ blocks: 0, gaps: 0, overload: 0 });
  running = true; form.noValidate = true; round = chosen = null;
  $("reuse").disabled = false; $("rewind").disabled = $("share").disabled = true;
  say("go", "Stop"); outline(); dial(); $("bar").style.width = 0;
  announce("", "Listening", "Working through one second of signal. Copper marks are packets it believes come from a drone.");
  if ($("verdict").getBoundingClientRect().top > innerHeight * 0.6) $("verdict").scrollIntoView({ block: "start", behavior: calm ? "auto" : "smooth" });
  link = new URLSearchParams({ ...values(), seed });
  connect()?.postMessage({ settings: played, seconds: SECONDS, seed });
}
let link;
form.onsubmit = e => {
  e.preventDefault();
  if (!running) return run();
  idle(); worker.terminate(); worker = null; connect();
  announce("", "Stopped", "This round does not count.");
};
form.addEventListener("input", labels);
for (const b of document.querySelectorAll("[data-preset]")) b.onclick = () => fill(PRESETS[b.dataset.preset]);
$("reuse").onclick = () => { $("seed").value = seed; };
$("share").onclick = async () => {
  const url = new URL("?" + link, location.href).href;
  history.replaceState(null, "", url);  // the address bar carries it too, if the clipboard is blocked
  const copied = await navigator.clipboard?.writeText(url).then(() => true, () => false);
  say("share", copied ? "Link copied" : "Link is in the address bar");
  setTimeout(() => say("share", "Copy link to this round"), 2500);
};
$("showTruth").onchange = outline;
$("rewind").oninput = e => { chosen = null; show(e.target.value / 1000 * (round.rows - 1)); };
$("overlay").onclick = e => {
  if (round) choose(pick($("overlay"), e, round.bursts.map((b, id) => ({ id, b })).filter(({ b }) => onScreen(b)).map(({ id, b }) => ({ id, ...place(b) }))));
};
$("overlay").onkeydown = e => {  // step through the bursts on screen, starting from the newest call
  const step = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[e.key], ids = round?.bursts.flatMap((b, k) => onScreen(b) ? [k] : []) ?? [];
  if (e.key === "Escape" && round) choose(null);
  if (!step || !ids.length) return;
  e.preventDefault();
  const at = ids.indexOf(chosen);
  choose(at < 0 ? ids.findLast(k => round.bursts[k].drone) ?? ids.at(-1) : ids[(at + step + ids.length) % ids.length]);
};

const limit = curve(settings);
connect(); fonts.then(dial);
fill(Object.fromEntries(params));
if (/^\d{1,10}$/.test(params.get("seed") ?? "") && +params.get("seed") < 2 ** 32) {
  $("seed").value = params.get("seed");
  announce("", "Someone sent you this round", "The settings and seed are filled in. Run it to get the same signal they did.");
}
