// The packet clock: the idea the detector is built on, as an instrument. One turn is one packet interval. A burst sits at
// the angle of its start time within that interval, new bursts on the rim, older ones drifting to the middle. A drone link
// keeps time, so its packets line up like a clock hand. Everything else scatters.
import { C, DISPLAY, MONO, rgba } from "./page.js";

const phase = (t, interval) => (t / interval % 1 + 1) % 1;

// marks: [{ t0, colour, size, alpha }]; hands: [{ t0, colour }] draws the tolerance wedge a burst's beat allows.
export function drawClock(canvas, { interval, tol = 0, now, span, marks, hands = [], focus = null }) {
  const ctx = canvas.getContext("2d"), W = canvas.width, c = W / 2, R = W * 0.39, hub = W * 0.1;
  const angle = t => phase(t, interval) * 2 * Math.PI - Math.PI / 2;
  const radius = t => hub + (R - hub) * Math.max(0, 1 - (now - t) / span);
  ctx.clearRect(0, 0, W, W);
  ctx.lineWidth = 1.5;
  for (let n = 1; n <= 4; n++) {
    ctx.strokeStyle = n === 4 ? C.muted : C.line;
    ctx.beginPath(); ctx.arc(c, c, hub + (R - hub) * n / 4, 0, 2 * Math.PI); ctx.stroke();
  }
  ctx.font = `${W * 0.036}px ${MONO}`; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillStyle = C.muted;
  for (let n = 0; n < 40; n++) {
    const a = n / 40 * 2 * Math.PI - Math.PI / 2, x = Math.cos(a), y = Math.sin(a), long = n % 10 === 0;
    ctx.strokeStyle = long ? C.text : C.muted;
    ctx.beginPath(); ctx.moveTo(c + x * R, c + y * R); ctx.lineTo(c + x * (R + W * (long ? 0.028 : 0.013)), c + y * (R + W * (long ? 0.028 : 0.013))); ctx.stroke();
    if (!long) continue;
    const side = n % 20 !== 0;  // the side labels sit above their ticks, against the edge, where "3.75" has room
    ctx.textAlign = side ? (x > 0 ? "right" : "left") : "center";
    ctx.fillText(String(+(interval * 1e3 * n / 40).toFixed(2)), side ? (x > 0 ? W - 2 : 2) : c, side ? c - W * 0.03 : c + y * (R + W * 0.06));
  }
  ctx.textAlign = "center";
  for (const h of hands) {
    const wide = Math.max(tol / interval * 2 * Math.PI, 0.03);
    ctx.fillStyle = rgba(h.colour, 0.3);
    ctx.beginPath(); ctx.arc(c, c, R, angle(h.t0) - wide, angle(h.t0) + wide); ctx.arc(c, c, hub, angle(h.t0) + wide, angle(h.t0) - wide, true); ctx.fill();
  }
  for (const m of marks) {
    if (m.t0 > now || now - m.t0 > span + 1e-9) continue;
    const a = angle(m.t0), r = radius(m.t0);
    ctx.fillStyle = rgba(m.colour, m.alpha ?? 1);
    ctx.beginPath(); ctx.arc(c + Math.cos(a) * r, c + Math.sin(a) * r, m.size * W / 600, 0, 2 * Math.PI); ctx.fill();
  }
  if (focus && now - focus.t0 <= span && focus.t0 <= now) {
    const a = angle(focus.t0), r = radius(focus.t0);
    ctx.strokeStyle = C.text; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.arc(c + Math.cos(a) * r, c + Math.sin(a) * r, W * 0.024, 0, 2 * Math.PI); ctx.stroke();
  }
  ctx.fillStyle = C.bg; ctx.beginPath(); ctx.arc(c, c, hub, 0, 2 * Math.PI); ctx.fill();
  ctx.fillStyle = C.text; ctx.font = `800 ${W * 0.062}px ${DISPLAY}`;
  ctx.fillText(String(+(interval * 1e3).toFixed(2)), c, c - W * 0.012);
  ctx.font = `${W * 0.032}px ${MONO}`; ctx.fillStyle = C.muted; ctx.fillText("ms", c, c + W * 0.038);
  ctx.textAlign = "start"; ctx.textBaseline = "alphabetic";
}

// The explanation beside the dial: a heading and a sentence. Screen readers hear it when it answers a selection, not
// each time playback changes it.
export function explain(el, [head, why], answer = false) {
  el.setAttribute("aria-live", answer ? "polite" : "off");
  if (el.dataset.said === head + why) return;
  el.dataset.said = head + why;
  const b = document.createElement("b");
  b.textContent = head;
  el.replaceChildren(b, why);
}
