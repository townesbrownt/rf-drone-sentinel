// Band monitor: replays one stored second of the Python pipeline's output and explains each decision.
import { $, C, calm, rgba, say } from "./page.js";
import { pick, waterfall } from "./band.js";
import { beat, dialled, reach, shape, votes } from "./evidence.js";
import { drawClock, explain } from "./packet-clock.js";
import { player } from "./player.js";
import { ticker } from "./ticker.js";

const WINDOW_S = 0.25, FLASH_S = 0.012, BLINK_S = 0.03;  // scene time: a new box flashes, a new alert blinks the lamp
const NAMES = { elrs: "ExpressLRS", lorawan: "LoRaWAN", rfid: "RFID reader", ami: "smart meter", zwave: "Z-Wave", noise: "noise" };

try {
  const image = new Image();
  image.src = "demo/waterfall.png";
  const [response] = await Promise.all([fetch("demo/scene.json"), image.decode()]);
  if (!response.ok) throw Error(response.status);
  start(await response.json(), image);
} catch {
  say("status", "No data");
  say("statusNote", "Could not load the recorded scene. Serve this page over http, or build the offline copy.");
}

function start(S, image) {
  const rule = S.clock_rule, D = S.detections, canvas = $("wf"), view = waterfall(canvas, S, image, WINDOW_S);
  for (const d of D) d.mode = shape(d, rule);
  const links = [...new Set(D.filter(d => d.drone).map(d => d.mode))].sort((a, b) => rule.modes[a].interval - rule.modes[b].interval);
  const firstPacket = Math.min(...S.truth.filter(b => b.kind.startsWith("elrs")).map(b => b.t0));
  const onsets = S.alerts.filter((a, i) => !i || a - S.alerts[i - 1] > WINDOW_S);
  const sound = ticker();
  let chosen = null, chosenVotes = null, link = links[0];

  $("links").append(...links.map((mode, i) => {
    const label = document.createElement("label"), input = document.createElement("input"), span = document.createElement("span");
    Object.assign(input, { type: "radio", name: "link", value: mode, checked: !i });
    span.textContent = `${beat(rule.modes[mode].interval)} beat`;
    label.append(input, span);
    input.onchange = () => { link = mode; choose(null); };
    return label;
  }));

  function choose(k) {
    chosen = k;
    chosenVotes = k !== null && D[k].mode ? votes(D, k, rule) : null;
    const mode = k !== null && D[k].mode || link;  // a burst can have a shape that no confirmed link here uses
    if (links.includes(mode)) link = mode;
    for (const input of $("links").querySelectorAll("input")) input.checked = input.value === mode;
    playback.redraw();
  }

  function reason(d) {
    const ms = (d.t1 - d.t0) * 1e3, truth = $("truth").checked ? ` Ground truth: ${NAMES[d.truth] ?? d.truth}.` : "";
    if (!d.mode) {
      const wide = d.bw < rule.bw_hz[0] ? "too narrow" : d.bw > rule.bw_hz[1] ? "too wide" : null;
      return ["Not a drone: wrong shape", (wide ? `It measures ${Math.round(d.bw / 1e3)} kHz, ${wide} for a 500 kHz ExpressLRS packet.`
        : `It lasts ${ms.toFixed(1)} ms, and no ExpressLRS packet has that length.`) + truth];
    }
    const [, hits, tested, channels, evidence] = d.clock ?? [d.mode, 0, chosenVotes.tested.length, 1, 0], every = beat(rule.modes[d.mode].interval);
    const tally = `${hits} of the ${tested} earlier packets with this shape ${hits === 1 ? "falls" : "fall"} on its ${every} beat`;
    if (d.drone) return ["Called a drone", `${tally}, across ${channels} channels. Unrelated radios would line up like that less than once in 10${sup(Math.floor(evidence))} tries.${truth}`];
    if (!tested) return ["Not called yet: nothing to compare", `It has the shape of an ExpressLRS packet, but no earlier one is in view to check its beat.${truth}`];
    if (evidence >= rule.min_evidence) return ["Not called yet: no hop", `${tally}, but all on one channel. The detector waits until the link hops.${truth}`];
    return ["Not called: weak rhythm", `${tally}. Chance could explain that. The detector wants odds below 1 in 10,000.${truth}`];
  }

  function dial(t) {
    const d = chosen === null ? null : D[chosen], mode = d?.mode ?? link, { interval } = rule.modes[mode], span = reach(rule, mode);
    const on = new Set(chosenVotes?.hits), { at, ids } = dialled(D, chosen, t, span), marks = [];
    let latest = null;
    for (const k of ids) {
      const b = D[k], same = b.mode === mode, hit = d ? on.has(k) || k === chosen : b.drone && same;
      marks.push({ t0: b.t0, colour: hit ? C.drone : same ? C.teal : C.text, size: hit ? 8 : same ? 7 : 4, alpha: hit || same ? 1 : 0.28 });
      if (b.drone && same) latest = b;
    }
    const hand = d ? (d.mode ? d : null) : latest;
    drawClock($("clock"), { interval, tol: rule.tol_s, now: at, span, marks, hands: hand ? [{ t0: hand.t0, colour: C.drone }] : [], focus: d });
    explain($("why"), d ? reason(d) : latest
      ? ["In step", `Packets from this link keep landing at the same point of a ${beat(interval)} cycle. Pale dots are other radios, scattered around the dial. Select any burst to see why it was or wasn’t called.`]
      : ["Listening for a beat", `No link with a ${beat(interval)} beat has been confirmed yet. Select any burst to see how it was judged.`], !!d);
  }

  function draw(t, from) {
    view.background(t);
    if ($("truth").checked) for (const b of S.truth) if (b.t0 <= t && b.t1 >= t - WINDOW_S) view.box(b, t, rgba(C.text, 0.9), 1.5, { dash: [4, 3] });
    let drones = 0, seen = 0, right = 0;
    D.forEach((d, k) => {
      if (d.t1 > t) return;  // known only once the burst has ended
      seen++;
      if (d.drone) { drones++; if (d.truth === "elrs") right++; }
      if (d.t1 > from && t > from && t - from < 0.1) sound.tick(d);
      if (d.t1 < t - WINDOW_S || (!d.drone && !$("others").checked && k !== chosen)) return;
      const flash = d.drone && !calm ? Math.max(0, 1 - (t - d.t1) / FLASH_S) : 0;
      view.box(d, t, d.drone ? C.drone : rgba(C.text, 0.45), d.drone ? 2 + flash : 1,
        { fill: 0.45 * flash, label: $("names").checked ? (d.drone ? "drone" : NAMES[d.cls]) : "" });
    });
    if (chosen !== null) {
      if (chosenVotes) view.ties(D[chosen], chosenVotes.hits.map(k => D[k]).filter(b => b.t1 >= t - WINDOW_S), t);
      view.box(D[chosen], t, C.text, 3);
    }
    view.axis();
    dial(t);

    const on = S.alerts.some(a => a <= t && a > t - WINDOW_S), first = S.alerts.find(a => a <= t), onset = onsets.findLast(a => a <= t);
    const blink = !calm && on && t - onset < BLINK_S && Math.floor((t - onset) / BLINK_S * 4) % 2 === 1;
    say("status", on ? "Drone control link" : "No alert");
    $("status").className = on ? "alert" : "clear";
    $("lamp").className = "lamp" + (on && !blink ? " on" : "");
    say("statusNote", first === undefined ? "Listening. An alert needs three drone packets on two channels." : `First alert ${((first - firstPacket) * 1e3).toFixed(0)} ms after the first drone packet.`);
    $("tNow").textContent = (t * 1e3).toFixed(0) + " ms";
    $("nDet").textContent = seen; $("nDrone").textContent = drones;
    $("nRight").textContent = drones ? `${right} of ${drones}` : "none yet";
  }

  const playback = player({ duration: S.duration_s, still: 0.25, canvas, draw, onplay: () => choose(null) });
  $("scrub").addEventListener("input", () => choose(null));
  for (const id of ["truth", "others", "names"]) $(id).onchange = playback.redraw;
  $("sound").onchange = e => sound.enable(e.target.checked);

  const visible = () => D.map((d, id) => ({ id, d })).filter(({ d }) => d.t1 <= playback.t && d.t1 >= playback.t - WINDOW_S && (d.drone || $("others").checked));
  canvas.onclick = e => {
    const k = pick(canvas, e, visible().map(({ id, d }) => ({ id, ...view.place(d, playback.t) })));
    playback.play(false);
    choose(k);
  };
  canvas.addEventListener("keydown", e => {  // step through the bursts on screen
    const step = { ArrowLeft: -1, ArrowUp: 1, ArrowRight: 1, ArrowDown: -1 }[e.key];
    if (e.key === "Escape") choose(null);
    if (!step) return;
    e.preventDefault();
    playback.play(false);
    const ids = visible().map(v => v.id), at = ids.indexOf(chosen);
    if (ids.length) choose(ids[at < 0 ? ids.length - 1 : (at + step + ids.length) % ids.length]);
  });
}

const sup = n => String(n).replace(/\d/g, d => "⁰¹²³⁴⁵⁶⁷⁸⁹"[d]);
