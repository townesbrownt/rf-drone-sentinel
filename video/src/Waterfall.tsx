import { AbsoluteFill, Img, interpolate, staticFile, useCurrentFrame } from "remotion";
import scene from "../../docs/demo/scene.json";
import { C, display, FPS, mono } from "./theme";

// The demo page's scene, played at 1/20 speed: one video second shows 50 ms of scene time.
const SLOWDOWN = 20;
const T0 = 0.0;
const WINDOW_S = 0.25;
const FLASH_S = 0.012;
const BLINK_S = 0.03;
const WF_W = 1040;
const WF_H = 700;
const COLS = 256;

type Burst = { t0: number; t1: number; f: number; bw: number; drone?: boolean; truth?: string; cls?: string };
const S = scene as unknown as {
  f_lo: number; f_hi: number; rows: number; row_s: number; t0_s: number; alerts: number[];
  detections: Burst[]; truth: (Burst & { kind: string })[];
};
const firstElrs = Math.min(...S.truth.filter((b) => b.kind.startsWith("elrs")).map((b) => b.t0));
const onsets = S.alerts.filter((a, i) => i === 0 || a - S.alerts[i - 1] > 0.25);
const fx = (f: number) => ((f - S.f_lo) / (S.f_hi - S.f_lo)) * WF_W;

const Row: React.FC<{ k: string; v: string }> = ({ k, v }) => (
  <div style={{ display: "flex", justifyContent: "space-between", padding: "14px 0", borderBottom: `2px dashed ${C.line}` }}>
    <span style={{ fontSize: 26, letterSpacing: "0.12em", color: C.muted, alignSelf: "center" }}>{k}</span>
    <span style={{ fontSize: 44, fontWeight: 600, fontVariantNumeric: "tabular-nums" }}>{v}</span>
  </div>
);

