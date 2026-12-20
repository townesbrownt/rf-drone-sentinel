// Runs docs/try/*.js under Node for tests/test_try_js.py: node try_check.mjs <job.json> -> JSON on stdout
import { readFileSync } from "node:fs";
import { Cells, Detector, Extractor, Tracker } from "../docs/try/detector.js";
import { Band, rfid, rng, scene } from "../docs/try/signals.js";
import { CaptureHealth } from "../docs/try/health.js";
import { play } from "../docs/try/worker.js";

const read = p => JSON.parse(readFileSync(p, "utf8"));
const spec = read(new URL("../docs/try/spec.json", import.meta.url)), job = read(process.argv[2]);
const ints = p => { const b = readFileSync(p); return new Int16Array(b.buffer, b.byteOffset, b.length / 2); };
let out;
if (job.kind === "health") {
  out = new CaptureHealth();
  for (const [i, q] of job.blocks) out.push(i, q);
} else if (job.kind === "samples") {  // the whole chain on recorded samples, plus raw frames from its first two steps
  spec.simd = new WebAssembly.Module(readFileSync(new URL("../docs/try/channel.wasm", import.meta.url)));
  const i = ints(job.i), q = ints(job.q), det = new Detector(spec), bursts = det.push(i, q);
  const ch = new Detector(spec).ch, cells = new Cells(spec), y = [], c = [];
  for (let at = 0; at < job.raw; at += 256) if (ch.push(i, q, at)) {
    y.push(...ch.yi, ...ch.yq);
    if (cells.push(ch.yi, ch.yq)) c.push([...cells.ex, ...cells.grow, ...cells.seed, ...cells.level]);
  }
  out = { y, cells: c, bursts, dropped: det.extract.dropped, picture: [...det.screen.picture()], lit: det.screen.lit };
} else if (job.kind === "frames") {
  const x = new Extractor(spec);
  out = { bursts: job.grow.flatMap((g, t) => x.push(g, job.seed[t], job.ex[t])), dropped: x.dropped };
} else if (job.kind === "bursts") {
  const t = new Tracker(spec);
  out = job.bursts.map(b => t.push(b)).map(b => [b.mode, b.drone, b.alert]);
} else if (job.kind === "signals") {  // simulated samples, handed back for Python to analyse
  const band = new Band(spec, scene(spec, job.settings, job.seconds, job.seed), job.seed, job.noise);
  const n = Math.round(job.seconds * 32e6 / 256) * 256, i = new Int16Array(n), q = new Int16Array(n);
  band.read(i, q);
  out = { i: Buffer.from(i.buffer).toString("base64"), q: Buffer.from(q.buffer).toString("base64"),
          bursts: band.bursts.map(b => [b.kind, b.f, b.t, b.snr]) };
} else if (job.kind === "rfid") {  // the reader's amplitude, sample by sample
  const w = rfid(job.seconds, rng(1));
  out = Array.from({ length: w.n }, (_, n) => w.amp(n));
} else if (job.kind === "round") {
  const r = play(spec, job.settings, job.seconds, job.seed);
  out = job.keepPackets ? r : { ...r, packets: r.packets.length };
}
process.stdout.write(JSON.stringify(out));
