# DeepSeek 控制单臂与双臂 Panda

[首页](../README.md)　·　[104 轮结果](../reports/panda/results.csv)　·　[事件记录](../reports/panda/traces.json.gz)　·　[控制器独立评测](../benchmarks/arms/README.md)

> 本文记录首批 104 轮实验。后续的 [合成语音、速度对照与多任务操作](extended.md) 已单独发布。

把红块往绿块上放时，说一句“请放回原来的位置”。在[这轮实验](../reports/panda/voice-back-604.mp4)里，机械臂先保持夹持，模型从历史画面中选出第 0 帧。控制器把红块放回距起点 0.75 mm 处。视频是无声双视角录屏，语音时间来自本地识别日志。

## 谁做决定

| 能力 | 流式智能体 | Panda 控制器 | 集成后的行为 |
| --- | --- | --- | --- |
| 边生成边执行 | DeepSeek 通过 SSE 逐行输出技能 | 以 20 Hz 跟踪目标，检查阶段与夹爪开度 | 一条完整指令通过检查就可以启动，后续技能按顺序等待 |
| 动态视觉 | 读当前图，堆叠时定期看最近的画面 | 标定 RGB-D 跟踪绿块，丢失时尝试俯视或侧视 | [跟随位移](../reports/panda/601-shift-601.mp4)，遮挡时保持，连续三帧清空后[重新规划](../reports/panda/601-clear-601.mp4) |
| 语音改口 | 本地语音识别，按中间文本准备候选指令 | 检测到声音即请求保持，保留夹持 | 清除旧队列，忽略过期回复，等最终意图与停稳确认后执行 |
| 找回原位 | 在最近约 60 仿真秒的至多 9 张候选缩略图中选帧，读取原图 | 核对所选帧和当时的定位结果 | 丢弃已知离线帧，证据不足就暂停 |
| 双臂协同 | 给出对齐、夹紧、抬升的受限序列 | 按仿真把手坐标同步两臂 | [普通高度抬锅](../reports/panda/601-dual-601.mp4)、加高抬升或中途停止 |

[技能协议](../embodied/panda/policy.py)限定当前阶段可执行的动作。堆叠时只允许依次接近、抓取、提起和放置，模型不能下发关节力矩。选边与历史检索有多个合法答案，能单独检验模型的选择。[会话](../embodied/panda/session.py)异步接收回复，[仿真进程](../benchmarks/arms/worker.py)持续观察和执行。夹爪开度只能间接反映夹持。最终评分可以读取仿真真值。

首批逐条组本地相机中位数为 9.88 Hz。云端读取任务画面和滚动图片窗口，堆叠期间默认每两秒最多发起一次额外观察，可用 `--watch-hz 0` 关闭。接口没有原生连续视频输入。单臂依赖标定相机、已知桌面、颜色和物块尺寸。双臂还依赖仿真把手位置。所有结果限于仿真。

## 复现一轮

Linux x86_64、NVIDIA EGL、主环境 Python 3.12、机械臂环境 Python 3.10。安装后默认使用本地规则，可离线检查控制逻辑。输出文件应使用新路径。

```bash
./setup.sh
./benchmarks/arms/setup.sh
./run.sh panda --case return --seed 604 --record runs/back.mp4 --out runs/back.json
./run.sh panda --case clear
./run.sh panda --case dual_high
./run.sh panda --interactive
```

交互时输入 `stop`、`return`、`A`（左）、`B`（右）或 `C`（堆叠）并回车。双臂只接受停止。

要调用 `deepseek-v4.1-flash-1214`，先按[百炼配置与预算](guide.zh-CN.md)设置工作空间，在自己的终端通过隐藏输入读取密钥。以下命令会发送仿真画面和任务信息，按量付费。默认每轮上限 16 个请求，整份工作目录共用本地预算账本。

```bash
DASHSCOPE_API_KEY="$DASHSCOPE_API_KEY" ./run.sh panda --case shift --backend bailian --out runs/shift.json
unset DASHSCOPE_API_KEY
./run.sh budget
```

## 语音与打断

先安装中文识别器。使用自己的音频时可跳过合成步骤，提供 16 kHz 单声道 16 位 PCM WAV。也可用 `--mic` 接麦克风或 `--pcm` 读取标准输入。加 `--listen` 可等待语音启动单臂任务。识别使用受限中文指令，音频留在本地。