export const Waterfall: React.FC = () => {
  const frame = useCurrentFrame();
  const t = T0 + frame / FPS / SLOWDOWN;
  const rowPx = WF_H / (WINDOW_S / S.row_s);
  const r1 = (t - S.t0_s) / S.row_s;
  const ty = (tt: number) => ((t - tt) / WINDOW_S) * WF_H;

  const shown: Burst[] = [];
  let nDet = 0, nDrone = 0, nRight = 0;
  for (const d of S.detections) {
    if (d.t1 > t) continue;
    nDet++;
    if (d.drone) { nDrone++; if (d.truth === "elrs") nRight++; }
    if (d.t1 >= t - WINDOW_S) shown.push(d);
  }
  const recent = S.alerts.some((a) => a <= t && a > t - 0.25);
  const first = S.alerts.find((a) => a <= t);
  const onset = onsets.filter((a) => a <= t).pop();
  const blinkOff = recent && onset !== undefined && t - onset < BLINK_S && Math.floor(((t - onset) / BLINK_S) * 4) % 2 === 1;
  const lit = recent && !blinkOff;

  return (
    <AbsoluteFill style={{ backgroundColor: C.bg, color: C.text, fontFamily: mono, padding: "0 120px", flexDirection: "row", alignItems: "center", gap: 56 }}>
      <div>
        <div style={{ fontSize: 24, letterSpacing: "0.16em", color: C.muted, marginBottom: 14 }}>
          FIG. 1 — 902–928 MHz WATERFALL, NEWEST AT TOP · 1/20 SPEED
        </div>
        <div style={{ backgroundColor: C.panel, border: `2px solid ${C.line}`, padding: 12 }}>
          <div style={{ position: "relative", width: WF_W, height: WF_H, overflow: "hidden", backgroundColor: C.bg }}>
            <Img
              src={staticFile("waterfall.png")}
              style={{
                position: "absolute", left: -WF_W / COLS / 2, top: 0, width: WF_W, height: S.rows * rowPx,
                imageRendering: "pixelated", transformOrigin: "top", transform: `translateY(${r1 * rowPx}px) scaleY(-1)`,
              }}
            />
            {shown.map((d, i) => {
              const x = fx(d.f - d.bw / 2);
              const w = Math.max(fx(d.f + d.bw / 2) - x, 4);
              const fresh = d.drone && t - d.t1 < FLASH_S;
              const k = fresh ? 1 - (t - d.t1) / FLASH_S : 0;
              return (
                <div key={i} style={{
                  position: "absolute", left: x, top: ty(d.t1), width: w, height: ty(d.t0) - ty(d.t1), boxSizing: "border-box",
                  border: d.drone ? `${fresh ? 4 : 3}px solid ${C.drone}` : "1.5px solid rgba(245,237,228,0.45)",
                  backgroundColor: fresh ? `rgba(208,122,69,${0.5 * k})` : "transparent",
                }} />
              );
            })}
            <div style={{ position: "absolute", left: 10, top: 8, fontSize: 20, color: "rgba(245,237,228,0.8)" }}>NOW</div>
            <div style={{ position: "absolute", left: 10, bottom: 8, fontSize: 20, color: "rgba(245,237,228,0.8)" }}>-250 MS</div>
          </div>
          <div style={{ display: "flex", justifyContent: "space-between", fontSize: 20, color: C.muted, paddingTop: 10, borderTop: `2px solid ${C.drone}` }}>
            {[900, 904, 908, 912, 916, 920, 924, 928].map((f) => <span key={f}>{f}</span>)}
          </div>
        </div>
      </div>
      <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 28, paddingTop: 40 }}>
        <div style={{ backgroundColor: C.panel, border: `2px solid ${lit ? C.drone : C.line}`, padding: "26px 28px" }}>
          <div style={{ fontSize: 24, letterSpacing: "0.16em", color: C.muted }}>LINK STATUS</div>
          <div style={{ display: "flex", alignItems: "center", gap: 18, marginTop: 10 }}>
            <div style={{
              width: 30, height: 30, borderRadius: 15, flex: "none", backgroundColor: lit ? C.drone : recent ? C.bg : C.teal,
              boxShadow: lit ? "0 0 0 8px rgba(208,122,69,0.25), 0 0 30px rgba(208,122,69,0.6)" : "0 0 0 8px rgba(111,183,167,0.15)",
            }} />
            <div style={{ fontFamily: display, fontWeight: 700, fontSize: 50, lineHeight: 1.05, whiteSpace: "nowrap", textTransform: "uppercase", color: recent ? C.drone : C.teal }}>
              {recent ? "Drone control link" : "Band clear"}
            </div>
          </div>
          <div style={{ fontSize: 24, color: C.muted, marginTop: 14, minHeight: 64,
            opacity: first !== undefined ? interpolate(t - (first ?? t), [0, 0.004], [0, 1], { extrapolateRight: "clamp" }) : 0 }}>
            {first !== undefined ? `First alert ${((first - firstElrs) * 1e3).toFixed(0)} ms after the first drone packet` : ""}
          </div>
        </div>
        <div style={{ backgroundColor: C.panel, border: `2px solid ${C.line}`, padding: "18px 28px" }}>
          <Row k="SCENE TIME" v={`${(t * 1e3).toFixed(0)} ms`} />
          <Row k="BURSTS DETECTED" v={`${nDet}`} />
          <Row k="CALLED DRONE" v={`${nDrone}`} />
          <div style={{ display: "flex", justifyContent: "space-between", padding: "14px 0" }}>
            <span style={{ fontSize: 26, letterSpacing: "0.12em", color: C.muted, alignSelf: "center" }}>REALLY DRONE</span>
            <span style={{ fontSize: 44, fontWeight: 600, fontVariantNumeric: "tabular-nums" }}>{nDrone ? `${nRight}` : "-"}</span>
          </div>
        </div>
        <div style={{ display: "flex", gap: 28, fontSize: 24, color: C.muted, alignItems: "center" }}>
          <span style={{ width: 34, height: 22, border: `3px solid ${C.drone}` }} /> Drone
          <span style={{ width: 34, height: 22, border: "1.5px solid rgba(245,237,228,0.5)", marginLeft: 12 }} /> Other
        </div>
      </div>
    </AbsoluteFill>
  );
};
