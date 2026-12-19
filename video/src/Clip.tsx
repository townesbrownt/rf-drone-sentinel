import { linearTiming, TransitionSeries } from "@remotion/transitions";
import { fade } from "@remotion/transitions/fade";
import { End } from "./End";
import { Results } from "./Results";
import { Title } from "./Title";
import { Waterfall } from "./Waterfall";

const t = linearTiming({ durationInFrames: 12 });

export const Clip: React.FC = () => (
  <TransitionSeries>
    <TransitionSeries.Sequence name="Title" durationInFrames={105}>
      <Title />
    </TransitionSeries.Sequence>
    <TransitionSeries.Transition presentation={fade()} timing={t} />
    <TransitionSeries.Sequence name="Waterfall" durationInFrames={300}>
      <Waterfall />
    </TransitionSeries.Sequence>
    <TransitionSeries.Transition presentation={fade()} timing={t} />
    <TransitionSeries.Sequence name="Results" durationInFrames={165}>
      <Results />
    </TransitionSeries.Sequence>
    <TransitionSeries.Transition presentation={fade()} timing={t} />
    <TransitionSeries.Sequence name="End" durationInFrames={105}>
      <End />
    </TransitionSeries.Sequence>
  </TransitionSeries>
);