```bash
./scripts/setup-speech.sh
.venv/bin/python -m pip install --target .deps/live/tts piper-tts==1.3.0
PYTHONPATH=.deps/live/tts .venv/bin/python scripts/speech_fixtures.py
./run.sh panda --seed 604 --wav .deps/live/fixtures/back.wav --cue --expect return
./run.sh panda --case dual --seed 604 --wav .deps/live/fixtures/stop.wav --cue --expect stopped
```

上述回放默认使用本地策略。付费复测需加 `--backend bailian` 并传入密钥。`--cue` 将播放时机固定在搬运或双臂抬升阶段。6 轮云端实验用 5 条合成普通话语音，其中“停止”分别用于单臂和双臂。4 条非停止指令都复用了提前准备的候选。中间识别结果可能在说话结束后才出现，因此不能据此断言每次都在用户说完前完成准备。

| 从检测到声音开始 | 放回原位，种子 604 | 六轮中位数 |
| --- | ---: | ---: |
| 仿真进程确认保持指令 | 42 ms | 38 ms |
| 末端速度连续三个控制周期低于 10 mm/s | 382 ms | 385 ms |
| 向新目的地开始运动 | 3,737 ms | 停止指令无需恢复 |

停稳与完成改口是两个时间点。此处没有测量真人麦克风、网络音频或实体机器人的急停延迟。

## 首批 62 轮

| 条件 | 通过 | 说明 |
| --- | ---: | --- |
| 堆叠 | 8/8 | 4 组相同布局，逐条执行和等整段回复各 4 轮 |
| 改向、放回、停止 | 12/12 | 每项 4 轮 |
| 落点移动、持续遮挡、移除遮挡 | 12/12 | 每项 4 轮，持续遮挡时保持才算通过 |
| 双臂普通抬升、加高抬升、中途停止 | 12/12 | 每项 4 轮 |
| 看图放到绿块对侧 | 9/12 | 含 4 个为平衡左右而从旧实验挑选的布局 |
| 语音回放 | 6/6 | 同一种子 604，包含双臂停止 |

首批共 59/62。去掉 4 轮等待完整回复的对照，58 轮中有 57 轮在模型结束回复前发出首条技能，50 轮已开始运动。从任务事件到末端速度首次超过 5 mm/s 的中位数为 716 ms。只比较堆叠的四对布局，逐条执行和等待完整回复分别为 717 和 851 ms。样本量小，未证明所有任务都会提速。

## 后续 42 轮

每次只检验对应改动，保留原失败。以下含重复布局和针对失败的复测，不能把 104 轮合并当成同一版本的独立成功率。

| 改动 | 布局 | 通过 | 观察 |
| --- | --- | ---: | --- |
| 用 RGB-D 复核选边 | 原 12 个 | 11/12 | 607 方向不确定，暂停。[602 首次选错](../reports/panda/602-free-602.mp4)与[修正后](../reports/panda/602-recheck.mp4) |
| 同样的方向核验 | 701–712 | 12/12 | 检测到冲突时只允许模型重新选择一次 |
| 开头模拟相机离线，保留黑帧 | 801–804 | 3/4 | 803 选中了离线帧，控制器拒绝 |
| 过滤离线帧 | 801–804 | 4/4 | 在有效候选中选取原位 |
| 过滤离线帧，仅正面定位 | 811–814 | 2/4 | 811、814 定位过期，在检索前停止 |
| 增加俯视、侧视补拍 | 811、814 | 2/2 | [811 补拍后放回](../reports/panda/811-recheck.mp4) |
| 同样的补拍策略 | 821–824 | 4/4 | 新布局测试 |

## 核验和批量运行

仅核验已发布的 104 轮云端实验无需模型、密钥或 GPU。Python 3.10 以上运行 `python3 scripts/panda_report.py`，脚本检查任务表、事件顺序、延迟与 CSV 一致性。事件记录不含完整图片或云端原始回复。

要重新采集，准备好上述环境、语音样本和百炼变量。以下命令只运行一个付费分组。脚本遇到任务未通过会保留结果并返回非零状态，先检查原因再继续。网络、合成音频、模型采样与机器负载都会影响复测结果。

```bash
DASHSCOPE_API_KEY="$DASHSCOPE_API_KEY" python3 scripts/panda_suite.py --backend bailian --shard 601 --out runs/mybatch
```

按[实验清单](../scripts/panda_suite.py)依次替换分组名，写入同一个新目录。首批为 `601 602 603 604 visual balance voice`，其余为 `check-side new-side dark check-memory new-memory angle new-angle`。脚本会为早期条件关闭对应修正。全部完成后，用 `python3 scripts/panda_report.py --collect runs/mybatch --data runs/my-report` 生成独立报告。
