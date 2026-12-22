// Flight tracks: draws the saved location study and shows how the packet clock pairs each drone with its handset.
import { $, C, MONO, params, rgba, say, textScale } from "./page.js";
import { beat } from "./evidence.js";
import { drawClock, explain } from "./packet-clock.js";
import { player } from "./player.js";
import { atTime, scenario, snapshot, separation } from "./replay.js";

// These parts used to sit below the map. Old links still arrive here.
const MOVED = { "#acceptance": "checks.html", "#response-review": "response.html" };
if (MOVED[location.hash]) location.replace(MOVED[location.hash]);

const cv = $("map"),
  ctx = cv.getContext("2d");
const COL = C.links, TRUTH = C.teal, CLOCK_SPAN_S = 2, CLOCK_TOL_S = 80e-6;
const W = cv.width,
  H = cv.height;
let PX = H / 3350,
  east = 0,
  north = 0,
  active = -1,
  pointer = null;
const X = e => W / 2 + (e - east) * PX,
  Y = n => H / 2 - (n - north) * PX;
let D, normal, playback, t = 0, stamp = -1, clocked = 0;
const schedule = () => playback?.redraw();
const visible = i => active === -1 || active === i;

function ell(e, n, a, b, ang, fill, stroke) {
  ctx.save();
  ctx.translate(X(e), Y(n));
  ctx.rotate(-ang);
  ctx.beginPath();
  ctx.ellipse(0, 0, Math.max(a * PX, 1.5), Math.max(b * PX, 1.5), 0, 0, 2 * Math.PI);
  if (fill) {
    ctx.fillStyle = fill;
    ctx.fill();
  }
  if (stroke) {
    ctx.strokeStyle = stroke;
    ctx.lineWidth = 1.5;
    ctx.stroke();
  }
  ctx.restore();
}
function truthAt(link, time) {
  const k = Math.min(link.drone.length - 2, Math.floor(time / 0.1)),
    f = time / 0.1 - k;
  const p = link.drone[k],
    q = link.drone[k + 1];
  return [p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f];
}

function drawBase() {
  const size = 15 * textScale(cv);
  ctx.fillStyle = C.bg;
  ctx.fillRect(0, 0, W, H);
  ctx.font = `${size}px ${MONO}`;
  const step = PX > 3 ? 50 : PX > 1 ? 100 : PX > 0.5 ? 250 : 500;
  for (let v = -5000; v <= 5000; v += step) {
    ctx.strokeStyle = rgba(C.line, v ? 0.45 : 1);
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(X(v), 0);
    ctx.lineTo(X(v), H);
    ctx.moveTo(0, Y(v));
    ctx.lineTo(W, Y(v));
    ctx.stroke();
    ctx.fillStyle = C.muted;
    const crowded = step * PX < 6 * size && (v / step) % 2;
    if (!crowded && X(v) > 6.5 * size && X(v) < W - 5.5 * size) ctx.fillText(v + " E", X(v) + 6, H - 10);
    if (Y(v) > 3.4 * size && Y(v) < H - 3 * size) ctx.fillText(v + " N", 10, Y(v) - 6);
  }
  ctx.strokeStyle = C.muted;
  ctx.setLineDash([3, 9]);
  ctx.beginPath();
  D.sensors.forEach((s, i) => (i ? ctx.lineTo(X(s.e), Y(s.n)) : ctx.moveTo(X(s.e), Y(s.n))));
  ctx.closePath();
  ctx.stroke();
  ctx.setLineDash([]);
  for (const s of D.sensors) {
    const x = X(s.e),
      y = Y(s.n);
    ctx.fillStyle = C.text;
    ctx.beginPath();
    ctx.moveTo(x, y - 9);
    ctx.lineTo(x + 9, y);
    ctx.lineTo(x, y + 9);
    ctx.lineTo(x - 9, y);
    ctx.fill();
    ctx.font = `${size * 1.15}px ${MONO}`;
    ctx.fillText(textScale(cv) > 1.6 ? s.name : `${s.name} (${s.h} m)`, x + 15, y + 6);  // mast height, where it fits
  }
  ctx.fillStyle = C.text;
  ctx.fillText("↑ N", 14, 8 + size);
  ctx.fillRect(14 + 4 * size, 4 + size * 0.7, step * PX, 3);
  ctx.fillText(step + " m", 24 + 4 * size + step * PX, 8 + size);
}

