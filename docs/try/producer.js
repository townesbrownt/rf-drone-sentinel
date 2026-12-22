// One sequential source preserves the noise stream and every oscillator's phase.
// Each transferred pair is a credit to produce exactly one more block.
import { Band, scene } from "./signals.js";

let band, n = 0;
self.onmessage = ({ data: { init, i, q } }) => {
  if (init) {
    const { spec, settings, seconds, seed } = init;
    band = new Band(spec, scene(spec, settings, seconds, seed), seed);
  }
  band.read(i, q);
  self.postMessage({ n: ++n, i, q }, [i.buffer, q.buffer]);
};
