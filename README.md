<p align="center"><img src="assets/cover.svg" width="100%" alt="Embodied Skydive · 使用历史画面改变夹爪的搬运目标"></p>
<p align="center">
  <a href="README.en.md">English</a>　／　<a href="#快速运行">快速运行</a>　／　<a href="docs/deepseek.md">DeepSeek 如何接入</a>　／　<a href="docs/vision.md">实验与失败分析</a>　／　<a href="docs/coverage.md">与 Awesome 项目对照</a>
</p>

## “等一下，把它放回刚才的位置。”

红块已经离开桌面，夹爪正往 C 区移动。此时你改了主意。**如果只给模型一张旧照片，它能找到原来的位置吗？那里已经放了一本书又该怎么办？**

<table>
<tr>
<td width="33%" valign="top">
<a href="reports/vision-return.mp4"><img src="assets/return.gif" width="100%" alt="夹爪取消去 C 的动作，将红块放回右侧 B 区"></a>
<br><b>01　中途改口</b><br>
DeepSeek 从历史画面认出 B 区。夹爪转向，放回后中心误差 1.09 mm。<br>
<a href="reports/vision-return.mp4">双机位原片 ↗</a>
</td>
<td width="33%" valign="top">
<a href="reports/vision-blocked.mp4"><img src="assets/blocked.gif" width="100%" alt="B 区已被蓝色物体覆盖，夹爪停住并保持夹持"></a>
<br><b>02　原位被占用</b><br>
同一句改口，蓝色物体挡住 B 区。模型请求确认，夹爪没有松开。<br>
<a href="reports/vision-blocked.mp4">双机位原片 ↗</a>
</td>
<td width="33%" valign="top">
<a href="reports/sorting.mp4"><img src="assets/sorting.gif" width="100%" alt="红绿方块根据初始左右位置交叉放置"></a>
<br><b>03　双物块分拣</b><br>
模型先读图判断哪块在左，再安排红块到 B、绿块到 A，按顺序执行。<br>
<a href="reports/sorting.mp4">双机位原片 ↗</a>
</td>
</tr>
</table>

<sub>三段均为 DeepSeek V4.1 Flash 在 MuJoCo 中的实际运行。动图约 1.5 倍速，前两段略去场景准备。点击可查看俯视与斜视同步回放。</sub>

## 把当前画面固定，交换历史图

同一只夹爪、同一张当前照片、同一句“放回原位”。只把第二张旧照片从“红块在 A”换成“红块在 B”。在六组配对输入中，模型都随照片改变了放置目标。程序没有把原位答案写进这些请求。

| 实验 | 结果 | 如何解读 |
| --- | ---: | --- |
| [只换历史图](reports/recall-action.csv) | 6/6 组改变目标 | 固定上下文，每组各问 A、B 一次，仅测决策 |
| [历史图闭环](reports/vision-action.csv) | 23/24 轮符合预期 | 6 次放回成功，17 次保持并询问，1 次错误放置被拦下 |
| [双块分拣](reports/sort-repeat.csv) | 12/12 轮通过 | 两种颜色排列、两种目标映射、三个位置种子 |
| [故障注入](reports/refusal.csv) | 6/6 次主动询问 | 脚本故意提交错误动作，仅补救回答由模型生成 |

[查看被拦截的错误动作](reports/vision-rejected.mp4) · [复测前后的所有结果](docs/vision.md) · [首轮 36 条实验](docs/results.md)

## 从桌面操作到机器人技能

复用 [MiniSkydive](https://github.com/MiG-NJU/MiniSkydive) 的任务切换、历史存储和上下文管理。相机、夹爪状态与任务文字进入百炼上的 DeepSeek。模型选择技能，本地控制器检查占用和接触。物块实际落在哪里由仿真评分器判定。

当前使用三轴平行夹爪、固定区域和预设历史事件。历史图由程序选取，当前占用仍由传感器处理。尚未验证模型自主检索长视频、语音打断或真实机器人。

## 快速运行

Linux x86_64、Python 3.12、EGL 渲染。下列命令安装后使用离线规则，无需 API 密钥。

```bash
git clone https://github.com/zhuhsingyuu/embodied-skydive.git
cd embodied-skydive
./setup.sh
./run.sh --scenario return --start B --seed 7 --record
./run.sh sort --layout cross --record
./run.sh test
./run.sh paired
```

打开 `runs/` 下的 `replay.mp4` 查看回放。通过 `./run.sh --scenario transfer --interactive` 亲自改口。付费接口需要显式开启，详见[运行与预算指南](docs/guide.zh-CN.md)。

---

[OpenAI Skydive](https://openai.com/zh-Hans-CN/index/meet-skydive/)　·　[上游 MiniSkydive · Apache 2.0](https://github.com/MiG-NJU/MiniSkydive/tree/24587d43faf23d546231d3b5f1cf4940358043d8)　·　[Awesome Skydive Robotics](https://github.com/LambdaHumanoid/Awesome-skydive-robotics)　·　[MuJoCo](https://github.com/google-deepmind/mujoco)
