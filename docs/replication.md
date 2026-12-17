# 逐条执行与完整回复的配对复测

[首页](../README.md) · [逐轮 CSV](../reports/replication/stream.csv) · [144 轮事件记录](../reports/replication/events.json.gz) · [统计代码](../scripts/evidence.py)

**主要发现**　逐条执行通常能更早启动。遇到临时遮挡时，提前启动未带来更高的完成率。此次使用 12 个新种子和此前修订过的遮挡恢复逻辑，[早期 12 对试验](streaming.md)保留为探索性实验，两批结果分开统计。

![逐对首次运动时间差](../assets/latency.svg)

每个点代表一对同任务、同种子的试验。横轴为等待完整回复的首次运动时延减去逐条执行的首次运动时延。右侧表示流式执行更早启动。纵向偏移仅为分开显示。每行右侧列出 12 对差值的中位数。

## 如何读结果

| 场景 | 逐条通过 | 收齐通过 | 提前量中位数 | 验收条件 |
| --- | ---: | ---: | ---: | --- |
| 搬运 | 12/12 | 12/12 | 27 ms | 稳定放至 C |
| 改向 | 12/12 | 12/12 | 39 ms | 搬运中途改到另一侧 |
| 停止 | 12/12 | 12/12 | 109 ms | 停止并保持夹持 |
| 持续遮挡 | 12/12 | 12/12 | 51 ms | 视觉检测占用并保持夹持 |
| 临时遮挡 | 8/12 | 11/12 | 159 ms | 移除后确认连续三帧清空、重新规划、落至 C |
| 放回原位 | 11/12 | 11/12 | 50 ms | 经过暂存后选择历史帧，稳定放回 A 或 B |

提前量只描述**初始任务到第一次运动**。改口或障碍出现时，初始运动已经发生。不能将临时遮挡行的 159 ms 解释成恢复加快了 159 ms。

- **启动**　逐条组 72 次都在首轮回复结束前下发了技能，其中 71 次已经检测到夹爪位移速度超过 5 mm/s。整段组分别为 0 次、0 次。首次运动时延中位数为 604 和 689 ms，p95 为 967 和 943 ms。
- **不确定性**　逐对差值中位数 68.02 ms。按种子整组有放回重采样 10,000 次，保留组内六个任务，百分位 95% 区间为 25.63 至 117.93 ms。只有 12 个种子，共享云端服务也可能造成相关性。区间仅描述本批样本。
- **顺序影响**　逐条组先跑的 36 对中，21 对启动更早，配对中位数提前 21.72 ms。整段组先跑的 36 对中，逐条组 28 对启动更早，中位数提前 118.85 ms。顺序与布局有关，不能将全部差异归因于流式解析。
- **频率**　两组本地视觉处理均约 14.57 Hz。有效云端监控回复中位数约 0.82 Hz。模型通过独立请求收取时间窗口，语音和连续视频没有直接送进同一条 SSE 连接。

## 七次失败

| 场景 | 模式和种子 | 最终状态 |
| --- | --- | --- |
| 临时遮挡 | 逐条 101、109、111，整段 109 | `ask`，重新规划后询问，未完成放置 |
| 临时遮挡 | 逐条 112 | `watch_hold`，监控要求暂停 |
| 放回原位 | 整段 105 | `rejected`，执行器记录了校验异常 |
| 放回原位 | 逐条 112 | `ask`，未完成放回 |

新版本已经排除清空前的画面，但依然出现询问。保守停止计入失败。日志没有保存模型的原始文本，无法据此确定单次拒绝的具体原因。

## 核验与复跑

```bash
python3 scripts/evidence.py
python3 scripts/latency_plot.py
```

第一条命令仅用 Python 标准库，检查种子、配对、模式、关键时间戳与双臂末尾的十个采样点。第二条重绘散点图。对执行器记录的成功判据进行一致性检查，无法从事件文件重建每个物体的物理轨迹。日志用 `种子-场景-模式` 索引。以下示例查看一次失败。

```bash
python3 - <<'PY'
import gzip, json
with gzip.open("reports/replication/events.json.gz", "rt") as f:
    trace = json.load(f)["101-clear-stream"]
for event in trace:
    if event["event"] in {"goal", "blocked", "clear", "request", "accepted", "finish"}:
        print(event)
PY
```

复测使用版本 [6da8d95](https://github.com/zhuhsingyuu/embodied-skydive/tree/6da8d955965be07213cf12145de2cc0eb6c1ddac) 的流式控制代码，模型为百炼 DeepSeek V4.1 Flash 1214，默认 15 Hz 相机、1 Hz 云端监控上限、单轮最多 16 次请求。种子 101 至 112，奇数从 A 开始，偶数从 B 开始。每个进程内按任务顺序和种子交替两种模式的先后。三组分别在三张 A100 上同时运行，实际网络负载会影响结果。没有使用加速物理时钟。

**复跑真实模型会产生费用。** 先按[接入说明](deepseek.md)配置百炼。下列命令按组串行运行，便于单 GPU 使用。原始批次共发出 1,188 次请求。脚本在有失败的批次结束时返回非零，请保留数据并检查失败。切勿只保留通过的回合。

```bash
./run.sh budget
for seed in 101 105 109; do
    ./run.sh stream --backend bailian --matrix 4 --seed "$seed" \
        --out "runs/replication/seed$seed" || echo "Inspect batch $seed"
done
./run.sh budget
```

完成这三组和[机械臂复测](../benchmarks/arms/README.md)后，用以下命令在新目录生成自己的逐轮表和事件压缩包。

```bash
python3 scripts/evidence.py --collect runs --data runs/my-results
python3 scripts/evidence.py --data runs/my-results
```

[早期视觉记忆实验](vision.md) · [流式控制细节](streaming.md) · [实验路线](../ROADMAP.md)
