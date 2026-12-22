// A replay cursor may only see observations at or before the displayed time.
export function atTime(rows, time) {
  let lo = 0,
    hi = rows.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (rows[mid][0] <= time) lo = mid + 1;
    else hi = mid;
  }
  return lo - 1;
}

export function snapshot(tracks, time) {
  const links = [{}, {}];
  for (const tr of tracks) {
    const k = atTime(tr.hist, time);
    if (k < 0) continue;
    const h = tr.hist[k],
      age = time - h[0];
    const stale = age >= (tr.role === "pilot" ? 0.5 : 1.5);
    let j = k;
    while (j > 0 && h[0] - tr.hist[j][0] < 2 && tr.hist[j][0] - tr.hist[j - 1][0] < 1.5) j--;
    const g = tr.hist[j],
      dt = h[0] - g[0];
    const speed = !stale && dt > 0 ? Math.hypot(h[1] - g[1], h[2] - g[2]) / dt : null;
    links[tr.link][tr.role] = { h, tr, k, age, stale, speed };
  }
  return links;
}

// A display outage masks saved observations. It does not rerun the underlying solver.
export function scenario(data, mode) {
  if (mode === "both") return data;
  if (!["gap", "silent", "single"].includes(mode)) throw Error("Unknown scenario");
  const keep = (time, link, air) => {
    if (mode === "single") return false;
    if (mode === "silent") return link !== 1;
    return !air || time < 7 || time >= 12;
  };
  const fixes = [],
    hyperbolas = {};
  data.fixes.forEach((row, i) => {
    if (!keep(row[0], row[6], row[7])) return;
    if (data.hyperbolas[i]) hyperbolas[fixes.length] = data.hyperbolas[i];
    fixes.push(row);
  });
  const tracks = data.tracks.map(tr => ({
    ...tr,
    hist: tr.hist.filter(h => keep(h[0], tr.link, tr.role === "drone")),
  }));
  const sensors = mode === "single" ? data.sensors.slice(0, 1) : data.sensors;
  return { ...data, sensors, tracks, fixes, hyperbolas };
}

export function separation({ pilot, drone }) {
  if (!pilot || !drone || pilot.stale || drone.stale) return null;
  return Math.hypot(pilot.h[1] - drone.h[1], pilot.h[2] - drone.h[2]);
}
