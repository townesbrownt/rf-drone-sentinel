// Lets you hear the packet clock: drone packets tick, other radios thud. Off until asked for.
export function ticker() {
  let audio = null, on = false, recent = [];
  return {
    enable(value) {
      on = value;
      if (on) (audio ??= new AudioContext()).resume();
    },
    tick({ drone }) {
      if (!on || !audio) return;
      const now = audio.currentTime;
      recent = recent.filter(t => now - t < 0.05);
      if (!drone && recent.length > 3) return;  // a crowd of short bursts stays a murmur
      recent.push(now);
      const wave = audio.createOscillator(), gain = audio.createGain();
      wave.type = drone ? "square" : "sine";
      wave.frequency.value = drone ? 1500 : 170;
      gain.gain.setValueAtTime(drone ? 0.07 : 0.05, now);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + (drone ? 0.03 : 0.05));
      wave.connect(gain).connect(audio.destination);
      wave.start(now); wave.stop(now + 0.06);
    },
  };
}