function draw() {
  const est = snapshot(D.tracks, t);
  drawBase();
  const F = D.fixes,
    iNow = atTime(F, t);
  if ($("hyp").checked) {
    // hyperbolas of the newest drone fix of each link, fading over 1.5 s
    for (let L = 0; L < 2; L++) {
      if (!visible(L)) continue;
      for (let i = iNow; i >= 0 && t - F[i][0] < 1.5; i--) {
        if (F[i][6] !== L || !F[i][7]) continue;
        ctx.strokeStyle = rgba(COL[L], 0.55 * (1 - (t - F[i][0]) / 1.5));
        ctx.lineWidth = 1.2;
        for (const seg of D.hyperbolas[i] || []) {
          ctx.beginPath();
          seg.forEach(([e, n], k) => (k ? ctx.lineTo(X(e), Y(n)) : ctx.moveTo(X(e), Y(n))));
          ctx.stroke();
        }
        break;
      }
    }
  }
  if ($("raw").checked) {
    for (let i = iNow; i >= 0 && t - F[i][0] < 3; i--) {
      const f = F[i],
        age = t - f[0];
      if (!visible(f[6])) continue;
      if (!f[7] && age > 0.4) continue; // pilot fixes come every few ms: show only the last 0.4 s
      ctx.fillStyle = rgba(COL[f[6]], f[7] ? 0.8 * (1 - age / 3) : 0.35);
      ctx.beginPath();
      ctx.arc(X(f[1]), Y(f[2]), f[7] ? 3 : 1.6, 0, 2 * Math.PI);
      ctx.fill();
    }
  }
  if ($("truth").checked) {
    ctx.strokeStyle = TRUTH;
    ctx.fillStyle = TRUTH;
    ctx.lineWidth = 1;
    for (const L of D.links) {
      if (!visible(D.links.indexOf(L))) continue;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      L.drone.forEach(([e, n], k) => (k ? ctx.lineTo(X(e), Y(n)) : ctx.moveTo(X(e), Y(n))));
      ctx.stroke();
      ctx.setLineDash([]);
      const [e, n] = truthAt(L, t);
      ctx.beginPath();
      ctx.arc(X(e), Y(n), 4, 0, 2 * Math.PI);
      ctx.stroke();
      const [pe, pn] = L.pilot;
      ctx.beginPath();
      ctx.arc(X(pe), Y(pn), 4, 0, 2 * Math.PI);
      ctx.stroke();
    }
  }

  for (const [i, pair] of est.entries()) {
    if (!visible(i)) continue;
    const color = COL[i];
    if (separation(pair) !== null) {
      const a = pair.pilot.h,
        b = pair.drone.h;
      ctx.strokeStyle = rgba(color, 0.6);
      ctx.setLineDash([8, 8]);
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(X(a[1]), Y(a[2]));
      ctx.lineTo(X(b[1]), Y(b[2]));
      ctx.stroke();
      ctx.setLineDash([]);
    }
    for (const role of ["pilot", "drone"]) {
      if (!pair[role]) continue;
      const { h, k, tr, stale } = pair[role],
        air = role === "drone";
      const c = stale ? C.muted : color,
        x = X(h[1]),
        y = Y(h[2]);
      if (air) {
        ctx.strokeStyle = c;
        ctx.lineWidth = 3;
        ctx.beginPath();
        for (let j = 0; j <= k; j++) {
          const [time, e, n] = tr.hist[j];
          if (j === 0 || time - tr.hist[j - 1][0] >= 1.5) ctx.moveTo(X(e), Y(n));
          else ctx.lineTo(X(e), Y(n));
        }
        ctx.stroke();
      }
      if (!stale) ell(h[1], h[2], h[3], h[4], h[5], rgba(c, 0.18), c);
      ctx.strokeStyle = c;
      ctx.lineWidth = 3;
      ctx.fillStyle = stale ? C.bg : c;
      ctx.beginPath();
      if (air) {
        ctx.moveTo(x, y - 12);
        ctx.lineTo(x + 11, y + 9);
        ctx.lineTo(x - 11, y + 9);
        ctx.closePath();
      } else ctx.arc(x, y, 9, 0, 2 * Math.PI);
      ctx.fill();
      ctx.stroke();
      if (x < 0 || y < 0 || x > W || y > H) continue;
      const label = (stale ? "last seen: " : "") + (air ? "drone " : "handset ") + (i + 1);
      const size = 19 * textScale(cv);
      ctx.font = `${size}px ${MONO}`;
      const len = ctx.measureText(label).width;
      const lx = Math.max(8, Math.min(W - len - 8, x - len / 2)),
        ly = y < 3 * size ? y + 2.1 * size : y - 1.2 * size;
      ctx.fillStyle = rgba(C.bg, 0.92);
      ctx.fillRect(lx - 5, ly - size, len + 10, size * 1.4);
      ctx.fillStyle = c;
      ctx.fillText(label, lx, ly);
    }
  }
  const tenth = Math.floor(t * 10);
  if (!playback?.playing || stamp !== tenth) {
    est.forEach((pair, i) => panel(i, pair));
    clock();
    $("clockText").textContent = t.toFixed(1) + " s";
    $("source").textContent =
      D.sensors.length === 1
        ? "1 receiver"
        : $("scenario").value === "gap" && t >= 7 && t < 12
          ? "Telemetry gap"
          : "5 receivers";
    stamp = tenth;
  }
}

