<p align="center">
  <img src="assets/cover.svg" width="460" alt="Embodied Skydive">
</p>

<p align="center">
  <strong>Streaming robot control with DeepSeek</strong><br>
  <a href="README.md">简体中文</a>　·　English
  <br><br>
  <a href="reports/demo/Embodied-Skydive-Voice-33s.mp4"><strong>▶ 33s voice interaction at original speed</strong></a>　·　<a href="reports/demo/Embodied-Skydive-60s.mp4"><strong>▶ Watch the 60-second demo · Mandarin narration and captions</strong></a>
</p>

**Embodied Skydive** connects DeepSeek to one or two simulated Panda arms. The arms can move while the model is still replying. Mid-task, you can redirect a grasped object with a spoken Mandarin instruction, or let the arm wait until a blocked destination clears. A resident mode checks each placement, repairs mistakes and remembers verified goals across tasks.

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

## One workbench, several tasks

> “Move the red cube left. That's where we repair defective parts.”
>
> “Move it to the right to wait for packing and shipment.”
>
> *The service restarts with a fresh workbench.*
>
> “Take it back to where broken things get fixed.”

That last instruction contains no direction or tag. DeepSeek chose the first verified task and used its photo alongside the new view. The arm delivered the cube to the left. On a subsequent request for the shipping area, a test fixture sent the first placement to the wrong side. The model saw the result and directed a second grasp to reach the right side.

<p align="center">
  <img src="assets/panda/repair.gif" width="80%" alt="The red cube is placed on the wrong side, then picked up from the right and carried back to the requested left pad.">
  <br>
  <strong>Left requested　→　Right observed　→　Regrasp　→　Left verified</strong><br>
  <sub>A separate local simulation at increased speed, correcting in the opposite direction. A test fixture changes the first destination. The arm physically carries and releases the cube on both attempts.</sub>
</p>

| Stage | Decision | Check |
| --- | --- | --- |
| Recall | DeepSeek retrieves a verified episode by meaning and checks its choice. Explicit tags also work | Locate the object again before reaching |
| Stream | DeepSeek sends one skill per line | Validate order, grip and release conditions. Invalidate pending actions on stop |
| Review | The model receives before and after images, RGB-D observations and gripper state | Acceptance requires agreement between model, camera and independent simulator scoring |
| Correct | Allow one observation retry and up to two safe regrasp attempts | Stop on repeated errors at the same location or persistent loss of vision |

The resident process takes one command at a time. It keeps the same workbench between tasks and suspends simulation and model calls while idle. Task records and verified photos survive a restart. The physical simulation starts fresh. Resident mode uses a single arm and terminal commands for left, right and stack. The interactive `panda` entry point handles speech and two-arm demonstrations.

## Run the project

### First run

On Linux x86_64 with NVIDIA EGL, install both Python 3.12 and 3.10. This example automatically triggers a change of plan using local rules. No API key is required.

```bash
git clone https://github.com/zhuhsingyuu/embodied-skydive.git
cd embodied-skydive
PYTHON_BIN=python3.12 ./setup.sh
./benchmarks/arms/setup.sh
./run.sh panda --case return --seed 604 --record runs/return.mp4
```

Open `runs/return.mp4` after the episode finishes. To interrupt the arm yourself, run `./run.sh panda --interactive`, type `stop` and press Enter.

### Keep a workbench alive

Start the service in terminal A. The default backend uses local rules. With `--fast`, the simulation advances as quickly as the host permits.

```bash
./run.sh resident serve --fast
```

From the same project directory in terminal B, run these in order.

```bash
./run.sh resident run left --seed 2101 --save home
./run.sh resident run opposite --from home
./run.sh resident run repeat --from home
./run.sh resident history
./run.sh resident shutdown
```

The second task's `reference` should match the first task's `id`. The third task recalls `home` again and returns the cube to the left. To test persistence, restart the service and run `./run.sh resident run repeat --from home --seed 2102`.

[Reproduce the repair, use DeepSeek and supervise the process (Chinese) →](docs/resident.md)

### Recall a goal in natural language

Once cloud access is configured, start `./run.sh resident serve --backend bailian` in terminal A. These examples in terminal B use paid requests. The first two move the arm. The third selects a goal without acting.

```bash
./run.sh resident run language --text "Move the red cube left for the repair workshop." --seed 2101
./run.sh resident run language --text "Place it on the right for packing and shipping."
./run.sh resident run language --text "Take it back to where things get fixed." --preview
```

Check `reference` and `goal`. Removing `--preview` runs a new interpretation and executes the result. An unresolved reference returns `ask` before any motion.

## What the experiments show

| Question | Evidence | Scope |
| --- | --- | --- |
| Does streaming start motion sooner? | Earlier in 53 of 72 pairs. Median paired advantage **97 ms** | Time to first motion. Both modes completed 72 tasks |
| Can speech interrupt a task? | All 9 stop commands worked among 45 synthetic Mandarin interruptions | Limited vocabulary. Heavy noise can require clarification |
| Can the arm keep using earlier results? | **64/64** tasks on one workbench, including 10 corrections in 7.7 minutes | Accelerated local control with bounded history |
| Does the model notice incorrect placements? | **6/6** tasks passed on retest, including **3/3** corrections | Controlled errors with images and calibrated observations |
| Can it retrieve a goal by meaning? | **9/10** after restart and **13/14** with 128 synthetic records | Each test had one unnecessary clarification and no wrong target selections |
| Can it recover from multiple failures? | One stack task recovered from a missing frame and two wrong placements | Controlled errors. One rescan and two new grasps |
| How well does this transfer? | **83/200** trials reached the LIBERO success condition using a skill menu | State-assisted, 40 tasks and 5 initial states per task. Longer sequences remain difficult |

These are simulation experiments. Cameras run continuously during motion. The cloud model receives windows of still images per request. The reports include failed pilots so you can inspect where the controller stopped.

[Semantic retrieval, recovery and endurance](docs/semantic.md)　·　[Resident traces](docs/resident.md)　·　[Latency, speech, manipulation and multitask results](docs/extended.md)
