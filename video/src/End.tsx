import { AbsoluteFill, Interactive, interpolate, useCurrentFrame } from "remotion";
import { C, display, mono } from "./theme";

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

export const End: React.FC = () => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill style={{ backgroundColor: C.bg, color: C.text, fontFamily: mono, padding: "0 140px", justifyContent: "center" }}>
      <div style={{ fontFamily: display, fontWeight: 700, fontSize: 120, textTransform: "uppercase", lineHeight: 1 }}>rf-drone-sentinel</div>
      <div style={{ height: 4, backgroundColor: C.drone, margin: "34px 0" }} />
      <Interactive.Div name="Repo" style={{ fontSize: 52, color: C.teal, opacity: interpolate(frame, [6, 18], [0, 1], clamp) }}>
        github.com/townesbrownt/rf-drone-sentinel
      </Interactive.Div>
      <Interactive.Div name="Scope" style={{ fontSize: 34, color: C.muted, marginTop: 30, opacity: interpolate(frame, [14, 26], [0, 1], clamp) }}>
        Receive only. Simulated signals; every number comes from a script in the repo.
      </Interactive.Div>
    </AbsoluteFill>
  );
};