function panel(i, pair) {
  const el = $("c" + i);
  el.hidden = !visible(i);
  if (el.hidden) return;
  const link = D.links[i];
  const out = [
    `<div class="head"><h2>Link ${i + 1}</h2><span>${link.mode.replace("lora", "")} packets a second</span></div>`,
  ];
  const row = (label, value) =>
    out.push(`<div class="row"><span class="k">${label}</span><span>${value}</span></div>`);
  for (const role of ["pilot", "drone"]) {
    const item = pair[role],
      air = role === "drone";
    const status = !item ? "No fix" : (item.stale ? "Last " : "") + item.age.toFixed(1) + " s ago";
    out.push(
      `<div class="role">${air ? "▲ Drone" : "● Pilot handset"}<span class="${item?.stale ? "late" : ""}">${status}</span></div>`
    );
    if (!item) continue;
    const { h, speed, stale } = item;
    row(stale ? "Last fix (m)" : "Position (m)", Math.round(h[1]) + " E, " + Math.round(h[2]) + " N");
    row("95% semi-axes", h[3].toFixed(1) + " × " + h[4].toFixed(1) + " m");
    if (air) row("Speed", speed === null ? "—" : speed.toFixed(1) + " m/s");
    if ($("truth").checked) {
      const [e, n] = air ? truthAt(link, h[0]) : link.pilot;
      row("Error at fix", Math.hypot(h[1] - e, h[2] - n).toFixed(1) + " m");
    }
  }
  const d = separation(pair);
  row("Separation", d === null ? "—" : Math.round(d) + " m");
  const html = out.join("");
  if (el.dataset.render !== html) {
    el.innerHTML = html;
    el.dataset.render = html;
  }
}

// Both ends of a link share one clock. A fix carries its burst's time, so the drone's replies land on the handset's beat.
function clock() {
  const link = D.links[clocked], interval = 1 / +link.mode.replace("lora", ""), color = COL[clocked], marks = [];
  let handset = null, drone = 0;
  for (let i = atTime(D.fixes, t); i >= 0 && t - D.fixes[i][0] < CLOCK_SPAN_S; i--) {
    const [t0, , , , , , of, air] = D.fixes[i], mine = of === clocked;
    if (mine && air) drone++;
    if (mine && !air) handset ??= t0;
    marks.push({ t0, colour: !mine ? C.muted : air ? C.text : color, size: mine && air ? 11 : 5, alpha: mine ? (air ? 1 : 0.6) : 0.35 });
  }
  marks.sort((a, b) => a.size - b.size);
  drawClock($("clock"), { interval, tol: CLOCK_TOL_S, now: t, span: CLOCK_SPAN_S, marks, hands: handset === null ? [] : [{ t0: handset, colour: color }] });
  explain($("why"), handset === null ? ["No packets located", "With no position fixes there is nothing to pair."]
    : drone ? ["Same beat, so same link", `The drone’s ${drone === 1 ? "reply lands" : `${drone} replies land`} on the handset’s ${beat(interval)} beat. That is how the two positions are paired. Pale dots belong to the other link.`]
    : ["Handset only", `The handset keeps its ${beat(interval)} beat, but no reply from the drone has been located in the last ${CLOCK_SPAN_S} seconds.`]);
}
for (const input of document.querySelectorAll("input[name=link]")) input.onchange = () => { clocked = +input.value; stamp = -1; schedule(); };

