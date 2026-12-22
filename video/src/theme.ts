// "Bench instrument" theme, the same values as scripts/theme.py SCREEN and docs/sentinel.css.
import { loadFont as loadMono } from "@remotion/google-fonts/IBMPlexMono";
import { loadFont as loadCond } from "@remotion/google-fonts/IBMPlexSansCondensed";

export const mono = loadMono("normal", { weights: ["400", "500", "600"], subsets: ["latin"] }).fontFamily;
export const display = loadCond("normal", { weights: ["700"], subsets: ["latin"] }).fontFamily;

export const C = {
  bg: "#14100C",
  panel: "#211A14",
  line: "#4A3C30",
  text: "#F5EDE4",
  muted: "#B8A898",
  drone: "#D07A45",
  teal: "#6FB7A7",
};

export const FPS = 30;
export const W = 1920;
export const H = 1080;
