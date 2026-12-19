import { AbsoluteFill, Easing, Interactive, interpolate, useCurrentFrame } from "remotion";
import { C, display, mono } from "./theme";

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

export const Title: React.FC = () => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill style={{ backgroundColor: C.bg, color: C.text, padding: "0 140px", justifyContent: "center" }}>
      <Interactive.Div
        name="Kicker"
        style={{
          fontFamily: mono, fontSize: 34, letterSpacing: "0.18em", color: C.teal, fontWeight: 500,
          opacity: interpolate(frame, [4, 18], [0, 1], clamp),
        }}
      >
        MODEL RF-DS · RECEIVE ONLY · 902–928 MHz
      </Interactive.Div>
      <Interactive.Div
        name="Headline"
        style={{
          fontFamily: display, fontWeight: 700, fontSize: 160, lineHeight: 1, textTransform: "uppercase", whiteSpace: "nowrap",
          marginTop: 18, letterSpacing: "-0.01em",
          opacity: interpolate(frame, [8, 22], [0, 1], clamp),
          translate: interpolate(frame, [8, 30], ["0px 24px", "0px 0px"], { ...clamp, easing: Easing.bezier(0.16, 1, 0.3, 1) }),
        }}
      >
        rf-drone-sentinel
      </Interactive.Div>
      <div
        style={{
          height: 4, backgroundColor: C.drone, marginTop: 36, transformOrigin: "left",
          scale: `${interpolate(frame, [20, 48], [0, 1], { ...clamp, easing: Easing.bezier(0.65, 0, 0.35, 1) })} 1`,
        }}
      />
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 40 }}>
        <Interactive.Div
          name="Subtitle"
          style={{ fontFamily: mono, fontSize: 46, color: C.muted, opacity: interpolate(frame, [34, 50], [0, 1], clamp) }}
        >
          Finds drone control links among the band&apos;s other hoppers.
        </Interactive.Div>
        <Interactive.Div
          name="Stamp"
          style={{
            fontFamily: mono, fontSize: 30, fontWeight: 600, letterSpacing: "0.16em", border: `3px solid ${C.text}`,
            padding: "10px 22px", whiteSpace: "nowrap",
            opacity: interpolate(frame, [46, 47], [0, 1], clamp),
            scale: interpolate(frame, [46, 54], [1.25, 1], { ...clamp, easing: Easing.bezier(0.2, 0, 0, 1), output: "perceptual-scale" }),
          }}
        >
          SIMULATED BAND
        </Interactive.Div>
      </div>
    </AbsoluteFill>
  );
};
