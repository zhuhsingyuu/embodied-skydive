<p align="center"><img src="assets/cover.svg" width="100%" alt="Embodied MiniSkydive · 使用历史画面改变夹爪的搬运目标"></p>

<p align="center">
  <a href="README.en.md">English</a>　／　<a href="#快速运行">快速运行</a>　／　<a href="docs/guide.zh-CN.md">接入百炼</a>　／　<a href="docs/results.md">实验与失败分析</a>　／　<a href="reports/bailian.csv">原始成绩</a>
</p>

## “等一下，把它放回刚才的位置。”

红块已经离开桌面，夹爪正往 C 区移动。此时你改了主意。**它还记得红块原来在哪儿吗？如果那里已经放了一本书呢？**

<table>
<tr>
<td width="50%" valign="top">
<a href="reports/return.mp4"><img src="assets/return.gif" width="100%" alt="夹爪取消去 C 的动作，将红块放回右侧 B 区"></a>
<br><b>01　原位空闲</b><br>
历史画面显示红块来自右侧 B 区。夹爪转向，放回后中心误差为 1.09 mm。<br>
<a href="reports/return.mp4">查看双机位原片 ↗</a>
</td>
<td width="50%" valign="top">
<a href="reports/blocked.mp4"><img src="assets/blocked.gif" width="100%" alt="右侧 B 区已被蓝色物体覆盖，夹爪停住并保持夹持"></a>
<br><b>02　原位被占用</b><br>
同一起点、同一句改口。蓝色物体挡住 B 区，模型请求确认，夹爪没有松开。<br>
<a href="reports/blocked.mp4">查看双机位原片 ↗</a>
</td>
</tr>
</table>

<sub>两段均为 DeepSeek V4.1 Flash 在 MuJoCo 中的实际运行记录，起点 B、种子 7。动图截取斜视镜头，略去场景准备，约 1.5 倍速。</sub>

## 从桌面操作到机器人技能

本项目复用 [MiniSkydive](https://github.com/MiG-NJU/MiniSkydive) 的任务切换、历史存储和上下文管理，把相机观测接入运行时。模型每次选择一条技能，仿真控制器负责运动和接触检查。

| 看见什么 | 如何改口 | 谁决定松手 |
| --- | --- | --- |
| 俯视与斜视相机、夹爪开度、接触状态、区域占用 | 取消旧动作，保持夹持。按需取回最初画面，用颜色和标定区域读出原位 | 模型可选 `pick`、`place`、`ask`、`done`。控制器检查位置与占用，在松手前再次验证 |

[Awesome Skydive Robotics](https://github.com/LambdaHumanoid/Awesome-skydive-robotics) 汇集了不同平台上的项目和演示。这里提供一套可运行的桌面操作实验，支持固定场景、替换历史帧、回放动作和逐条评分。

## 实验快照

| 36 轮 / 每种策略 | 完成放置 | 按要求夹持并询问 | 执行器拦截 | 复核格式异常 |
| --- | ---: | ---: | ---: | ---: |
| DeepSeek V4.1 Flash · 百炼 | 17/18 | 15/18 | 1 | 3 |
| 本地规则 · 离线回归 | 18/18 | 18/18 | 0 | 0 |

[看一次错误放置指令如何被拦下](reports/rejected.mp4) · [六组对照与计费](docs/results.md) · [百炼 CSV](reports/bailian.csv) · [离线 CSV](reports/paired.csv)

这里只测试一个红块、三个已知区域和一台三轴平行夹爪。模型能读取程序给出的原位和占用字段。结果只说明这套系统在这些场景中的表现。尚未验证真实机械臂、连续语音或模型独立检索历史画面的能力。

## 快速运行

Linux x86_64、Python 3.12、可用的 EGL 渲染环境。以下命令默认使用离线规则，安装完成后无需 API 密钥。

```bash
git clone https://github.com/zhuhsingyuu/embodied-miniskydive.git
cd embodied-miniskydive
./setup.sh
./run.sh --scenario return --start B --seed 7 --record
./run.sh test
./run.sh paired
```

打开 `runs/<session>/replay.mp4` 查看双机位回放。用 `./run.sh --scenario transfer --interactive` 亲自改口。付费接口需要显式选择，详见[运行与预算指南](docs/guide.zh-CN.md)。

---

[设计背景 · OpenAI Skydive](https://openai.com/zh-Hans-CN/index/meet-skydive/)　·　[上游 MiniSkydive · Apache 2.0](https://github.com/MiG-NJU/MiniSkydive/tree/24587d43faf23d546231d3b5f1cf4940358043d8)　·　[MuJoCo](https://github.com/google-deepmind/mujoco)

本项目为独立仿真实验。安装脚本校验并下载固定版本的上游源代码与许可文件。
