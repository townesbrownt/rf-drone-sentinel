// Playback for a recorded scene: play, speed, time slider, keyboard. It draws only when something changed, and stops
// while the tab is hidden. onplay runs when someone resumes playback. ?t=SECONDS sets the start and ?paused holds it there (used by the capture scripts).
import { $, calm, fonts, params } from "./page.js";

export function player({ duration, still, canvas, draw, onplay }) {
  let t = params.has("t") ? Math.min(duration, Math.max(0, +params.get("t") || 0)) : calm || params.has("paused") ? still : 0;
  let playing = !calm && !params.has("paused"), last = null, pending = 0;

  const schedule = () => { if (!document.hidden && !pending) pending = requestAnimationFrame(frame); };
  function frame(now) {
    pending = 0;
    const from = t;
    if (playing && last !== null) t = (t + (now - last) / 1000 * +$("speed").value) % duration;
    last = now;
    $("scrub").value = t / duration * 1000;
    draw(t, from);
    if (playing) schedule();
  }
  const api = {
    get t() { return t; },
    get playing() { return playing; },
    redraw: schedule,
    play(on) { playing = on; last = null; $("play").textContent = on ? "Pause" : "Play"; schedule(); },
    seek(to) { t = Math.min(duration, Math.max(0, to)); api.play(false); },
  };
  $("scrub").step = "any";
  const toggle = () => { api.play(!playing); if (playing) onplay?.(); };
  $("play").onclick = toggle;
  $("scrub").oninput = e => api.seek(e.target.value / 1000 * duration);
  canvas.addEventListener("keydown", e => { if (e.key === " ") { e.preventDefault(); toggle(); } });
  document.addEventListener("visibilitychange", () => { last = null; schedule(); });
  addEventListener("resize", schedule);
  fonts.then(schedule);
  api.play(playing);
  return api;
}
