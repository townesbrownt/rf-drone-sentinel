// The waterfall picture that the monitor draws: rows of power, detections as boxes, a frequency axis.
import { C, MONO, rgba, textScale } from "./page.js";

export function waterfall(canvas, scene, image, window_s) {
  const ctx = canvas.getContext("2d"), W = canvas.width, AXIS = 44, H = canvas.height - AXIS;
  const x = f => (f - scene.f_lo) / (scene.f_hi - scene.f_lo) * W;
  const place = (b, t) => {  // a burst's box at scene time t; newest at the top
    const left = x(b.f - b.bw / 2), top = (t - b.t1) / window_s * H;
    return { x: left, y: top, w: Math.max(x(b.f + b.bw / 2) - left, 3), h: (b.t1 - b.t0) / window_s * H };
  };

  function background(t) {
    ctx.fillStyle = C.bg; ctx.fillRect(0, 0, W, canvas.height);
    const r1 = (t - scene.t0_s) / scene.row_s, rows = window_s / scene.row_s, r0 = r1 - rows;
    const s0 = Math.max(0, r0), s1 = Math.min(scene.rows, r1);
    if (s1 > s0) {
      ctx.save(); ctx.imageSmoothingEnabled = false; ctx.translate(0, H); ctx.scale(1, -1);
      // Channel k is centred at f_lo + k * fs/256, so its pixel starts half a channel to the left.
      ctx.drawImage(image, 0, s0, image.width, s1 - s0, -W / image.width / 2, (s0 - r0) / rows * H, W, (s1 - s0) / rows * H);
      ctx.restore();
    }
    ctx.strokeStyle = rgba(C.text, 0.07); ctx.lineWidth = 1; ctx.beginPath();
    for (let f = 900e6; f <= 930e6; f += 2e6) { ctx.moveTo(Math.round(x(f)) + 0.5, 0); ctx.lineTo(Math.round(x(f)) + 0.5, H); }
    for (let k = 1; k < 5; k++) { const y = Math.round(k * H / 5) + 0.5; ctx.moveTo(0, y); ctx.lineTo(W, y); }
    ctx.stroke();
  }

  function box(b, t, colour, width, { dash = [], fill = 0, label = "" } = {}) {
    const r = place(b, t), size = 12 * textScale(canvas);
    ctx.setLineDash(dash); ctx.strokeStyle = colour; ctx.lineWidth = width; ctx.strokeRect(r.x, r.y, r.w, r.h); ctx.setLineDash([]);
    if (fill) { ctx.fillStyle = rgba(C.drone, fill); ctx.fillRect(r.x, r.y, r.w, r.h); }
    if (label && r.h > size * 1.4) {
      ctx.font = `${size}px ${MONO}`; ctx.fillStyle = colour;
      ctx.fillText(label, Math.min(r.x + r.w + 4, W - ctx.measureText(label).width - 4), Math.max(size, r.y + size));
    }
  }

  function axis() {
    const scale = textScale(canvas), size = 12 * scale, step = scale > 1.6 ? 8e6 : 4e6;
    ctx.fillStyle = C.panel; ctx.fillRect(0, H, W, AXIS);
    ctx.fillStyle = C.drone; ctx.fillRect(0, H, W, 1.5);
    ctx.font = `${size}px ${MONO}`; ctx.textAlign = "center"; ctx.fillStyle = C.muted; ctx.strokeStyle = C.muted; ctx.lineWidth = 1;
    for (let f = 900e6; f <= 930e6; f += 2e6) {
      ctx.beginPath(); ctx.moveTo(x(f), H); ctx.lineTo(x(f), H + 6); ctx.stroke();
      if ((f - 904e6) % step === 0) {
        const name = f / 1e6 + (scale > 1.6 ? "" : " MHz"), half = ctx.measureText(name).width / 2;
        ctx.fillText(name, Math.max(half, x(f)), H + 10 + size);
      }
    }
    ctx.textAlign = "start";
    ctx.strokeStyle = rgba(C.text, 0.4); ctx.setLineDash([2, 4]);  // the ISM band's edges
    for (const f of [902e6, 928e6]) { ctx.beginPath(); ctx.moveTo(x(f), 0); ctx.lineTo(x(f), H); ctx.stroke(); }
    ctx.setLineDash([]);
    for (const [text, y] of [["now", size + 4], [`${window_s * 1e3} ms ago`, H - 8]]) {
      ctx.fillStyle = rgba(C.bg, 0.75); ctx.fillRect(3, y - size, ctx.measureText(text).width + 8, size + 5);
      ctx.fillStyle = C.text; ctx.fillText(text, 7, y);
    }
  }

  // Lines from a burst to the earlier ones that share its beat
  function ties(from, to, t) {
    const a = place(from, t);
    ctx.strokeStyle = rgba(C.drone, 0.5); ctx.lineWidth = 1.2; ctx.beginPath();
    for (const b of to) { const r = place(b, t); ctx.moveTo(a.x + a.w / 2, a.y + a.h); ctx.lineTo(r.x + r.w / 2, r.y + r.h); }
    ctx.stroke();
  }

  return { W, H, place, background, box, axis, ties };
}

// The burst under a pointer: the smallest box that contains it, or the nearest within reach.
export function pick(canvas, event, boxes) {
  const s = canvas.width / canvas.clientWidth, px = event.offsetX * s, py = event.offsetY * s, reach = 14 * Math.max(1, s);
  let best = null, score = Infinity;
  for (const { id, x, y, w, h } of boxes) {
    const d = Math.hypot(Math.max(x - px, 0, px - x - w), Math.max(y - py, 0, py - y - h));
    const rank = d ? 1e6 + d : w * h;
    if (d <= reach && rank < score) { score = rank; best = id; }
  }
  return best;
}
