import { Composition, Folder } from "remotion";
import { Clip } from "./Clip";
import { End } from "./End";
import { Results } from "./Results";
import { FPS, H, W } from "./theme";
import { Title } from "./Title";
import { Waterfall } from "./Waterfall";

// 105 + 300 + 165 + 105 frames, minus three 12-frame fades = 639 frames (21.3 s)
export const RemotionRoot: React.FC = () => (
  <>
    <Composition id="Clip" component={Clip} width={W} height={H} fps={FPS} durationInFrames={639} />
    <Folder name="Clip-Scenes">
      <Composition id="Title" component={Title} width={W} height={H} fps={FPS} durationInFrames={105} />
      <Composition id="Waterfall" component={Waterfall} width={W} height={H} fps={FPS} durationInFrames={300} />
      <Composition id="Results" component={Results} width={W} height={H} fps={FPS} durationInFrames={165} />
      <Composition id="End" component={End} width={W} height={H} fps={FPS} durationInFrames={105} />
    </Folder>
  </>
);
