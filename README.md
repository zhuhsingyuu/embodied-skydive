<p align="center">
  <img src="assets/cover.svg" alt="Embodied Skydive" width="100%">
</p>

<p align="center">
  <b>简体中文</b>　·　<a href="README.en.md">English</a>　　|　　<a href="#快速开始">快速开始</a>　·　<a href="docs/panda.md">Panda 实验</a>　·　<a href="docs/panda.md#语音与打断">语音交互</a>　·　<a href="reports/panda/results.csv">逐轮数据</a>　·　<a href="LICENSE">Apache-2.0</a>
</p>

**机器人已经抓起积木，你突然说“等一下，放回去”。** 它多久能停稳，靠哪张画面找到原位？如果落点突然被占用，它会怎么做？

**DeepSeek 已接入七自由度 Panda 和双臂仿真。** 模型读取画面并逐行给出技能，本地控制器在执行过程中持续观察落点。改口会取消旧指令，夹爪先保持抓取，再依据新目标和历史画面继续。

<table>
<tr>
<td width="33%"><a href="reports/panda/voice-back-604.mp4"><img src="assets/panda/voice-back-604.gif" width="100%" alt="语音改口后夹爪把红块放回原位"></a></td>
<td width="33%"><a href="reports/panda/601-clear-601.mp4"><img src="assets/panda/601-clear-601.gif" width="100%" alt="蓝色遮挡出现，移除后恢复堆叠"></a></td>
<td width="33%"><a href="reports/panda/601-dual-601.mp4"><img src="assets/panda/601-dual-601.gif" width="100%" alt="两只机械臂协同抬锅"></a></td>
</tr>
<tr>
<td valign="top"><b>01　语音改口</b><br>“请放回原来的位置。”模型选取历史帧，红块回到距原位 0.75 mm 处。</td>
<td valign="top"><b>02　遮挡恢复</b><br>蓝色障碍挡住绿块。夹爪暂停，确认连续三帧无遮挡后重新规划。</td>
<td valign="top"><b>03　双臂抬锅</b><br>模型下达对齐、夹紧、抬升指令。控制器根据仿真把手坐标同步两臂。</td>
</tr>
</table>

<sub>点击动图查看双视角无声录屏。预览经过加速。语音来自中文合成音频，所有动作均在仿真中完成。</sub>

## Panda 实测

首批 **62 轮通过 59 轮**。58 轮逐条执行中，57 轮在回复结束前下发了技能，50 轮在回复结束前已经运动。另有 4 轮等待完整回复的对照。初次运动中位数为 716 ms（逐条组）。六次语音打断从检测到声音到停稳的中位数为 385 ms。

三次失败都出现在看图选边。新增 RGB-D 方向核验后，原布局通过 11/12，新布局通过 12/12。复测保留了原始失败记录。详见[完整实验与失败分析](docs/panda.md)和[逐轮结果](reports/panda/results.csv)。

## 早期三轴夹爪的速度对照

在 72 对新实验中，流式执行有 **49 对更早开始运动**，配对中位数提前 **68 ms**。临时遮挡消失后，流式组有 4 次没有恢复搬运。首次启动更快，整轮通过数却更低。

| 同一模型、场景和种子 | 逐条执行 | 等完整回复 |
| --- | ---: | ---: |
| 回复结束前已开始运动 | **71/72** | 0/72 |
| 首次运动中位数 | **604 ms** | 689 ms |
| 首次运动 p95 | 967 ms | **943 ms** |
| 临时遮挡后完成搬运 | 8/12 | **11/12** |
| 全部任务通过 | 67/72 | **70/72** |

[![72 个配对结果，每个点代表一个场景和布局，零线右侧表示逐条执行启动更早](assets/latency.svg)](docs/replication.md)

[实验设计与七次失败](docs/replication.md)　·　[逐轮结果](reports/replication/stream.csv)　·　[事件日志](reports/replication/events.json.gz)　·　[首轮 12 对实验](docs/streaming.md)

## 快速开始

**只看数据**　Python 3.10 或更高版本即可。下面的命令核对 104 轮 Panda 集成实验与此前 494 轮实验的分组与配对，从事件重算首次运动时延，无需 GPU、模型密钥或第三方包。

```bash
git clone https://github.com/zhuhsingyuu/embodied-skydive.git
cd embodied-skydive
python3 scripts/panda_report.py
python3 scripts/evidence.py
```

**运行 Panda**　Linux x86_64、NVIDIA EGL，主环境使用 Python 3.12，机械臂另用 Python 3.10。默认本地运行，无需 API 密钥。

```bash
./setup.sh
./benchmarks/arms/setup.sh
./run.sh panda --case return --record runs/return.mp4 --out runs/return.json
./run.sh panda --case dual
```

**运行三轴夹爪**　使用 Linux x86_64、Python 3.12 和 EGL。默认走本地规则。尝试遮挡恢复，或在搬运过程中输入 `return`、`stop`、`A`、`B`、`C` 再回车。

```bash
./setup.sh
./run.sh stream --case clear --out runs/clear.json
./run.sh stream --interactive
./run.sh test
```

[Python 安装与渲染](docs/guide.zh-CN.md)　·　[接入百炼与费用限制](docs/guide.zh-CN.md#3预算与数据)　·　[独立安装 Panda](benchmarks/arms/README.md)

## 其他已完成的对照实验

| 已完成的实验 | 实现与证据 |
| --- | --- |
| 用户还没说完，能提前准备吗？ | [5 段中文语音回放](docs/streaming.md)中，2 段在最后一个超阈值音频块之前开始准备。早期三轴夹爪停稳中位数为 83 ms。 |
| 模型真的利用了历史图吗？ | [6 组换图对照](reports/recall-action.csv)均改变目的地。流式模式还可在最近 60 仿真秒内[自行选择候选帧](embodied/stream/brain.py)。 |
| 抓取角度如何影响堆叠？ | [50 个完全配对的布局](benchmarks/arms/README.md)中，邻块感知策略通过 50 次，默认轴向通过 49 次。 |
| 只看最后一帧会漏掉什么？ | [双臂独立复测](reports/replication/hold.csv)中，两个控制器末帧均达标 50 次。要求末尾连续半秒达标，结果分别为 2 次和 50 次。 |
| 两个物体怎么分拣？ | [双物块分拣视频](reports/sorting.mp4)与[12 轮结果](reports/sort-repeat.csv)。 |

**适用范围**　相机每帧运行本地占用分类器，云端视觉按滚动窗口更新，SSE 逐段返回文本。语音采用受限中文意图。未验证真人麦克风时延、开放环境或实体机械臂安全。
