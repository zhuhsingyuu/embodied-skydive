<p align="center">
  <img src="assets/cover.svg" width="460" alt="Embodied Skydive">
</p>

<p align="center">
  <strong>基于 DeepSeek 的流式机器人控制框架</strong><br>
  简体中文　·　<a href="README.en.md">English</a>
  <br><br>
  <a href="reports/demo/Embodied-Skydive-Voice-33s.mp4"><strong>▶ 33 秒原速语音交互</strong></a>　·　<a href="reports/demo/Embodied-Skydive-60s.mp4"><strong>▶ 观看 60 秒演示 · 中文旁白与字幕</strong></a>
</p>

**Embodied Skydive** 用 DeepSeek 控制仿真中的 Panda 机械臂。它让机械臂在模型还在生成后续指令时就开始运动。搬运途中可以用中文改口，放下物体后还能检查结果、纠正错放，并把成功的落点留给下一项任务。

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

## 一个工作台，连续完成多项任务

> “把红色方块送到左侧，那里是故障品维修区。”
>
> “红块移到右侧，作为打包发货前的暂存点。”
>
> *服务重启，工作台重新初始化。*
>
> “送回专门修理坏东西的那个位置。”

最后一句没有提到左右，也没有提供标签。DeepSeek 从两条已完成的指令中找到了第一条，引用当时的照片并把红块送到左侧。下一条任务要求回到发货区，我们故意让机械臂放错一次。模型再次查看桌面，要求从左侧重新抓取，最终放到了右侧。

<p align="center">
  <img src="assets/panda/repair.gif" width="80%" alt="目标为左侧。红块被故意放在右侧，机械臂撤开、重新观察，再从右侧抓起红块并放到左侧。">
  <br>
  <strong>目标在左侧　→　首次错放到右侧　→　原场景重新抓放　→　验收通过</strong><br>
  <sub>图中为另一次本地仿真的加速回放，纠正方向与上面的云端案例相反。测试只改动第一次放置的目的地，抓取、搬运和释放都由仿真控制器执行。</sub>
</p>

| 环节 | 谁做决定 | 如何判断结果 |
| --- | --- | --- |
| 跨任务记忆 | DeepSeek 按任务含义选择记录并复核，支持中英文。也能显式指定标签 | 只引用通过验收的任务。旧坐标不会直接用于抓取 |
| 流式执行 | DeepSeek 分行输出技能，本地核对顺序、接触和释放条件 | 只执行完整且合法的指令，停下时清空旧计划 |
| 放置后复核 | 模型查看动作前后画面、RGB-D 定位结果和夹爪状态，选择接受、纠正或求助 | 视觉定位、模型结论和独立仿真评分都通过，才写入成功记录 |
| 纠正与退出 | 缺帧时可重新观察一次，确认安全后最多重新抓放两次 | 重复落错同一位置或持续看不清时停止，不接管状态不明的场景 |

常驻服务一次处理一条指令。任务之间保留仿真工作台，空闲时暂停物理步进，也不调用模型。进程重启后保留任务记录和成功照片，重新创建仿真场景。当前常驻模式用命令行接收自然语言或结构化指令，支持单臂左右放置与堆叠。语音改口和双臂演示使用下方的 `panda` 入口。

## 从运行到复现

### 第一次运行

在配有 NVIDIA EGL 的 Linux x86_64 上准备 Python 3.12 和 3.10。下例会自动触发一次改口，使用本地规则，无需 API 密钥。

```bash
git clone https://github.com/zhuhsingyuu/embodied-skydive.git
cd embodied-skydive
PYTHON_BIN=python3.12 ./setup.sh
./benchmarks/arms/setup.sh
./run.sh panda --case return --seed 604 --record runs/return.mp4
```

运行结束后，打开 `runs/return.mp4` 查看回放。想自己打断机械臂，可运行 `./run.sh panda --interactive`，在终端输入 `stop` 并回车。

### 在同一场景里连续下指令

在终端 A 启动常驻服务。默认使用本地规则，`--fast` 让仿真按机器能达到的速度运行。

```bash
./run.sh resident serve --fast
```

在终端 B 进入同一个项目目录，按顺序运行以下命令。

```bash
./run.sh resident run left --seed 2101 --save home
./run.sh resident run opposite --from home
./run.sh resident run repeat --from home
./run.sh resident history
./run.sh resident shutdown
```

第二条任务的 `reference` 应当指向第一条的 `id`。第三条任务仍引用 `home`，把红块送回左侧。想测试重启后的记忆，可以重新启动服务并运行 `./run.sh resident run repeat --from home --seed 2102`。

[复现错放纠正、接入真实模型和配置服务托管 →](docs/resident.md)

### 用自然语言找回过去的任务

配置好云端访问后，在终端 A 用 `./run.sh resident serve --backend bailian` 启动服务。在终端 B 执行以下命令。前两条实际搬运，第三条只查询目标。三条指令都会调用模型并产生费用。

```bash
./run.sh resident run language --text "把红色方块送到左侧，那里是故障品维修区。" --seed 2101
./run.sh resident run language --text "红块移到右侧，作为打包发货前的暂存点。"
./run.sh resident run language --text "送回专门修理坏东西的那个位置。" --preview
```

查看返回的 `reference` 和 `goal`。去掉 `--preview` 会重新解析指令并执行。系统找不到可靠依据时返回 `ask`，不会启动机械臂。

## 实验回答了哪些问题

| 问题 | 实验结果 | 如何解读 |
| --- | --- | --- |
| 逐条执行能更快动起来吗？ | 72 对布局中有 53 对更早运动，配对提前量中位数 **97 ms** | 比较从收到任务到末端开始运动的时间。两组均完成 72 次 |
| 能听懂打断吗？ | 45 次合成普通话打断中，9 次停止指令全部生效 | 只覆盖有限指令，强噪声下可能需要澄清 |
| 能连续搬运并找回旧目标吗？ | 同一工作台 **64/64** 项通过，含 10 次纠正，用时 7.7 分钟 | 本地规则、加速仿真，按任务数限制历史记录 |
| 模型能发现错放吗？ | 复测 **6/6** 通过，含 **3/3** 次故意错放后的纠正 | 受控错放测试，模型获得画面与标定后的观测 |
| 换一种说法还能找回任务吗？ | 重启后 **9/10** 条查询符合预期，128 条合成历史下 **13/14** 条符合预期 | 两项各有一次额外澄清，均无错误落点选择 |
| 能从连续失败中恢复吗？ | 一次堆叠依次经历缺帧、落在右边、落在左边，最终验收通过 | 受控故障注入，含一次重新观察和两次重新抓取 |
| 换成更多物体和任务呢？ | LIBERO 的 40 个任务各测 5 个初始状态，动作表方案有 **83/200** 次达到目标 | 使用仿真状态辅助。多物体、长程操作仍容易失败 |

全部结果来自仿真。相机在动作过程中持续采集，云端按请求接收一组画面。仓库同时保留失败记录，便于检查控制器在哪一步拒绝了动作。

[语义记忆、连续纠错与长测](docs/semantic.md)　·　[连续任务与逐轮记录](docs/resident.md)　·　[延迟、语音、双臂和多任务实验](docs/extended.md)
