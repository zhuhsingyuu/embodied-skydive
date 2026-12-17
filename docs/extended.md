# 从语音打断到多任务操作

[返回项目](../README.md)　·　[原始 104 轮 Panda 实验](panda.md)　·　[本批事件与结果](../reports/extended/episodes.json.gz)

本批共 789 条仿真记录，含配对对照、同一布局上的不同模型指令格式和语音复测。各组任务、控制方式和验收条件不同，分别报告结果。没有使用真人录音、麦克风或实体机器人。

## 合成普通话会改变机械臂的动作吗？

用 Piper 合成“停止”“放回去”“往左放”和两种长短不同的“往右放”。在同一个 Panda 搬运场景中播放 WAV，由 Vosk 识别。本地规则负责规划。每行 5 句分别在安静环境和两种白噪声下播放。表中数字为指令达成次数。

| [语音打断 45 轮](../reports/extended/speech.csv) | 安静 | 20 dB | 5 dB |
| --- | ---: | ---: | ---: |
| 固定音量阈值 | 5/5 | 3/5 | 1/5 |
| 句末按环境噪声调整阈值，同一批音频 | 5/5 | 5/5 | 2/5 |
| 新的 5 句，调整阈值并更换噪声种子 | 4/5 | 4/5 | 3/5 |

固定阈值下，20 dB 的“放回去”和长句都已正确识别，尾部噪声再次触发了暂停。现在保留第一句话的起始阈值，在检测到句末时，用最近 15 个 20 ms 音频块的均方根中位数乘 1.6 更新阈值，原始阈值作为下限。识别器返回文字依然能触发暂停。首句起始噪声仍可能误触发。信噪比按去掉末尾一秒静音后的整句功率设定，噪声覆盖完整回放。

9 次停止指令都通过。另有 13 次停在请求澄清状态，仍检测到夹持，均计为失败。新句和原句使用同一合成音色，样本少，不能预测真人识别率。第二次实验逐条校验了 WAV 的 SHA-256。合成库重新生成的音频可能有细微差异。

## 流式启动带来多大收益？

[72 对 Panda 实验](../reports/extended/panda_pairs.csv)使用同一 DeepSeek 模型，种子 1001–1012，涵盖堆叠、放回、临时遮挡、落点移动、选边、双臂抬升。每个布局跑两次，交替安排哪种模式先执行。两组都接收 SSE，区别在于何时把首条合法技能交给控制器。双臂在这组对照中使用把手真值。

| 指标 | 逐条下发 | 等待回复完整 |
| --- | ---: | ---: |
| 任务通过 | 72/72 | 72/72 |
| 回复结束前下发首条技能 | 64/72 | 0/72 |
| 回复结束前已经运动 | 60/72 | 0/72 |
| 首次运动中位延迟 | 719 ms | 820 ms |

按布局逐对比较，53 对更早运动，配对提前量中位数 **97 ms**。延迟从任务事件算到末端速度首次超过 5 mm/s。六条并行实验队列分别处理六个场景。含网络及并发影响，未证明整段任务更快。

## LIBERO 多任务测试

同样的 40 个任务，各使用官方文件中的初始状态 0–4。每种协议 200 次任务尝试。每次给 DeepSeek 一个 384 像素见方的初始画面、自然语言目标和带名字与坐标的物体及区域清单。一次请求生成最多四个技能，本地控制器用物体位置和几何信息执行。模型不读取 BDDL 目标谓词。两个协议都使用仿真状态辅助，并且先完成计划再执行。结果无法直接与端到端视觉策略排名比较。

| [逐任务计划与结果](../reports/extended/libero.csv) | 输出物体名和动作 | 从场景动作表选编号 |
| --- | ---: | ---: |
| Spatial，空间关系 | 17/50 | 26/50 |
| Object，物体操作 | 11/50 | 20/50 |
| Goal，目标变化 | 14/50 | 20/50 |
| LIBERO-10，长程任务 | 12/50 | 17/50 |
| 至少一次满足官方成功条件 | 54/200 | 83/200 |
| 最后连续 10 步均满足 | 52/200 | 78/200 |

第一组有 77 个输出无法通过格式或清单校验，1 次没有计划，另有 2 个动作在执行前被拒绝。120 轮实际产生了动作。第二组是看到第一组问题后进行的复测，使用同一批布局，200 轮均产生动作。未通过的 117 次中，67 次至少一次测得物体提升不足 30 mm，其余 50 次未满足任务条件。动作表改变了可选范围和提示文本，无法将收益单独归因于输出长度。

每轮载入官方状态后先空走 10 步，最多再执行 550 步。以 20 Hz 调用控制器，每步检查 `check_success()`，首次命中后最多再推进 10 步。落在动作序列末尾的命中可能不足完整观察窗口。记录中的编号是每一组内按文件名排序后依次编排，具体任务以文件名和初始状态摘要为准。

[成功录像 · 汤罐放入篮子](../reports/extended/libero-10-0.mp4)　·　[失败录像 · 第二个物品没有提起](../reports/extended/libero-34-0.mp4)

## RGB-D 分拣与双臂抬升

[80 轮相机定位实验](../reports/extended/manipulation.csv)使用种子 1600–1639 和本地动作控制。单臂和双臂都依赖已标定的相机、已知颜色尺寸和机器人本体状态。仿真物体真值只参与评分。

