import { AbsoluteFill, Easing, Interactive, interpolate, useCurrentFrame } from "remotion";
import { C, display, mono } from "./theme";

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

// Every figure is copied from the README, which copies it from results/*.json.
const STATS = [
  { value: "0", label: "false alerts in 620 s of drone-free traffic" },
  { value: "99.4%", label: "of \u201cdrone\u201d calls really are drones" },
  { value: "254 MHz", label: "est. max clock, bit-exact FPGA channelizer (Kria K26)" },
];

export const Results: React.FC = () => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill style={{ backgroundColor: C.bg, color: C.text, fontFamily: mono, padding: "110px 140px" }}>
      <div style={{ fontSize: 30, letterSpacing: "0.16em", color: C.teal }}>TABLE 1 — MEASURED ON SIMULATED SCENES</div>
      <div style={{ height: 4, backgroundColor: C.drone, marginTop: 20, marginBottom: 30 }} />
      {STATS.map((s, i) => (
        <Interactive.Div
          key={s.value}
          name={`Stat ${i + 1}`}
          style={{
            display: "flex", alignItems: "center", gap: 48, padding: "26px 0", borderBottom: `2px dashed ${C.line}`,
            opacity: interpolate(frame, [8 + i * 14, 20 + i * 14], [0, 1], clamp),
            translate: interpolate(frame, [8 + i * 14, 28 + i * 14], ["0px 30px", "0px 0px"], { ...clamp, easing: Easing.bezier(0.16, 1, 0.3, 1) }),
          }}
        >
          <span style={{ fontFamily: display, fontWeight: 700, fontSize: 150, lineHeight: 1, color: C.drone, minWidth: 600, whiteSpace: "nowrap" }}>{s.value}</span>
          <span style={{ fontSize: 46, color: C.text, lineHeight: 1.25 }}>{s.label}</span>
        </Interactive.Div>
      ))}
    </AbsoluteFill>
  );
};
