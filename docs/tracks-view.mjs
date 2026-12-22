import { atTime, scenario, snapshot, separation } from "./tracks.mjs";
const $ = id => document.getElementById(id);
const cv = $("map"),
  ctx = cv.getContext("2d");
const COL = ["#ff9156", "#78b6ff"],
  TRUTH = "#6FB7A7";
const MONO = '"IBM Plex Mono", ui-monospace, monospace';
const W = cv.width,
  H = cv.height;
let PX = H / 3350,
  east = 0,
  north = 0,
  active = -1,
  pointer = null;
const X = e => W / 2 + (e - east) * PX,
  Y = n => H / 2 - (n - north) * PX;
let D,
  normal,
  t = 0,
  playing = !matchMedia("(prefers-reduced-motion: reduce)").matches;
let last = null,
  pending = 0,
  stamp = -1;
const visible = i => active === -1 || active === i;
function rgba(hex, a) {
  const v = parseInt(hex.slice(1), 16);
  return `rgba(${v >> 16},${(v >> 8) & 255},${v & 255},${a})`;
}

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
  ctx.fillStyle = "#141a19";
  ctx.fillRect(0, 0, W, H);
  ctx.font = `16px ${MONO}`;
  const step = PX > 3 ? 50 : PX > 1 ? 100 : PX > 0.5 ? 250 : 500;
  for (let v = -5000; v <= 5000; v += step) {
    ctx.strokeStyle = v ? "#25332f" : "#46584d";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(X(v), 0);
    ctx.lineTo(X(v), H);
    ctx.moveTo(0, Y(v));
    ctx.lineTo(W, Y(v));
    ctx.stroke();
    ctx.fillStyle = "#92a49b";
    if (X(v) > 80 && X(v) < W - 75) ctx.fillText(v + " E", X(v) + 6, H - 10);
    if (Y(v) > 35 && Y(v) < H - 45) ctx.fillText(v + " N", 10, Y(v) - 6);
  }
  ctx.strokeStyle = "#6b8177";
  ctx.setLineDash([3, 9]);
  ctx.beginPath();
  D.sensors.forEach((s, i) => (i ? ctx.lineTo(X(s.e), Y(s.n)) : ctx.moveTo(X(s.e), Y(s.n))));
  ctx.closePath();
  ctx.stroke();
  ctx.setLineDash([]);
  for (const s of D.sensors) {
    const x = X(s.e),
      y = Y(s.n);
    ctx.fillStyle = "#f6edd8";
    ctx.beginPath();
    ctx.moveTo(x, y - 9);
    ctx.lineTo(x + 9, y);
    ctx.lineTo(x, y + 9);
    ctx.lineTo(x - 9, y);
    ctx.fill();
    ctx.font = `18px ${MONO}`;
    ctx.fillText(s.name + " · " + s.h + " m", x + 15, y + 6);
  }
  ctx.fillStyle = "#f5ede4";
  ctx.font = `bold 18px ${MONO}`;
  ctx.fillText("↑ N", 16, 25);
  ctx.fillRect(89, 15, step * PX, 3);
  ctx.fillText(step + " m", 100 + step * PX, 23);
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
      const c = stale ? "#c1b9a9" : color,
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
      ctx.fillStyle = stale ? "#141a19" : c;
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
      const label = (stale ? "LAST " : "") + (air ? "DRONE " : "HANDSET ") + (i + 1);
      ctx.font = `bold ${cv.clientWidth < 550 ? 27 : 21}px ${MONO}`;
      const len = ctx.measureText(label).width;
      const lx = Math.max(8, Math.min(W - len - 8, x - len / 2)),
        ly = y < 60 ? y + 43 : y - 25;
      ctx.fillStyle = "#101615ed";
      ctx.fillRect(lx - 5, ly - 24, len + 10, 31);
      ctx.fillStyle = c;
      ctx.fillText(label, lx, ly);
    }
  }
  const tenth = Math.floor(t * 10);
  if (!playing || stamp !== tenth) {
    est.forEach((pair, i) => panel(i, pair));
    $("clock").textContent = "t = " + t.toFixed(1) + " s";
    $("source").textContent =
      D.sensors.length === 1
        ? "1 receiver"
        : $("scenario").value === "gap" && t >= 7 && t < 12
          ? "Telemetry gap"
          : "5 receivers";
    $("scrub").value = Math.round((t / D.duration_s) * 1000);
    stamp = tenth;
  }
}

