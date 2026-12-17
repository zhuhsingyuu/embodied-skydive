<p align="center"><img src="assets/cover.svg" width="100%" alt="Embodied Skydive · Redirect a grasp in motion using visual history"></p>
<p align="center"><a href="README.md">简体中文</a>　／　<a href="#quick-start">Quick start</a>　／　<a href="reports/bailian.csv">Model runs</a>　／　<a href="reports/paired.csv">Offline checks</a>　／　<a href="ROADMAP.md#english-summary">Roadmap</a></p>

## “Wait. Put it back where it was.”

The gripper is carrying a red block toward C when the instruction changes. Can it return the block to its original pad? What happens if a book is now in the way?

| [Clear destination](reports/vision-return.mp4) | [Occupied destination](reports/vision-blocked.mp4) |
| --- | --- |
| ![The gripper redirects the cube to B](assets/return.gif) | ![The gripper waits while a blue book covers B](assets/blocked.gif) |
| The controller releases the block 1.09 mm from the center of B. | The model asks for clarification while the gripper holds the block. |

Both clips show DeepSeek V4.1 Flash in simulation with start B and seed 7. Previews skip setup and show the oblique camera at about 1.5× speed. Follow the links for both views at simulation speed.

[![Two cubes placed on opposite pads](assets/sorting.gif)](reports/sorting.mp4)

**[Two-object sorting](reports/sorting.mp4)** · Given a single pair of views, the model identifies the cube on the left and plans the order and destinations for both blocks.

## Moving while the model is still generating

In [12 matched pairs](reports/stream-paired.csv), the streaming controller started moving before the reply ended in all 12 trials. It started earlier in 9 pairs, with a median paired reduction of 82 ms. Median time to first motion was 618 ms. Two trials in the wait-for-completion group failed. This sample is too small to infer a reliability difference.

Run `./run.sh stream --case clear` for a temporary obstruction, or `./run.sh stream --matrix 2 --out runs/paired-local` for the offline comparison. Local inference processes every camera frame. Cloud monitoring uses recurring multi-image requests. A bounded visual index lets the model request an earlier frame by ID. [Five synthetic Mandarin replays](reports/stream-speech.csv) tested interruption, speculative planning and redirection. Physical hardware and live microphone latency remain untested. See the [streaming guide](docs/streaming.md).

## How the original baseline works

The runtime receives camera frames, the current instruction and structured observations. It cancels the current movement when a new instruction arrives. For a return request, the program selects a recorded frame by event and uses color detection at calibrated pads to identify the origin. The default mode includes both the retrieved image and the origin field. The image-only condition removes that field from the model input. The executor independently checks any proposed destination.

The policy selects one of `pick`, `place`, `ask` or `done`. A Cartesian parallel gripper moves simulated blocks through contact and friction. The controller checks occupancy and grasp state before release. A separate scorer checks the final pose, velocity and jaw opening. The model receives snapshots at decisions and reviews. The simulator keeps running between calls.

## Image-only recall and sorting

| Test | Outcome | Scope |
| --- | --- | --- |
| [Swap only the history image](reports/recall-action.csv) | 6/6 paired contexts | Swapping A for B changed the proposed target. No physical execution. |
| [Image-only closed loop](reports/vision-action.csv) | 23/24 | Six successful returns, 17 correct clarification requests and one unsafe proposal rejected. |
| [Two-object sorting](reports/sort-repeat.csv) | 12/12 | Both colors on the correct pads in the required order. |
| [Injected refusal](reports/refusal.csv) | 6/6 | The script injects an invalid placement. Only the clarification uses the model. |

The program selects the historical frame by event. The system still provides current occupancy information and checks each placement before execution. [All rounds and caveats](docs/vision.md) · [Roadmap](ROADMAP.md) · [Model integration](docs/deepseek.md)

## Earlier baseline

Across two starts, three position seeds and six conditions, the model completed **17 of 18 placement tasks** and **15 of 18 hold-and-ask tasks**. The executor [rejected an occupied destination](reports/rejected.mp4) once. Three post-grasp reviews failed validation. All four count as failures. The deterministic offline policy passed all 36 software checks.

This small experiment uses a single object, fixed pads, scripted interruptions and explicit state fields. It does not establish independent visual recall or real-world safety.

## Quick start

Use Linux x86_64 with Python 3.12 and working EGL. Recording uses DejaVu Sans. Setup downloads dependencies. The following runs use local rules and require no API key.

```bash
git clone https://github.com/zhuhsingyuu/embodied-skydive.git
cd embodied-skydive
./setup.sh
./run.sh --scenario return --start B --seed 7 --record
./run.sh sort --layout cross --record
./run.sh test
./run.sh paired
```

Use `./setup.sh --bootstrap` for a project-local Python on Linux x86_64. For a manual interruption, run `./run.sh --scenario transfer --interactive` and type `return` while carrying the block. Replays and scores are saved under `runs/`.

<details>
<summary>Optional paid run with Alibaba Cloud Model Studio</summary>

The Beijing endpoint receives simulation images, state and task context. Replace the workspace placeholder before running these Bash commands.

```bash
export BAILIAN_BASE_URL='https://<workspace-id>.cn-beijing.maas.aliyuncs.com/compatible-mode/v1'
read -rsp 'DashScope API key ' DASHSCOPE_API_KEY && echo
DASHSCOPE_API_KEY="$DASHSCOPE_API_KEY" ./run.sh --backend bailian --scenario return --start B --max-requests 8 --record
unset DASHSCOPE_API_KEY
./run.sh budget
```

The local Bailian ledger reserves CNY 6 before each request against a cumulative CNY 200 cap. An incomplete usage report leaves the reservation in place. The ledger covers this checkout only. Changing directories to another clone or deleting the database resets local tracking. Provider invoices determine actual charges.

</details>
