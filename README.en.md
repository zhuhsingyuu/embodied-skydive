<p align="center">
  <img src="assets/cover.svg" width="460" alt="Embodied Skydive">
</p>

<p align="center">
  <strong>Streaming robot control with DeepSeek</strong><br>
  <a href="README.md">简体中文</a>　·　English
</p>

**Embodied Skydive** connects DeepSeek to one or two simulated Panda arms. The arms can move while the model is still replying. Mid-task, you can redirect a grasped object with a spoken Mandarin instruction, or let the arm wait until a blocked destination clears.

<p align="center">
  <a href="reports/panda/voice-back-604.mp4"><img src="assets/panda/interrupt.gif" width="100%" alt="Front and wrist views of the arm picking up a red cube, pausing, retrieving an earlier frame and returning the cube"></a>
  <br>
  <strong>“Stack the red cube on the green one.”　→　“Put it back where it was.”</strong>
  <br>
  <sub>Front and wrist cameras with a timeline from the event log. Click the sped-up preview for the original silent replay.</sub>
</p>

## How corrections work

1. **Start moving while the model is still replying.** DeepSeek streams skills such as approach, grasp and lift. As soon as a complete command passes validation, a local controller can begin tracking the target at 20 Hz.
2. **Pause at the sound of speech.** The gripper holds the cube and the system drops queued commands. Partial transcripts let the model prepare another action. Execution waits for the final instruction and a stationary arm.
3. **Find the original position.** The model selects a frame from before the grasp. The controller uses the position measured in that frame. In the demo above, the red cube landed **0.75 mm** from its starting point.

## Obstacles and two-arm tasks

<p align="center">
  <a href="reports/panda/601-clear-601.mp4"><img src="assets/panda/601-clear-601.gif" width="48%" alt="The arm resumes stacking after a blue obstacle moves away"></a>
  <a href="reports/panda/601-dual-601.mp4"><img src="assets/panda/601-dual-601.gif" width="48%" alt="Two Panda arms grasp opposite handles and lift a pot together"></a>
</p>

- **Left · Obstacle recovery**　The arm waits above a blocked destination. After three clear frames, the system replans the placement.
- **Right · Two-arm lift**　The model sends one sequence to both arms. The controller uses simulated handle positions to synchronize alignment, grasping and lifting. A stop command interrupts both arms.

## Run your first example

On Linux x86_64 with NVIDIA EGL, install both Python 3.12 and 3.10. This example automatically triggers a change of plan using local rules. No API key is required.

```bash
git clone https://github.com/zhuhsingyuu/embodied-skydive.git
cd embodied-skydive
PYTHON_BIN=python3.12 ./setup.sh
./benchmarks/arms/setup.sh
./run.sh panda --case return --seed 604 --record runs/return.mp4
```

Open `runs/return.mp4` after the episode finishes. To interrupt the arm yourself, run `./run.sh panda --interactive`, type `stop` and press Enter.

## Measured performance

The arm moved sooner with incremental execution in **53 of 72 matched pairs**. The median paired improvement was **97 ms**. Both modes completed all 72 tasks. In a separate set of 45 synthesized Mandarin interruptions, all nine stop commands succeeded. In heavy noise the arm sometimes held position and waited for clarification.

All demonstrations use simulation. Cameras run continuously on the host and the cloud model receives windows of still images. Speech recognition covers a limited set of Mandarin commands.

[Explore the experiments and reproduction steps (Chinese) →](docs/extended.md)
