<p align="center"><img src="assets/cover.svg" alt="Embodied Skydive" width="100%"></p>

<p align="center"><a href="README.md">简体中文</a>　·　<b>English</b>　 |　 <a href="#quick-start">Quick start</a>　·　<a href="reports/panda/results.csv">Panda results</a>　·　<a href="LICENSE">Apache-2.0</a></p>

**“Wait. Put it back where it was.”** A robot is already moving. How quickly does it stop, which observation tells it where to return the cube, and what happens if the destination becomes blocked?

DeepSeek now selects skills for a seven-axis Panda and a pair of Panda arms in simulation. The controller executes validated commands while later tokens are still arriving. A new instruction cancels the old queue. The local servo checks the grasp and destination before release.

| [Spoken interruption](reports/panda/voice-back-604.mp4) | [Obstruction recovery](reports/panda/601-clear-601.mp4) | [Coordinated lift](reports/panda/601-dual-601.mp4) |
| --- | --- | --- |
| ![Return](assets/panda/voice-back-604.gif) | ![Clearance](assets/panda/601-clear-601.gif) | ![Lift](assets/panda/601-dual-601.gif) |
| Select an earlier frame and return the cube within 0.75 mm of its origin | Pause, verify three clear frames, then replan | Align, clamp and raise both handles |

Previews are sped up. Full two-view recordings are silent. Speech trials used synthesized Mandarin. Dual-arm geometry uses simulated handle coordinates.

## Integrated Panda results

The first batch passed **59 of 62 trials**. Of 58 incremental trials, 57 dispatched a skill and 50 started moving before the reply ended. Median time to first motion was 716 ms. Six voice trials measured a median 385 ms from detected sound to a settled arm. Four additional wait-for-completion trials are included in the 62.

All three initial failures involved choosing the wrong table side. With independent RGB-D checks, the controller passed 11/12 on those layouts and 12/12 on fresh ones. The [104 trial rows](reports/panda/results.csv) separate the initial batch from the follow-ups. See the [protocol and limitations](docs/panda.md).

## Earlier three-axis gripper comparison

[72 new matched pairs](reports/replication/stream.csv) covered six tasks and twelve seeds. Both conditions used DeepSeek V4.1 Flash 1214 with SSE. One dispatched each validated command as soon as it was complete. The other waited for the entire reply.

| Measure | Incremental | Wait for completion |
| --- | ---: | ---: |
| Moving before reply ended | 71/72 | 0/72 |
| First motion, median | 604 ms | 689 ms |
| First motion, p95 | 967 ms | 943 ms |
| Completed after temporary obstruction | 8/12 | 11/12 |
| All tasks passed | 67/72 | 70/72 |

![72 matched time differences](assets/latency.svg)

Incremental dispatch started earlier in **49 pairs**, with a median paired reduction of **68 ms**. The seed-cluster bootstrap interval was 26–118 ms. Execution order affected the estimate. A lower median did not carry over to the slowest trials or overall task completion. See the [seven failures and protocol](docs/replication.md) and [event traces](reports/replication/events.json.gz).

Local vision runs on every frame at about 14.6 Hz. Remote monitoring uses rolling image windows and returned about 0.82 valid replies per second. The model can request a prior frame from a bounded visual index. [Five synthetic Mandarin replays](reports/stream-speech.csv) tested interruption and speculative planning. Hardware, live microphone latency and unrestricted speech remain untested.

## Quick start

Check 104 integrated Panda trials and 494 earlier trials offline with Python 3.10+ and the standard library.

```bash
git clone https://github.com/zhuhsingyuu/embodied-skydive.git
cd embodied-skydive
python3 scripts/panda_report.py
python3 scripts/evidence.py
```

Run the local gripper on Linux x86_64 with Python 3.12 and EGL. Use `./setup.sh --bootstrap` for a project-local Python. In interactive mode, type `return`, `stop`, `A`, `B` or `C` and press Enter.

```bash
./setup.sh
./run.sh stream --case clear --out runs/clear.json
./run.sh stream --interactive
./run.sh test
```

## Run a Panda episode

Install the main environment above and Python 3.10 for the servo. Use NVIDIA EGL. Defaults are local and offline after installation. Add `--backend bailian` for paid inference after configuring the environment variables below.

```bash
./benchmarks/arms/setup.sh
./run.sh panda --case return --out runs/panda.json --record runs/panda.mp4
./run.sh panda --case clear
./run.sh panda --case dual
```

## Independent arm benchmarks

Use a separate Python 3.10 environment and NVIDIA EGL. The RGB-D controller estimates both cube poses from a single calibrated image pair before motion. It assumes known sizes, colors and table height. The dual-arm controller reads simulated handle positions.

```bash
./benchmarks/arms/setup.sh
./benchmarks/arms/run.sh --seed 320 --modes fixed rgbd --record --out runs/stack
./benchmarks/arms/run.sh --seed 401 --modes lift lift_firm --record --out runs/lift
```

- **Stacking** succeeded on 50/50 layouts with neighbor-aware grasping and 49/50 using the default cube axis. See the [failure](reports/arms/fixed-320.mp4) and [success](reports/arms/rgbd-320.mp4) for the same starting layout.
- **Lifting** passed the final-frame test on all 50 fresh layouts with both controllers. Requiring ten consecutive successful samples at 20 Hz changed the counts to 2/50 and 50/50. Only the normalized translation limit during the final hold changed, from 0.20 to 0.40. [Inspect each sample](reports/replication/hold.csv).

[Arm protocol](benchmarks/arms/README.md) · [Earlier image swap test](reports/recall-action.csv) · [Two-object sorting](reports/sorting.mp4) · [Speech setup](docs/streaming.md)

<details>
<summary>Optional paid run with Alibaba Cloud Model Studio</summary>

The Beijing endpoint receives simulation images, state and task context. Replace the workspace placeholder before running these Bash commands.

```bash
export BAILIAN_BASE_URL='https://<workspace-id>.cn-beijing.maas.aliyuncs.com/compatible-mode/v1'
read -rsp 'DashScope API key ' DASHSCOPE_API_KEY && echo
DASHSCOPE_API_KEY="$DASHSCOPE_API_KEY" ./run.sh panda --backend bailian --case return
unset DASHSCOPE_API_KEY
./run.sh budget
```

The local Bailian ledger reserves CNY 6 before each request against a cumulative CNY 200 cap. An incomplete usage report leaves the reservation in place. The ledger covers this checkout only. Changing directories to another clone or deleting the database resets local tracking. Provider invoices determine actual charges.

</details>
