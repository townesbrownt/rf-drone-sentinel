// Runs one round off the main thread: makes the signal, runs the detector on it, and posts the detector's screen.
import { CaptureHealth, receiver } from "./health.js";
import { Detector } from "./detector.js";
import { Band, FC, FS, scene } from "./signals.js";

const CHUNK = 65536, FRAME_S = 2048 / FS, DELAY_S = 3.5 * 256 / FS;  // a 64 us frame; the channelizer's delay

async function accelerator() {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 1500);
  try {
    const response = await fetch(new URL("./channel.wasm", import.meta.url), { signal: controller.signal });
    if (response.ok) return await WebAssembly.compile(await response.arrayBuffer());
  } catch { /* Unavailable or unsupported. Keep the JavaScript path. */ }
  finally { clearTimeout(timeout); }
}

let loaded;
async function load() {
  const pending = accelerator();
  const r = await fetch(new URL("./spec.json", import.meta.url));
  if (!r.ok) throw Error("spec.json: " + r.status);
  const spec = await r.json();
  const simd = await pending;
  if (simd) {
    try {
      new Detector({ ...spec, simd }); // check compatibility before starting the round
      spec.simd = simd;
    } catch { /* Different format or unavailable instance. */ }
  }
  return spec;
}

// Same rule as scripts/run_detector.py: a call is right if it shares most of its time, and its place, with a drone packet.
export function matches(b, p) {
  const t0 = b.start * FRAME_S + DELAY_S, t1 = t0 + b.length * FRAME_S, f = FC + ((b.lo + b.hi) / 2 - 128) * FS / 256;
  const common = Math.min(t1, p.t + p.toa) - Math.max(t0, p.t);
  return common > 0.5 * Math.max(t1 - t0, p.toa) && Math.abs(f - p.f) < (p.bw + (b.hi - b.lo + 1) * FS / 256) / 2;
}

// Plays the round; `show(screen, seconds, bursts)` is called after every chunk. Returns the verdict's numbers.
export function play(spec, settings, seconds, seed, show = () => {}) {
  const round = receive(spec, settings, seconds, seed, show);
  const band = new Band(spec, round.sent, seed);
  const i = new Int16Array(CHUNK), q = new Int16Array(CHUNK), total = round.total;
  for (let n = 1; n <= total; n++) {
    band.read(i, q);
    round.push(n, i, q);
  }
  return round.finish();
}

// Keep all stateful detection, health checks and scoring in one ordered consumer.
function receive(spec, settings, seconds, seed, show) {
  const sent = scene(spec, settings, seconds, seed), det = new Detector(spec), bursts = [];
  const total = Math.ceil(seconds * FS / CHUNK), health = new CaptureHealth();
  function push(n, i, q) {
    receiver(settings.receiver, n, i, q);
    health.push(i, q);
    bursts.push(...det.push(i, q));
    show(det.screen, n * CHUNK / FS, bursts, health);
  }
  return { sent, total, push, finish: () => ({ ...score(sent, health, bursts, total), bursts: bursts.map(b => detail(b, spec)) }) };
}

// A burst for the page: when and where, and what the tracker counted. Times are scene seconds.
function detail(b, spec) {
  const t0 = b.start * FRAME_S;
  return { t0, t1: t0 + b.length * FRAME_S, lo: b.lo, hi: b.hi, bw: (b.hi - b.lo + 1) * FS / 256, mode: spec.modes[b.mode]?.name ?? null,
    drone: b.drone, alert: b.alert, closed: b.closed, hits: b.hits, tested: b.tested, need: b.need, hopped: b.hopped };
}

// The tracker's constants in seconds, for the page's packet clock
const clockRule = s => ({ tol_s: s.tol * s.tick * 1e-6, context_s: s.window * FRAME_S,
  modes: Object.fromEntries(s.modes.map(m => [m.name, { interval: m.interval * s.tick * 1e-6 }])), tick_s: s.tick * 1e-6 });

function score(sent, health, bursts, total) {
  // Packets still on air when the round stops never get the chance to be recognised, so they do not count.
  const end = total * CHUNK / FS - 5 * FRAME_S;
  const all = sent.filter(b => b.kind === "drone").map(b => ({ t: b.t, f: b.f, bw: b.bw, toa: b.toa })), packets = all.filter(p => p.t + p.toa < end);
  const calls = bursts.filter(b => b.drone), right = b => all.some(p => matches(b, p));
  const caught = calls.find(b => b.alert && right(b)), alarm = calls.find(b => b.alert);
  return {
    health, packets, found: packets.filter(p => calls.some(b => matches(b, p))).length, wrong: calls.filter(b => !right(b)).length,
    caught: caught ? (caught.closed + 1) * FRAME_S - all[0].t : null, falseAlarm: !!alarm && !caught,
    wrongAlerts: calls.filter(b => b.alert && !right(b)).length,
    others: sent.length - all.length,
  };
}

