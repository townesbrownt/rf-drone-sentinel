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
  const sent = scene(spec, settings, seconds, seed), band = new Band(spec, sent, seed), det = new Detector(spec), bursts = [];
  const health = new CaptureHealth();
  const i = new Int16Array(CHUNK), q = new Int16Array(CHUNK), total = Math.ceil(seconds * FS / CHUNK);
  for (let n = 1; n <= total; n++) {
    band.read(i, q);
    receiver(settings.receiver, n, i, q);
    health.push(i, q);
    bursts.push(...det.push(i, q));
    show(det.screen, n * CHUNK / FS, bursts, health);
  }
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

function rgba(screen) {
  const px = screen.picture(), out = new Uint32Array(px.length);
  for (let n = 0; n < px.length; n++) out[n] = 0xFF000000 | (px[n] & 15) * 17 << 16 | (px[n] >> 4 & 15) * 17 << 8 | (px[n] >> 8) * 17;
  return out.buffer;
}

if (typeof onmessage !== "undefined") onmessage = async ({ data }) => {
  try {
    const s = await (loaded ??= load().catch(error => { loaded = null; throw error; }));
    if (!data) { const b = rgba(new Detector(s).screen); postMessage({ picture: b, idle: true }, [b]); return; }
    let due = 0;
    const result = play(s, data.settings, data.seconds, data.seed, (screen, t, bursts, health) => {
      if (performance.now() < due && t < data.seconds) return;
      due = performance.now() + 40;  // at most 25 pictures a second
      const b = rgba(screen);
      postMessage({ picture: b, t, health, lit: screen.lit, rows: screen.rows.length, bursts: bursts.length, drone: bursts.filter(x => x.drone).length }, [b]);
    });
    postMessage({ result, channelizer: s.simd ? "SIMD" : "JS" });
  } catch (e) { postMessage({ error: String(e) }); }
};
