# 实验路线

[简体中文首页](README.md)　·　[English overview](README.en.md)　·　[已完成的实验](docs/vision.md)　·　[运行指南](docs/guide.zh-CN.md)

**[Panda 集成评测](docs/panda.md)已完成首批 62 轮和后续 42 轮。** 云端技能流、单臂改口、遮挡恢复与双臂协同均有实测。下一步需要扩大不同遮挡时机的对照。

早期三轴夹爪的 72 对流式试验中，4 次逐条执行和 1 次整段执行没有在落点清空后完成搬运。保留旧试验，使用新种子测试重新观察是否能提高恢复率。

## 起点和证据

| 进度 | 已有证据 | 限制 |
| --- | --- | --- |
| 已收录 | [流式控制与语音打断](docs/streaming.md)完成 12 对模型实验、5 段语音回放和 4 轮遮挡恢复复测 | 单块、受限语音命令、短时视觉记忆。尚未实测麦克风 |
| 已收录 | [单块历史图闭环](reports/vision-action.csv) 23/24，[双块分拣](reports/sort-repeat.csv) 12/12 | 固定场景，历史图由程序选取 |
| 已收录 | [流式复测](docs/replication.md) 72 对，逐条组启动提前量中位数 68 ms | 逐条组通过 67/72，整段组 70/72 |
| 已收录 | [Panda 视觉堆叠](benchmarks/arms/README.md)三个条件各 50 轮 | 颜色、尺寸、相机和桌面固定，单次视觉定位 |
| 已收录 | [双臂抬锅](reports/replication/hold.csv)首批 100 轮，另用 50 个布局做 100 轮配对复测 | 依赖真实仿真把手坐标，这两批未接入云端规划 |
| 本地预实验 | LIBERO 的 130 个任务定义均完成重置、单步推进和双相机检查。推盘任务在 3 个初始状态中达到目标 2 次 | 130 项只验证接口。推盘使用随机重置和脚本执行 509 步，其中一个初始状态参与了调试 |

LIBERO 预实验尚未随本仓库发布。其他已收录的实验可以直接使用仓库脚本核验。

## 第一阶段 · 恢复策略和视觉堆叠

1. **临时遮挡。** 比较一次重规划和重新观察后再规划。随机化遮挡起始时刻与持续时间，分别记录提前松手、保守询问和恢复完成的比例。
2. **堆叠泛化。** 改变相机、光照和积木间距。遇到红块被挡住时，比较腕部补拍与停止询问。
3. **模型贡献。** 在已接入模型的 Panda 上配对比较本地规则与云端规划。分开报告固定技能顺序、模型选边和模型检索的效果。

## 第二阶段 · LIBERO 多任务评测

| 步骤 | 规模 | 产物 |
| --- | --- | --- |
| 接口验证 | 从空间关系、物体、目标、长程任务四组各选一项 | 核对官方初始状态、图像方向、动作尺度、成功判据和截断步数 |
| 小规模试跑 | 4 项 × 5 个初始状态 | 记录每回合请求量、等待时间、磁盘增量和失败类型 |
| 首批多任务评测 | 4 组 × 10 项 × 5 个初始状态，共 200 回合 | 分组成功率、逐任务表、异常记录、评测配置和代表性回放 |

小规模试跑后再估算整个批次的时间与费用。若使用开发样例调整策略，正式报告中单独列出开发集。对照其他结果前先核对任务版本、初始状态、试次、动作频率、步数上限与训练数据条件。

## 第三阶段 · 记忆、打断与恢复

- **自主检索。** 从包含无关画面的时间序列中选择事件。对比无历史、预先指定帧和模型自选帧，分别报告找对画面的比例与最终任务结果。
- **实时交互。** 已用墙钟分别测量首次运动、仿真停稳和改口后的接续时延。下一步在不同噪声条件和运动阶段使用真人语音，统计漏停、误停和误执行。
- **异常恢复。** 分别测试目标被占用、抓取滑落和动作格式异常。分别报告首次正确率、拦截次数、补救成功率和补救所需额外调用。

## 第四阶段 · 多机器人与真实设备

先将双臂抬锅扩展到不同把手位置和协同交接，记录双臂接触、同步误差与物体倾角。之后再分别评估人形操作、轮式移动和无人机导航。真实设备测试需要确认具体硬件、相机标定、工作空间、限速、急停和现场接管安排。

## 批量运行前

先做少量与目标批次分辨率、录像模式和回合长度一致的试跑。在仓库根目录运行下列命令。输入样本批次的路径，例如 `runs/` 下某次成组实验的目录。

```bash
python3 scripts/storage.py
read -rp 'Sample batch directory ' batch
python3 scripts/storage.py --sample "$batch" --episodes 200
./run.sh budget
```

[容量估算工具](scripts/storage.py) 只读取已经生成 `result.json` 的会话目录，按最大样本估算新增空间，不会删除文件。新下载的资产、并发写入和更长的录像可能需要更多空间。百炼账本只覆盖本工作目录。每批结束后核对用量、失败记录和可重放性，再整理临时下载与测试副本。

## English summary

The next milestone is a camera-driven Panda stack with an independent physics scorer. Compare the state-based controller and the visual policy on matched layouts, then evaluate on new layouts. The earlier Panda and dual-arm checks used simulator state. The 130 LIBERO checks covered reset, one step and both cameras. Those local pilots are separate from the published model results.

Start with one task from each of four LIBERO suites. Check the official initial states, step limits and success criteria, then run a 20-episode pilot before the planned 200-episode evaluation. Report results per task, including refusals, retries, latency and cost. Later work covers autonomous retrieval, mid-motion instructions, recovery and coordinated manipulation.