// Four pairs of 65,536 signed I/Q samples total 1 MiB. Transfer ownership
// instead of copying or requiring cross-origin isolation on the static site.
export function pipeline(spec, { settings, seconds, seed }, show, Source = Worker) {
  const round = receive(spec, settings, seconds, seed, show);
  return new Promise((resolve, reject) => {
    let producer, timer, issued = 0, received = 0, closed = false;
    function finish(error, result) {
      if (closed) return;
      closed = true;
      clearTimeout(timer);
      producer?.terminate();
      if (error && received) reject(error); // never replay already displayed blocks
      else resolve(result); // unavailable producer before the first block uses serial playback
    }
    function send(i, q) {
      if (issued >= round.total) return;
      const { modes, packets, in_scale } = spec;
      const init = issued++ === 0 ? { spec: { modes, packets, in_scale }, settings, seconds, seed } : null;
      producer.postMessage({ init, i, q }, [i.buffer, q.buffer]);
    }
    function watch() {
      clearTimeout(timer);
      timer = setTimeout(() => finish(Error("Signal generator stalled")), 5000);
    }
    try {
      producer = new Source(new URL("./producer.js", import.meta.url), { type: "module" });
      producer.onerror = e => { e.preventDefault(); finish(Error(e.message || "Signal generator failed")); };
      producer.onmessageerror = () => finish(Error("Invalid signal transfer"));
      producer.onmessage = ({ data: { n, i, q } }) => {
        if (closed) return;
        try {
          if (n !== received + 1 || !(i instanceof Int16Array) || !(q instanceof Int16Array) ||
              i.length !== CHUNK || q.length !== CHUNK) throw Error("Unexpected signal block");
          received++;
          round.push(n, i, q);
          if (received === round.total) return finish(null, round.finish());
          send(i, q);
          watch();
        } catch (error) { finish(error); }
      };
      watch();
      for (let j = 0; j < Math.min(4, round.total); j++) send(new Int16Array(CHUNK), new Int16Array(CHUNK));
    } catch (error) { finish(error); }
  });
}

function rgba(screen, last, lit) {
  const px = screen.picture(undefined, last, lit), out = new Uint32Array(px.length);
  for (let n = 0; n < px.length; n++) out[n] = 0xFF000000 | (px[n] & 15) * 17 << 16 | (px[n] >> 4 & 15) * 17 << 8 | (px[n] >> 8) * 17;
  return out.buffer;
}

// Messages: nothing (draw the idle screen), a round to play, { quiet } for the verdict alone, or { rewind: row } to redraw
// the last round's screen as it was at that row.
let played = null;
if (typeof onmessage !== "undefined") onmessage = async ({ data }) => {
  try {
    if (data && "rewind" in data) {
      if (!played) return;
      const last = Math.max(0, Math.min(played.screen.rows.length - 1, data.rewind)), frame = last * 32 + 31, { window } = played.screen.c;
      const b = rgba(played.screen, last, played.alerts.some(a => a <= frame && frame - a < window));
      postMessage({ picture: b, row: last }, [b]);
      return;
    }
    const s = await (loaded ??= load().catch(error => { loaded = null; throw error; }));
    if (!data) { const b = rgba(new Detector(s).screen); postMessage({ picture: b, idle: true, rule: clockRule(s) }, [b]); return; }
    if (data.quiet) { postMessage({ result: play(s, data.settings, data.seconds, data.seed) }); return; }
    let due = 0;
    const show = (screen, t, bursts, health) => {
      played = { screen, alerts: [] };
      if (performance.now() < due && t < data.seconds) return;
      due = performance.now() + 40;  // at most 25 pictures a second
      const b = rgba(screen);
      postMessage({ picture: b, t, health, lit: screen.lit, rows: screen.rows.length, bursts: bursts.length, drone: bursts.filter(x => x.drone).length }, [b]);
    };
    const buffered = !data.serial && typeof Worker !== "undefined" && data.seconds > 0
      ? await pipeline(s, data, show) : null;
    const result = buffered ?? play(s, data.settings, data.seconds, data.seed, show);
    played.alerts = result.bursts.filter(b => b.alert).map(b => b.closed);
    postMessage({ result, pipeline: buffered ? "buffered" : "serial", channelizer: s.simd ? "SIMD" : "JS" });
  } catch (e) { postMessage({ error: String(e) }); }
};