function panel(i, pair) {
  const el = $("c" + i);
  el.hidden = !visible(i);
  if (el.hidden) return;
  const link = D.links[i];
  const out = [
    `<h2 style="color:${i ? "#204f9a" : "#ac381a"}">Link ${i + 1}<small>ELRS · ${link.mode.replace("lora", "")} Hz</small></h2>`,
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
    row(stale ? "Last fix (m)" : "Position (m)", Math.round(h[1]) + " E · " + Math.round(h[2]) + " N");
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

function schedule() {
  if (D && !document.hidden && !pending) pending = requestAnimationFrame(frame);
}
function frame(now) {
  pending = 0;
  if (last !== null && playing) t = (t + ((now - last) / 1000) * Number($("speed").value)) % D.duration_s;
  last = now;
  draw();
  if (playing) schedule();
}
function pause(value) {
  playing = !value;
  last = null;
  $("play").textContent = playing ? "Pause" : "Play";
  schedule();
}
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
$("play").onclick = () => pause(playing);
$("scrub").oninput = e => {
  if (D) {
    t = (e.target.value / 1000) * D.duration_s;
    pause(true);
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
    t = 9.5;
    pause(true);
  }
  if (jump) {
    active = -1;
    $("focusLink").value = "all";
    $("truth").checked = false;
  }
  fit();
}
$("scenario").onchange = () => changeScenario(true);
document.addEventListener("visibilitychange", () => {
  last = null;
  schedule();
});
window.addEventListener("resize", schedule);
const q = new URLSearchParams(location.search);
try {
  const response = await fetch("demo/locate.json");
  if (!response.ok) throw Error("missing replay");
  normal = await response.json();
  changeScenario(false);
  if (q.has("paused")) playing = false;
  t = q.has("t") ? Math.min(D.duration_s, Math.max(0, Number(q.get("t")) || 0)) : playing ? 0 : 6;
  active = $("focusLink").value === "all" ? -1 : +$("focusLink").value;
  fit();
  pause(!playing);
  document.fonts.ready.then(schedule);
} catch {
  $("source").textContent = "Replay unavailable";
  $("c0").textContent = "Serve the complete docs folder over HTTP and reload.";
}

// Scripted review exercises only. These are not sensor inputs or a classifier.
const examples = {
  quiet: ["No report", "Object visible", "Wind noise",
    "One visual observation. No radio report does not establish autonomous flight, identity or intent."],
  conflict: ["Activity reported", "Object identified as a bird", "Inconclusive",
    "Conflicting evidence. The radio report could be unrelated to the object in the image."],
  old: ["No report", "Frozen frame · 30 s old", "Unavailable",
    "Stale image. The last frame describes the past. Current conditions are unknown."],
  out: ["Disconnected", "Unavailable", "Disconnected",
    "Coverage unavailable. No source is reporting. Do not issue an all-clear."],
  double: ["Two reports", "One object visible", "One sound reported",
    "Count unknown. Multiple reports can describe the same object. The sound could have a different source."],
  agree: ["Activity reported", "Aircraft visible", "Sound reported",
    "Reports are consistent with an aircraft. They do not establish a common source, the flight mode or a threat."]
};
function review() {
  const rows = examples[$("exercise").value];
  const cells = ["Radio", "Camera", "Acoustic"].map((name,i) => {
    const cell = document.createElement("div"), label = document.createElement("b");
    label.textContent = name;
    cell.append(label,rows[i]);
    return cell;
  });
  const summary = document.createElement("p");
  summary.textContent = rows[3];
  $("reports").replaceChildren(...cells,summary);
  incident();
}
$("exercise").onchange = review;
review();

// The human exercise is deliberately independent of the simulated instruments.
function incident() {
  const [title, advice] = {
    unknown: ["Unassessed", "No incident information is available. This does not mean the area is clear."],
    concern: ["Safety review", "Follow the site reporting procedure. Record only direct observations when safe. Do not approach or pursue anyone."],
    alert: ["Official warning", "Follow the issuing authority’s instructions immediately. Do not wait for a sensor reading."],
    danger: ["Emergency", "Get to safety and contact local emergency services as soon as it is safe. Stay away from debris."]
  }[$("incident").value];
  $("severity").textContent = title;
  $("response").textContent = advice;
  const [protect,notify] = {
    unknown:["Keep routine precautions in place. Missing reports are not evidence of safety.",
      "Do not describe an unverified signal as an aircraft. Record which sources were available."],
    concern:["Avoid approaching the aircraft, its operator or any debris. Follow your site’s safety plan.",
      "If you witness dangerous operation, contact local first responders. Explain what you saw and when."],
    alert:["Follow official shelter or evacuation instructions. Do not delay to inspect the display.",
      "Use official updates. When safe, tell the designated safety contact which warning you received."],
    danger:["Leave immediate danger if safe to do so. Keep away from fallen objects and warn others from safety.",
      "Contact local emergency services. Give your location, immediate hazards and known injuries. Follow dispatcher instructions."]
  }[$("incident").value];
  const rows = examples[$("exercise").value];
  $("protect").textContent=protect;
  $("notify").textContent=notify;
  $("reviewNote").textContent={
    quiet:"Record the visual observation separately. The radio report is absent.",
    conflict:"Keep the conflicting accounts. Do not merge unrelated observations into one event.",
    old:"Mark the image as historical. Record when the feed last updated.",
    out:"Mark the interval as missing coverage. Recovery does not establish what happened during the gap.",
    double:"Flag possible duplicates. Leave the aircraft count unknown.",
    agree:"Preserve each source separately. Agreement does not establish identity or intent."
  }[$("exercise").value];
  $("practice").textContent=[
    "TRAINING ONLY · SYNTHETIC REPORT", "Human input — "+$("incident").selectedOptions[0].text,
    "Response — "+title, "Radio — "+rows[0], "Camera — "+rows[1], "Acoustic — "+rows[2],
    "Limit — "+rows[3], "Review — "+$("reviewNote").textContent,
    "Intent unknown. No report sent."
  ].join("\n");
}
$("incident").onchange = incident;
incident();

function download(name, text, type) {
  const a=document.createElement("a");
  a.href=URL.createObjectURL(new Blob([text], {type}));
  a.download=name;
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
$("saveBrief").onclick=()=>download("practice-only.txt",$("practice").textContent,"text/plain");
$("runChecks").onclick=async()=>{
  $("runChecks").disabled=true;
  $("saveChecks").disabled=true;
  $("checkRows").replaceChildren();
  $("soak").textContent="";
  const status=$("benchStatus");
  status.textContent="Running…";
  try {
    const {runAcceptance}=await import("./acceptance.mjs");
    const start=performance.now();
    const report=await runAcceptance(async(n,total)=>{
      status.textContent="Checking "+Math.round(n/total*100)+"%";
      await new Promise(done=>setTimeout(done,0));
    });
    report.elapsedMs=Math.round(performance.now()-start);
    const passed=report.cases.filter(c=>c.passed).length;
    status.textContent=passed+" of "+report.cases.length+" passed";
    for (const c of report.cases) {
      const item=document.createElement("details"), label=document.createElement("summary");
      label.textContent=(c.passed?"PASS · ":"FAIL · ")+c.name;
      item.className=c.passed?"ok":"failed";
      item.open=!c.passed;
      item.append(label);
      for (const [name,values] of [["Expected",c.expected],["Observed",c.observed]]) {
        const line=document.createElement("p");
        line.textContent=name+" — "+values.join(" → ");
        item.append(line);
      }
      if(c.id==="soak")item.append("Blocks accepted · unexpected states · timestamps retained · correct order");
      $("checkRows").append(item);
    }
    const {blocks, simulatedSeconds, retained, historyBytes}=report.soak;
    $("soak").textContent=blocks.toLocaleString()+" blocks · "+simulatedSeconds/3600+" simulated hours · "+
      report.elapsedMs+" ms elapsed · "+retained+" timestamps retained ("+historyBytes+" bytes of history).";
    $("saveChecks").onclick=()=>download("virtual-receiver.json",JSON.stringify(report,null,2),"application/json");
    $("saveChecks").disabled=false;
  } catch {status.textContent="Test incomplete. Reload the complete demo and retry.";}
  finally {$("runChecks").disabled=false;}
};
