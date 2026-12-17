<p align="center"><img src="assets/cover.svg" alt="Embodied Skydive" width="100%"></p>

<p align="center"><a href="README.md">简体中文</a>　·　<b>English</b>　 |　 <a href="#quick-start">Quick start</a>　·　<a href="reports/replication/stream.csv">Results</a>　·　<a href="CONTRIBUTING.md">Contributing</a>　·　<a href="LICENSE">Apache-2.0</a></p>

**“Wait. Put it back where it was.”** A robot is already moving. How quickly does it stop, which observation tells it where to return the cube, and what happens if the destination becomes blocked?

Embodied Skydive is a simulation project for interruptible manipulation. DeepSeek selects skills for a three-axis gripper. The Panda experiments isolate perception, grasp orientation and coordinated lifting using separate, scripted controllers.

| [Visual recall](reports/vision-return.mp4) | [RGB-D stacking](reports/arms/rgbd-320.mp4) | [Two-arm lift](reports/arms/lift_firm-401.mp4) |
| --- | --- | --- |
| ![Return](assets/return.gif) | ![Stack](assets/rgbd-320.gif) | ![Lift](assets/lift_firm-401.gif) |
| Redirect a grasp using an earlier frame | Select a grasp axis using the neighboring cube | Test whether a lift lasts half a second |

The previews are sped up. Follow the column headers for full videos.

## When does motion start?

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

Check all 494 new trials offline with Python 3.10+ and the standard library.

```bash
git clone https://github.com/zhuhsingyuu/embodied-skydive.git
cd embodied-skydive
python3 scripts/evidence.py
```

Run the local gripper on Linux x86_64 with Python 3.12 and EGL. Use `./setup.sh --bootstrap` for a project-local Python. In interactive mode, type `return`, `stop`, `A`, `B` or `C` and press Enter.

```bash
./setup.sh
./run.sh stream --case clear --out runs/clear.json
./run.sh stream --interactive
./run.sh test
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

[Arm protocol](benchmarks/arms/README.md) · [Earlier image swap test](reports/recall-action.csv) · [Two-object sorting](reports/sorting.mp4) · [Speech setup](docs/streaming.md) · [Attribution](docs/attribution.md)

<details>
<summary>Optional paid run with Alibaba Cloud Model Studio</summary>

The Beijing endpoint receives simulation images, state and task context. Replace the workspace placeholder before running these Bash commands.

```bash
export BAILIAN_BASE_URL='https://<workspace-id>.cn-beijing.maas.aliyuncs.com/compatible-mode/v1'
read -rsp 'DashScope API key ' DASHSCOPE_API_KEY && echo
DASHSCOPE_API_KEY="$DASHSCOPE_API_KEY" ./run.sh stream --backend bailian --case return --start B
unset DASHSCOPE_API_KEY
./run.sh budget
```

The local Bailian ledger reserves CNY 6 before each request against a cumulative CNY 200 cap. An incomplete usage report leaves the reservation in place. The ledger covers this checkout only. Changing directories to another clone or deleting the database resets local tracking. Provider invoices determine actual charges.

</details>
