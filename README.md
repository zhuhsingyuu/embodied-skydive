<p align="center">
  <img src="assets/cover.svg" alt="Embodied Skydive" width="100%">
</p>

<p align="center">
  <b>简体中文</b>　·　<a href="README.en.md">English</a>　　|　　<a href="#快速开始">快速开始</a>　·　<a href="docs/replication.md">实验报告</a>　·　<a href="docs/streaming.md">语音交互</a>　·　<a href="benchmarks/arms/README.md">机械臂</a>　·　<a href="LICENSE">Apache-2.0</a>
</p>

**机器人已经抓起积木，你突然说“等一下，放回去”。** 它多久能停稳，靠哪张画面找到原位？如果落点突然被占用，它会怎么做？

Embodied Skydive 提供可打断的机器人仿真、流式控制器与配对评测。DeepSeek 在三轴夹爪任务中选择技能。七自由度 Panda 和双臂任务使用独立的控制器，分别检验视觉定位与抓取稳定性。

<table>
<tr>
<td width="33%"><a href="reports/vision-return.mp4"><img src="assets/return.gif" alt="夹爪改向，回到右侧原位" width="100%"></a></td>
<td width="33%"><a href="reports/arms/rgbd-320.mp4"><img src="assets/rgbd-320.gif" alt="Panda 将红块堆到绿块上" width="100%"></a></td>
<td width="33%"><a href="reports/arms/lift_firm-401.mp4"><img src="assets/lift_firm-401.gif" alt="两只 Panda 协同抬锅" width="100%"></a></td>
</tr>
<tr>
<td valign="top"><b>01　中途改口</b><br>DeepSeek 从历史图辨认原位，夹爪转向 B 区。<br><a href="docs/vision.md">查看历史图对照 ↗</a></td>
<td valign="top"><b>02　视觉堆叠</b><br>用 RGB-D 定位两块积木，依据邻块方向选择抓取角度。<br><a href="benchmarks/arms/README.md">同一布局的失败对照 ↗</a></td>
<td valign="top"><b>03　双臂协同</b><br>用仿真把手坐标同步抬锅，检查末尾半秒能否保持。<br><a href="reports/replication/hold.csv">逐步达标记录 ↗</a></td>
</tr>
</table>

<sub>点击动图查看双视角视频。预览经过加速，首例略去准备阶段。所有实验均为仿真。</sub>

## 先动起来，能快多少？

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

**只看数据**　Python 3.10 或更高版本即可。下面的命令核对全部 494 轮新增实验的分组与配对，从事件重算首次运动时延，无需 GPU、模型密钥或第三方包。

```bash
git clone https://github.com/zhuhsingyuu/embodied-skydive.git
cd embodied-skydive
python3 scripts/evidence.py
```

**运行夹爪**　使用 Linux x86_64、Python 3.12 和 EGL。默认走本地规则。尝试遮挡恢复，或在搬运过程中输入 `return`、`stop`、`A`、`B`、`C` 再回车。

```bash
./setup.sh
./run.sh stream --case clear --out runs/clear.json
./run.sh stream --interactive
./run.sh test
```

[Python 安装与渲染](docs/guide.zh-CN.md)　·　[接入百炼与费用限制](docs/deepseek.md)　·　[独立安装 Panda](benchmarks/arms/README.md)

## 还能做什么？

| 想验证的问题 | 实现与证据 |
| --- | --- |
| 用户还没说完，能提前准备吗？ | [5 段中文语音回放](docs/streaming.md)中，2 段在最后一个超阈值音频块之前开始准备。仿真停稳中位数为 83 ms。 |
| 模型真的利用了历史图吗？ | [6 组换图对照](reports/recall-action.csv)均改变目的地。流式模式还可在最近 60 仿真秒内[自行选择候选帧](embodied/stream/brain.py)。 |
| 抓取角度如何影响堆叠？ | [50 个完全配对的布局](benchmarks/arms/README.md)中，邻块感知策略通过 50 次，默认轴向通过 49 次。 |
| 只看最后一帧会漏掉什么？ | [双臂独立复测](reports/replication/hold.csv)中，两个控制器末帧均达标 50 次。要求末尾连续半秒达标，结果分别为 2 次和 50 次。 |
| 两个物体怎么分拣？ | [双物块分拣视频](reports/sorting.mp4)与[12 轮结果](reports/sort-repeat.csv)。 |

**适用范围**　相机每帧运行本地占用分类器，云端视觉按滚动窗口更新，SSE 逐段返回文本。语音采用受限中文意图。未验证真人麦克风时延、开放环境或实体机械臂安全。

[研究路线](ROADMAP.md)　·　[参与贡献](CONTRIBUTING.md)　·　[依赖与署名](docs/attribution.md)　·　[更新记录](CHANGELOG.md)
