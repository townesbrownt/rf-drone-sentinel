// Small helpers every page shares: element lookup, text updates, the stylesheet's screen colours, file downloads.
export const $ = id => document.getElementById(id);

// Only touch the page when the text changes, so screen readers hear each update once.
export function say(id, text) {
  const el = $(id), changed = el.textContent !== text;
  if (changed) el.textContent = text;
  return changed;
}

export const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
export const params = new URLSearchParams(location.search);
export const MONO = '"IBM Plex Mono", Consolas, monospace';
export const DISPLAY = 'Archivo, "Arial Black", sans-serif';

// Canvas drawings take their colours from sentinel.css, so there is one place to change them.
const css = getComputedStyle(document.documentElement);
const colour = name => css.getPropertyValue("--" + name).trim();
export const C = {
  bg: colour("screen-bg"), panel: colour("screen-panel"), line: colour("screen-line"), text: colour("screen-text"),
  muted: colour("screen-muted"), drone: colour("drone"), teal: colour("teal"), links: [colour("link-1"), colour("link-2")],
};
export function rgba(hex, alpha) {
  const v = parseInt(hex.slice(1), 16);
  return `rgba(${v >> 16},${(v >> 8) & 255},${v & 255},${alpha})`;
}

// How much to enlarge canvas text so it stays readable when the canvas is shrunk to fit a phone.
export const textScale = canvas => Math.min(2.4, Math.max(1, canvas.width / (canvas.clientWidth || canvas.width) * 0.95));

export function download(name, text, type) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// Drawing text on a canvas starts a font download but does not wait for it, so redraw when this resolves.
export const fonts = Promise.all([`16px ${MONO}`, `800 16px ${DISPLAY}`].map(f => document.fonts.load(f))).catch(() => {});