function fit() {
  east = north = 0;
  PX = H / 3350;
  if (active >= 0 && D) {
    const pair = snapshot(D.tracks, t)[active];
    const points = Object.values(pair).map(a => a.h);
    if (points.length === 2) {
      const [a, b] = points;
      east = (a[1] + b[1]) / 2;
      north = (a[2] + b[2]) / 2;
      PX = Math.min(
        2,
        (W * 0.68) / Math.max(1, Math.abs(a[1] - b[1])),
        (H * 0.68) / Math.max(1, Math.abs(a[2] - b[2]))
      );
    }
  }
  stamp = -1;
  schedule();
}
function zoom(factor, x = W / 2, y = H / 2) {
  const before = PX;
  PX = Math.max(H / 3350, Math.min(8, PX * factor));
  east += (x - W / 2) * (1 / before - 1 / PX);
  north -= (y - H / 2) * (1 / before - 1 / PX);
  clamp();
}
function clamp() {
  east = Math.max(-1800, Math.min(1800, east));
  north = Math.max(-1800, Math.min(1800, north));
  schedule();
}
$("plus").onclick = () => zoom(1.5);
$("minus").onclick = () => zoom(1 / 1.5);
$("home").onclick = fit;
$("focusLink").onchange = e => {
  active = e.target.value === "all" ? -1 : +e.target.value;
  if (active >= 0) document.querySelector(`input[name=link][value="${clocked = active}"]`).checked = true;
  fit();
};
cv.onwheel = e => {
  e.preventDefault();
  zoom(1.25 ** Math.sign(-e.deltaY), (e.offsetX * W) / cv.clientWidth, (e.offsetY * H) / cv.clientHeight);
};
cv.onpointerdown = e => {
  if (!e.isPrimary) return;
  cv.setPointerCapture(e.pointerId);
  pointer = { x: e.clientX, y: e.clientY, east, north };
};
cv.onpointermove = e => {
  if (!pointer || !e.isPrimary) return;
  east = pointer.east - ((e.clientX - pointer.x) * W) / cv.clientWidth / PX;
  north = pointer.north + ((e.clientY - pointer.y) * H) / cv.clientHeight / PX;
  clamp();
};
cv.onlostpointercapture = () => (pointer = null);
cv.onkeydown = e => {
  const action = {
    "+": () => zoom(1.5),
    "=": () => zoom(1.5),
    "-": () => zoom(1 / 1.5),
    Home: fit,
    ArrowUp: () => (north += 60 / PX),
    ArrowDown: () => (north -= 60 / PX),
    ArrowLeft: () => (east -= 60 / PX),
    ArrowRight: () => (east += 60 / PX),
  }[e.key];
  if (action) {
    e.preventDefault();
    action();
    clamp();
  }
};
for (const id of ["truth", "hyp", "raw"])
  $(id).onchange = () => {
    stamp = -1;
    schedule();
  };
function changeScenario(jump) {
  if (!normal) return;
  const mode = $("scenario").value;
  D = scenario(normal, mode);
  $("explain").textContent = {
    both: "Both links share the plot. Each position updates only when a new saved estimate arrives.",
    gap: "Drone reports are hidden from 7 to 12 s. Hollow markers show old fixes. Handsets continue updating.",
    silent:
      "Link 2 follows a scripted route with no radio observations. Turn on Ground truth to reveal it. Silence alone cannot establish autonomy.",
    single:
      "One receiver cannot supply arrival-time differences. Ground truth still shows the simulated aircraft, but the receiver has no position fixes.",
  }[mode];
  cv.setAttribute("aria-label", "Simulated receiver map. " + $("explain").textContent);
  if (jump && mode === "gap") {
    playback.seek(t = 9.5);
  }
  if (jump) {
    active = -1;
    $("focusLink").value = "all";
    $("truth").checked = false;
  }
  fit();
}
$("scenario").onchange = () => changeScenario(true);
try {
  const response = await fetch("demo/locate.json");
  if (!response.ok) throw Error("missing replay");
  normal = await response.json();
  changeScenario(false);
  playback = player({ duration: D.duration_s, still: 6, canvas: cv, draw(now) { t = now; draw(); } });
  t = playback.t;
  active = $("focusLink").value === "all" ? -1 : +$("focusLink").value;
  fit();
} catch {
  say("source", "Replay unavailable");
  say("c0", "Could not load the saved tracks. Serve the docs folder over http, or build the offline copy.");
}
