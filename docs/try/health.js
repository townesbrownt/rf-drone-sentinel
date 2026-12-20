// Simulated receiver quality, outside the FPGA path. Same rule as sentinel.capture.
export class CaptureHealth {
  blocks = 0;
  gaps = 0;
  overload = 0;

  push(i, q) {
    if (!i.length || i.length !== q.length) throw Error("Expected two nonempty sample channels");
    let active = 0, rails = 0;
    for (let k = 0; k < i.length; k++) {
      const x = i[k], y = q[k];
      active |= x | y;
      if (x <= -2048 || x >= 2047 || y <= -2048 || y >= 2047) rails++;
    }
    this.blocks++;
    if (!active) this.gaps++;
    else if (100 * rails >= i.length) this.overload++;
  }
}

// Apply the fault after generating the band so the same seed always generates the same traffic.
export function receiver(profile, n, i, q) {
  if (profile === "gaps" && n % 40 < 5) {
    i.fill(0); q.fill(0);
  } else if (profile === "overload") {
    const clip = x => Math.max(-2048, Math.min(2047, x * 256));
    for (let k = 0; k < i.length; k++) { i[k] = clip(i[k]); q[k] = clip(q[k]); }
  }
}
