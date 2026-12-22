// Which earlier bursts share a burst's beat. Used only to draw and explain: the decisions come from the detector, and
// tests/site.mjs checks that these counts match the ones it used.

// The packet format a burst could be, from its length and width alone.
export function shape(burst, rule) {
  if (burst.bw < rule.bw_hz[0] || burst.bw > rule.bw_hz[1]) return null;
  return Object.keys(rule.modes).find(m => Math.abs(burst.t1 - burst.t0 - rule.modes[m].toa) <= rule.toa_tol_s) ?? null;
}

// Earlier bursts of the same shape, and which of them land on the burst's own beat. bursts may be
// in start or closing order: nothing lasts longer than LONGEST_S, so that is how far out of order a start can be.
const LONGEST_S = 0.27;
export function votes(bursts, k, rule) {
  const b = bursts[k], { interval } = rule.modes[b.mode], span = reach(rule, b.mode), hits = [], tested = [];
  for (let j = k - 1; j >= 0 && bursts[j].t0 >= b.t0 - span - LONGEST_S; j--) {
    const age = b.t0 - bursts[j].t0;
    if (bursts[j].mode !== b.mode || bursts[j].t1 > b.t1 || age < 0 || age > span + 1e-9) continue;
    tested.push(j);
    const beats = age / interval, whole = Math.round(beats);
    if (whole >= 1 && Math.abs(beats - whole) * interval <= rule.tol_s + 1e-9) hits.push(j);
  }
  return { hits, tested };
}

// The bursts the dial shows, and the moment their ages count from. For a selected burst that is its own start, as in
// votes(), so every packet the explanation counts is on the dial.
export function dialled(bursts, k, now, span) {
  const at = k === null ? now : bursts[k].t0, end = k === null ? now : bursts[k].t1;
  return { at, ids: [...bursts.keys()].filter(j => bursts[j].t1 <= end && bursts[j].t0 <= at && at - bursts[j].t0 <= span + 1e-9) };
}

// How far back the detector looks: 250 ms, or eight packets of a slow link
export const reach = (rule, mode) => Math.max(rule.context_s, 8 * rule.modes[mode].interval);
export const beat = interval => interval * 1e3 + " ms";
