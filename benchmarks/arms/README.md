# Panda 堆叠与双臂抬锅

> 本文保留早期实验。单臂与双臂接入模型后的结果见 [Panda 集成评测](../../docs/panda.md)。

[返回首页](../../README.md)　·　[控制代码](control.py)　·　[RGB-D 定位](vision.py)　·　[首批 250 轮](../../reports/replication/arms.csv)　·　[复测 100 轮](../../reports/replication/hold.csv)

两套控制器均在 robosuite 1.4.1 中以 20 Hz 运行。这里单独检验抓取方向与双臂稳定性，没有调用语言模型。三轴夹爪的流式延迟结果不能外推到 Panda。

## 同一布局，旋转 90 度

| 默认抓取轴　·　失败 | 参考邻块选轴　·　成功 |
| --- | --- |
| [![默认方向抓取时碰到邻近方块](../../assets/fixed-320.gif)](../../reports/arms/fixed-320.mp4) | [![调整后把红块放上绿色方块](../../assets/rgbd-320.gif)](../../reports/arms/rgbd-320.mp4) |
| 30.58°，底块平移 10.46 mm | 120.58°，堆叠中心横向误差 0.88 mm |

种子 320。两次起始位置相同，初始视觉定位最大误差均为 0.267 mm。点击视频查看工作台和腕部视角。GIF 为加速预览。展示用回放单独录制，未重复计入样本。

| 控制条件 | 目标位置来源 | 方向选择 | 最后半秒持续达标 |
| --- | --- | --- | ---: |
| `fixed` | RGB-D | 使用红块的默认等价轴 | 49/50 |
| `rgbd` | RGB-D | 挑选张爪方向更远离邻块的等价轴 | 50/50 |
| `state` | 仿真位姿 | 同上 | 50/50 |

每个条件复用种子 301 至 350。相同种子的两块积木初始坐标和红块方向逐项核对。只有一个布局改变了结果，不能由此估计复杂场景中的普遍收益。

视觉控制器在动作前采集一次 768 × 768 RGB-D。按颜色找出红、绿像素，利用相机标定和深度反投影，筛选符合桌面高度与已知边长的顶面，求最小面积外接矩形。两个物体中较大的三维中心误差，中位数 0.288 mm，最大 0.424 mm。默认轴会随红块角度旋转，区别是是否在两条等价轴之间参考邻块做选择。

动作阶段只接收末端位置和方向反馈，目标使用初始估计，不持续跟踪滑移。评分器独立读取仿真位姿和任务成功标志。机器人观测关闭物体状态。光照、相机、颜色和物体尺寸均固定，定位误差反映的是仿真标定条件。

## 抬到高度后，能保持多久？

[![双臂同步抬升](../../assets/lift-302.gif)](../../reports/arms/lift-302.mp4)

抬锅控制器直接读取两个把手的初始坐标，分别接近并夹紧。程序记录每个控制周期的任务判定。锅底超过桌面 10 cm 即达标，`official` 为末帧结果，`stable` 要求最后 10 个采样点均达标。该指标不包括松爪，也未衡量倾角或更长时间的负载稳定性。

| 测试布局 | 保持阶段目标上移 | 归一化平移指令限幅 | 末帧 | 连续半秒 |
| --- | ---: | ---: | ---: | ---: |
| 301–350 | 16 cm | 0.20 | 50/50 | 2/50 |
| 301–350 | 20 cm | 0.20 | 50/50 | 3/50 |
| 401–450 | 16 cm | 0.20 | 50/50 | 2/50 |
| 401–450 | 16 cm | 0.40 | 50/50 | 50/50 |

第一批中提高目标位置没有解决大部分未持续达标的问题。随后在开发种子 7、8、9 上试验保持阶段的平移指令限幅。固定其余参数后，再使用 50 个新布局配对复测。0.40 是每轴归一化动作上限，不能换算成真实硬件安全参数。旧设置的多数试次在末尾才达到高度，末帧通过不能证明此前持续保持。

以[第 401 号布局](../../reports/arms/lift_firm-401.mp4)为例，旧设置最后十步为 `0011111111`，调整后为 `1111111111`。每个 1 表示该采样时刻达标。完整序列收录在[复测 CSV](../../reports/replication/hold.csv)的 `last_ten` 列，读取时请按字符串保留前导零。

## 运行

从仓库根目录执行。要求 Linux x86_64、Python 3.10、NVIDIA EGL。独立虚拟环境位于 `.deps/arms`，与主项目的 Python 3.12 相互独立。锁定的是无窗口运行所需的依赖，使用 headless OpenCV，省略桌面键鼠驱动。

```bash
./benchmarks/arms/setup.sh
./benchmarks/arms/run.sh --seed 320 --modes fixed rgbd --record --out runs/compare-320
./benchmarks/arms/run.sh --seed 401 --modes lift lift_firm --record --out runs/compare-401
```

每条命令使用新的输出目录。结果在 `rows.csv`，指定 `--record` 时另存 MP4。用 `MUJOCO_EGL_DEVICE_ID` 选择可用的渲染设备。

### 重跑两批实验

```bash
for mode in fixed rgbd state lift lift_high; do
    ./benchmarks/arms/run.sh --modes "$mode" --seed 301 --count 50 --out "runs/arm-$mode"
done
for mode in lift lift_firm; do
    for seed in 401 426; do
        ./benchmarks/arms/run.sh --modes "$mode" --seed "$seed" --count 25 --out "runs/hold-$mode-$seed"
    done
done
```

`lift_high` 只提高目标位置，`lift_firm` 只调整保持阶段的限幅。每回合均重置环境和随机种子。首批保留汇总布尔值，新增的 `last_ten` 从独立复测起存档。重跑时两个批次都会生成该字段。运行方式与日志说明见[复测报告](../../docs/replication.md)。
