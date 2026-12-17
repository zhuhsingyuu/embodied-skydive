<p align="center">
  <img src="assets/cover.svg" width="460" alt="Embodied Skydive">
</p>

<p align="center">
  <strong>基于 DeepSeek 的流式机器人控制框架</strong><br>
  简体中文　·　<a href="README.en.md">English</a>
</p>

**Embodied Skydive** 把 DeepSeek 的流式指令接入 Panda 单臂和双臂仿真。机械臂一边接收指令，一边执行任务。搬运途中，你可以用中文让它停下或换个落点，它也会根据相机画面避开被挡住的位置。

<p align="center">
  <a href="reports/panda/voice-back-604.mp4"><img src="assets/panda/interrupt.gif" width="100%" alt="正面和腕部视角同步展示机械臂夹起红块、听见改口后暂停、检索历史画面并将红块放回原位"></a>
  <br>
  <strong>“把红块叠到绿块上。”　→　“请放回原来的位置。”</strong>
  <br>
  <sub>左为工作台，右为腕部相机。进度条按实测事件同步，点击加速预览可看原速无声录像。</sub>
</p>

## 机械臂怎样响应改口

1. **边生成，边执行。** DeepSeek 逐条给出接近、抓取、提起等动作。第一条完整指令通过检查后，机械臂就能开始运动，本地控制器以 20 Hz 跟踪目标。
2. **听见声音，先暂停。** 夹爪保持夹持，系统取消待执行的旧指令。你说话时，模型可以根据已识别的词提前准备动作。只有指令确认、机械臂停稳后，它才会执行新动作。
3. **从画面找回原位。** 模型选出抓取前的画面，控制器用当时测得的坐标放回红块。在这次演示中，红块最终距起点 **0.75 毫米**。

## 环境变化与双臂协作

<p align="center">
  <a href="reports/panda/601-clear-601.mp4"><img src="assets/panda/601-clear-601.gif" width="48%" alt="蓝色障碍物移开后，机械臂恢复堆叠"></a>
  <a href="reports/panda/601-dual-601.mp4"><img src="assets/panda/601-dual-601.gif" width="48%" alt="两台 Panda 机械臂同时夹住锅的把手并抬起"></a>
</p>

- **左图 · 遮挡恢复**　蓝色障碍物挡住绿块时，机械臂悬停。连续三帧确认障碍移开后，系统重新规划堆叠动作。
- **右图 · 双臂抬锅**　模型同时指挥两只机械臂，控制器根据仿真中的把手坐标同步完成对齐、夹紧和抬升。途中可以叫停。

## 运行第一个示例

在配有 NVIDIA EGL 的 Linux x86_64 上准备 Python 3.12 和 3.10。下例会自动触发一次改口，使用本地规则，无需 API 密钥。

```bash
git clone https://github.com/zhuhsingyuu/embodied-skydive.git
cd embodied-skydive
PYTHON_BIN=python3.12 ./setup.sh
./benchmarks/arms/setup.sh
./run.sh panda --case return --seed 604 --record runs/return.mp4
```

运行结束后，打开 `runs/return.mp4` 查看回放。想自己打断机械臂，可运行 `./run.sh panda --interactive`，在终端输入 `stop` 并回车。

## 实测表现

在 58 轮逐条执行的 DeepSeek 实验中，**50 轮在模型回复结束前已经开始运动**，首次运动的中位延迟为 **716 毫秒**。6 轮中文合成语音回放中，从检测到声音到机械臂停稳的中位时间为 **385 毫秒**。

所有演示均来自仿真。相机在本地持续采集，云端模型分批接收画面。语音支持有限的中文指令，尚未测量真人麦克风和实体机械臂的延迟。

[查看 104 轮实验、失败案例和复现方法 →](docs/panda.md)
