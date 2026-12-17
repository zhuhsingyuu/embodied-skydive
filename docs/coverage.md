# 和 Awesome Skydive Robotics 有多少重合？

> 这是早期项目对照。新的仿真实验结果见 [Panda 与 LIBERO 评测](extended.md)。

[首页](../README.md) · [实验记录](vision.md) · [目录快照](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/tree/8cf2a83985e2efdcec2e072d43f76c96e2284c7b)

2026-12-17 的这份目录首页列出 **190 个项目与演示**。它汇集了视频、控制台、论文和评测项目，包含真机、仿真、脚本回放、成功和失败示例。各条目的硬件、接口与验收方式不同，无法将我们自己的实验次数除以 190 得到覆盖率。

**按原项目环境、指令和验收规则独立复现的项目数为 0**。目前在自己的 MuJoCo 环境完成了单块搬运、运动中改口、历史原位判断、占用检查和双块分拣。另有单独的 Panda 视觉堆叠、双臂抬锅，以及仅测决策、不执行动作的固定画面对照。

## 最接近的先例

- [RoboParty RUA](https://github.com/Roboparty/skydive-RUA) 展示过动作中改为另一组目标。本项目在搬运中途取消旧动作，测试恢复历史位置和占用保护。
- [Robot Harness](https://github.com/by-luckk/skydive-robot-harness) 和 [robo-panda](https://github.com/vegetabledogzy/robo-panda) 有遮挡记忆案例。本项目保留当前场景，交换两张历史图片，分别检查模型实际选择。
- [NanoSkydive](https://github.com/TianyuCodings/NanoSkydive) 涉及方块分拣与堆叠。已测试左右顺序、目标互换和独立的 [Panda 堆叠](../benchmarks/arms/README.md)。

## 按目录里的项目文件核对

下表检查了快照中全部 26 份 `projects/*/project.yaml`。其他视频与资源单独收录，表中只比较功能。就算任务名称接近，结果也不可直接横向排名。

| 原项目 | 与本项目的关系 |
| --- | --- |
| [aerodive](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/aerodive/project.yaml) | 无人机导航，未测 |
| [armature](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/armature/project.yaml) | 有两物块顺序分拣，未复现 Panda 和 57 步计划 |
| [bigym-teleop](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/bigym-teleop/project.yaml) | G1 关抽屉，未测 |
| [dexjoco](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/dexjoco/project.yaml) | 灵巧手插销，未测 |
| [embodied-rua-skydive](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/embodied-rua-skydive/project.yaml) | 有双视角记录，未接入 LIBERO 或 DexJoCo |
| [embodive](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/embodive/project.yaml) | 有单夹爪两物体分拣，未测 G1 双臂四物体 |
| [graspdock](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/graspdock/project.yaml) | 有双指抓取，未测 G1 或五指手 |
| [hua-g1](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/hua-g1/project.yaml) | 人形移动和抓取，未测 |
| [pyrua-skydive](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/pyrua-skydive/project.yaml) | 有 RGB-D 和双视角，未测 15 Hz 流式点击控制 |
| [robo-panda](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/robo-panda/project.yaml) | 有桌面独立评分，未执行该项目的 48 条指令 |
| [robotenon-galbot](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/robotenon-galbot/project.yaml) | 银河通用 G1 真机，未测 |
| [roboui](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/roboui/project.yaml) | 有双指接触检测，未做腕部视角和网页执行 |
| [skydive-gui](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/skydive-gui/project.yaml) | 使用仿真触碰数值，未做触觉热图或放碗 |
| [skydive-humanoid](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/skydive-humanoid/project.yaml) | 饮料罐与抽屉，未测 |
| [skydive-in-robotics](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/skydive-in-robotics/project.yaml) | 有 MuJoCo 自建场景，未测该项目五项 Panda 任务 |
| [skydive-linux-ur5e](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/skydive-linux-ur5e/project.yaml) | UR5e 工件旋转与边界检查，未测 |
| [skydive-robot-harness](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/skydive-robot-harness/project.yaml) | 有历史帧测试，未测双臂与遮挡揭杯 |
| [skydive-robot-use](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/skydive-robot-use/project.yaml) | 有分拣，未测 Panda 和微波炉 |
| [skydive2car](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/skydive2car/project.yaml) | 小车视觉导航，未测 |
| [skydive2robot](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/skydive2robot/project.yaml) | 双臂多镜头控制，未测 |
| [skydivelab](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/skydivelab/project.yaml) | 有双视角抓取，已测 Panda 堆叠，未测瓶子 |
| [skylive-so-arm101](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/skylive-so-arm101/project.yaml) | 有红块搬运，未接入 SO-ARM101 |
| [skyrua](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/skyrua/project.yaml) | 已测双臂抬锅脚本，未测模型双臂编程 |
| [taku-live](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/taku-live/project.yaml) | 有分拣，未接入 Taku |
| [threadrua](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/threadrua/project.yaml) | 双臂并行调度，未测 |
| [ur3-console](https://github.com/LambdaHumanoid/Awesome-skydive-robotics/blob/8cf2a83985e2efdcec2e072d43f76c96e2284c7b/projects/ur3-console/project.yaml) | UR3 真机，未测 |