- [单臂分拣](../reports/extended/sort.mp4)通过 40/40。交替切换抓取顺序和左右目标，每次抓取前重新定位。两块均需抬高超过 70 mm，最后 10 步都要在各自目标 20 mm 内。
- [双臂抬锅](../reports/extended/handles.mp4)通过 40/40。仅从起始俯视 RGB-D 图定位两个把手，最大定位误差 3.48 mm。末尾 10 步须连续满足抬升条件。流式入口也可用 `--visual-handles` 启用，原有双臂默认模式仍使用仿真把手坐标。

## 人形、轮式和飞行仿真

[60 对目标切换实验](../reports/extended/retarget.csv)由本地脚本给出数值目标。比较接收新目标和坚持原目标时，能否到达新目标。每项 20 个种子，起点、目标和切换时间配对。这里单独检验物理控制器，尚未接入语音或 DeepSeek。

| 任务 | 更新目标 | 坚持原目标 | 判据 |
| --- | ---: | ---: | --- |
| 固定躯干的人形模型变更手部目标 | 20/20 | 0/20 | 末半秒手部误差小于 35 mm |
| 差速小车绕柱改道 | 19/20 | 0/20 | 未碰柱，末半秒平面误差小于 10 cm |
| 四旋翼绕柱改道 | 20/20 | 0/20 | 未碰柱，高度不低于 22 cm，末半秒空间误差小于 10 cm |

小车在种子 1806 碰柱。四旋翼开发阶段直接转向会撞柱，增加侧向净空后用新种子 1800–1819 测试。控制器能读取仿真姿态，已知柱子位置。人形任务只测固定躯干的手臂，不覆盖行走或全身平衡。所有实验均限仿真。

## 复现

**只查数据**　Python 3.10 以上，无需安装第三方库或调用模型。脚本检查配对、事件时间、任务与初始状态摘要、输入音频配对和 CSV 一致性。物理成功判定来自原始日志。只靠这些摘要无法重建像素和接触过程。

```bash
python3 scripts/extended_report.py
python3 scripts/extended_report.py --export-plans runs/cached
```

**用合成语音打断 Panda**　按[首页](../README.md)准备主环境和 Panda，再安装本地中文识别与语音合成。模型包和音频均不随仓库分发。视频示例按仿真时钟在触发点加入原始 WAV。

```bash
./scripts/setup-speech.sh
.venv/bin/python -m pip install --target .deps/live/tts piper-tts==1.3.0
export PYTHONPATH="$PWD/.deps/up/src:$PWD"
PYTHONPATH=.deps/live/tts .venv/bin/python scripts/speech_fixtures.py
PYTHONPATH=.deps/live/tts .venv/bin/python scripts/speech_fixtures.py --extra
.venv/bin/python scripts/voice_replay.py .deps/live/fixtures/back.wav runs/demo.mp4
.venv/bin/python scripts/panda_noise.py runs/new/noise --fixed-threshold
.venv/bin/python scripts/panda_noise.py runs/new/adaptive
.venv/bin/python scripts/panda_noise.py runs/new/extra --fixtures .deps/live/extra --noise-seed 1900
./run.sh panda --case dual --visual-handles
.deps/arms/bin/python benchmarks/arms/visual_trials.py sort runs/new/manipulation
.deps/arms/bin/python benchmarks/arms/visual_trials.py handles runs/new/manipulation
```

**重放跨任务计划**　扩展环境使用 Python 3.10、Linux x86_64 和 NVIDIA EGL。LIBERO 固定在 [8f1084e](https://github.com/Lifelong-Robot-Learning/LIBERO/tree/8f1084e3132a39270c3a13ebe37270a43ece2a01)。本次核验了上游 `libero/libero` 目录内的 1,026 个文件。以下重放使用已导出的模型指令，不会调用 API。

```bash
./benchmarks/extended/setup.sh
./benchmarks/extended/run.sh replay runs/cached/plans runs/new/suites
./benchmarks/extended/run.sh replay runs/cached/menu runs/new/suites-b
./benchmarks/extended/run.sh motion runs/new/dynamics
```

**重新调用云端模型**　以下步骤需要[配置百炼](guide.zh-CN.md)，会发送仿真图像和任务数据，按量计费。本批速度评测共 913 次请求，LIBERO 两种协议各 200 次。请为输出指定新目录，避免复用已有结果。主环境需要上文的 PYTHONPATH。

```bash
./benchmarks/extended/run.sh scenes runs/new/scenes
DASHSCOPE_API_KEY="$DASHSCOPE_API_KEY" .venv/bin/python scripts/libero_plans.py runs/new/scenes runs/live/plans
DASHSCOPE_API_KEY="$DASHSCOPE_API_KEY" .venv/bin/python scripts/libero_plans.py runs/new/scenes runs/live/menu --menu
DASHSCOPE_API_KEY="$DASHSCOPE_API_KEY" .venv/bin/python scripts/panda_pairs.py --backend bailian --out runs/new/pairs
unset DASHSCOPE_API_KEY
```

要评估新生成的指令，把上面的 `runs/cached` 换成 `runs/live`，并为重放结果指定新路径。默认速度评测串行运行所有配对，本次并行用六个进程分别设置 `--lanes 6 --lane 0` 到 `--lanes 6 --lane 5`。八组数据齐全后，运行 `python3 scripts/extended_report.py --collect runs/new --data runs/new-report`。
