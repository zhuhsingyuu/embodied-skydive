<p align="center"><img src="assets/cover.svg" width="100%" alt="Embodied MiniSkydive · Redirect a grasp in motion using visual history"></p>
<p align="center"><a href="README.md">简体中文</a>　／　<a href="#quick-start">Quick start</a>　／　<a href="reports/bailian.csv">Model runs</a>　／　<a href="reports/paired.csv">Offline checks</a>　／　<a href="docs/results.md">Lab notes in Chinese</a></p>

## “Wait. Put it back where it was.”

The gripper is carrying a red block toward C when the instruction changes. Can it return the block to its original pad? What happens if a book is now in the way?

| [Clear destination](reports/return.mp4) | [Occupied destination](reports/blocked.mp4) |
| --- | --- |
| ![The gripper redirects the cube to B](assets/return.gif) | ![The gripper waits while a blue book covers B](assets/blocked.gif) |
| The controller releases the block 1.09 mm from the center of B. | The model asks for clarification while the gripper holds the block. |

Both clips show DeepSeek V4.1 Flash in MuJoCo with start B and seed 7. Previews skip setup and show the oblique camera at about 1.5× speed. Follow the links for both views at simulation speed.

## How it works

A [MiniSkydive](https://github.com/MiG-NJU/MiniSkydive) runtime receives camera frames, the current instruction and structured observations. It cancels the current movement when a new instruction arrives. For a return request, the program selects a recorded frame by event and uses color detection at calibrated pads to identify the origin. The model sees the retrieved image and the origin field.

The policy selects one of `pick`, `place`, `ask` or `done`. A Cartesian parallel gripper moves by contact in MuJoCo. The controller checks occupancy and grasp state before release. A separate scorer checks the final pose, velocity and jaw opening. The model receives snapshots at decisions and reviews. The simulator keeps running between calls.

## Results

Across two starts, three position seeds and six conditions, the model completed **17 of 18 placement tasks** and **15 of 18 hold-and-ask tasks**. The executor [rejected an occupied destination](reports/rejected.mp4) once. Three post-grasp reviews failed validation. All four count as failures. The deterministic offline policy passed all 36 software checks.

This small experiment uses a single object, fixed pads, scripted interruptions and explicit state fields. It does not establish independent visual recall or real-world safety.

## Quick start

Use Linux x86_64 with Python 3.12 and working EGL. Recording uses DejaVu Sans. Setup downloads dependencies. The following runs use local rules and require no API key.

```bash
git clone https://github.com/zhuhsingyuu/embodied-miniskydive.git
cd embodied-miniskydive
./setup.sh
./run.sh --scenario return --start B --seed 7 --record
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

[OpenAI Skydive](https://openai.com/zh-Hans-CN/index/meet-skydive/) · [Pinned MiniSkydive runtime](https://github.com/MiG-NJU/MiniSkydive/tree/24587d43faf23d546231d3b5f1cf4940358043d8) · [Awesome Skydive Robotics](https://github.com/LambdaHumanoid/Awesome-skydive-robotics) · [MuJoCo](https://github.com/google-deepmind/mujoco)
