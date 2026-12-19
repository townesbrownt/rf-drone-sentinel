# Social clip (Remotion)

A 21 s, 1920x1080 clip for X / LinkedIn in the project's "bench instrument" look: title card, the demo scene's
waterfall with detections boxed as they end, three measured results, and the repo link.

- The waterfall scene reads `docs/demo/scene.json` and `docs/demo/waterfall.png` directly (the public folder is
  `docs/demo`), so it always shows the same pipeline output as the live demo page.
- The three results are copied from the README, which copies them from `results/*.json`. Change them there first.

```
cd video
npm i
npx remotion studio        # preview and edit
npx remotion render Clip out/rf-drone-sentinel-clip.mp4
```

Rendering is about a minute of CPU work. On a personal PC, run it through the health guard from the repo root:
`uv run python scripts/health.py -- npx --prefix video remotion render Clip video/out/rf-drone-sentinel-clip.mp4`.
