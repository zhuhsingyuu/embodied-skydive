# 运行指南

[首页](../README.md) · [首轮实验](results.md) · [新实验与命令](vision.md) · [DeepSeek 接入原理](deepseek.md) · [English overview](../README.en.md)

## 1　安装和离线验证

本次环境为 Ubuntu 22.04 x86_64、Python 3.12.9、MuJoCo 3.3.7、EGL 单卡渲染。需要 Bash、curl、tar、可用的 EGL 驱动和 Python 3.12 的 venv 模块。安装及缓存占用约 1.2 GiB，建议预留 2 GiB 以上。录制视频需要 DejaVu Sans 字体。没有训练步骤，无需下载大模型权重或机器人数据集。

```bash
git clone https://github.com/zhuhsingyuu/embodied-skydive.git
cd embodied-skydive
./setup.sh
./run.sh test
./run.sh --scenario return --start B --seed 7 --record
./run.sh paired
```

安装时需要联网。在没有 Python 3.12 的 Linux x86_64 主机上，可用 `./setup.sh --bootstrap` 代替 `./setup.sh`，将 Miniconda 安装在项目内。已有解释器可设置 `PYTHON_BIN`。环境和依赖在 `.venv/` 与 `.deps/` 下。用 `MUJOCO_EGL_DEVICE_ID` 指定渲染设备。

安装完成后默认使用本地规则策略。它读取与模型相同的状态字段、执行相同的仿真动作，无需联网或消耗 API。用它检查夹爪、碰撞、打断与评分逻辑。每轮有独立的 `runs/<session>/`，其中包含相机帧、MiniSkydive 历史记录、事件日志 `robot.jsonl` 和评分 `result.json`。加上 `--record` 输出 `replay.mp4`，每仿真秒采样 10 帧，末尾停留约 1.2 秒。

```bash
./run.sh --scenario transfer --interactive
```

看到 `place` 后，趁夹爪仍在搬运，输入 `A`、`B`、`C` 或 `return` 并回车。输入 `stop` 可终止。交互模式与在线推理按墙钟推进，受计算负载影响。常规离线回归会加速时间。当前只支持文字指令。

## 2　使用阿里云百炼

北京地域的工作空间需要开通 `deepseek-v4.1-flash-1214`。在自己的 Bash 终端运行，替换地址中的占位符。命令会向百炼发送仿真相机图、状态、指令和本轮上下文，产生 API 费用。只在隐藏输入提示中输入密钥。

```bash
export BAILIAN_BASE_URL='https://<workspace-id>.cn-beijing.maas.aliyuncs.com/compatible-mode/v1'
read -rsp 'DashScope API key ' DASHSCOPE_API_KEY && echo
DASHSCOPE_API_KEY="$DASHSCOPE_API_KEY" ./run.sh --backend bailian --scenario return --start B --seed 7 --max-requests 8 --record
unset DASHSCOPE_API_KEY
./run.sh budget
```

需要运行完整的 36 条付费实验时，将上述单回合命令换为 `DASHSCOPE_API_KEY="$DASHSCOPE_API_KEY" ./run.sh paired --backend bailian --record`。每轮最多 8 次请求。批次结束时程序打印输出目录，任一任务不满足验收条件会以非零状态退出。用以下命令从目录生成逐条用量表。

```bash
read -rp "Batch directory " batch
.venv/bin/python scripts/report.py "$batch" > runs/summary.csv
```

快速动作和每次动作后的复核分别计费，`--no-reflect` 可关闭复核。若未返回完整用量，请检查本地账本与服务方账单。不要将原始日志、账本或密钥提交到仓库。

## 3　预算与数据

[百炼计价](https://help.aliyun.com/zh/model-studio/model-pricing) · [DeepSeek 接口](https://help.aliyun.com/zh/model-studio/deepseek-api) · [预算实现](../embodied/budget.py)

- 2026-12-17 按北京地域峰值费率估算。每百万 token 输入 2 元、输出 8 元，包含思考 token，忽略缓存、低谷和免费额度。实际结算以服务方账单为准。
- 同一工作目录中通过百炼后端发出的请求共用 200 元累计上限。每次请求先在 SQLite 事务里预留 6 元，覆盖 120 万输入和 45 万输出 token 的计价。收到用量后只保留按峰值单价计算的金额。预留额度不足时拒绝新请求，断网、用量缺失、进程意外退出等情况保留预留额。
- 保存好 `.state/requests.sqlite3`。更换工作目录、删除账本、直接调用其他客户端会绕开此处的累计统计。它不改变百炼账户的消费配置。新克隆的项目有独立账本。更换模型或费率后需重新核算。
- 单独的 `--backend deepseek` 适配器读取 `DEEPSEEK_API_KEY`，请求发往 DeepSeek 官方站点。该路径仅经过模拟 HTTP 测试，受请求次数限制，未纳入百炼的人民币账本。本组实验只用了百炼与本地规则。
- [budget.csv](../reports/budget.csv) 为本地规则路径的模拟估计，默认每次决策输出 32 token，每次复核 256 token，包含思考。高输出列改用 128 和 1024，假定交互轮次不变。每张 768×288 图像对约 186 token，重复图像逐次计算。按此模型估算，36 条开启复核的成本约为 0.24 至 0.49 元。真实请求统计见[首轮实验](results.md) · [新实验与命令](vision.md) · [DeepSeek 接入原理](deepseek.md)。

可选的离线估算工具需要额外下载[官方分词器](https://api-docs.deepseek.com/zh-cn/quick_start/token_usage/)。下列步骤适用于有 pip 的虚拟环境。

```bash
.venv/bin/python -m pip install --target .deps/estimator tokenizers==0.22.2
curl -fLsS 'https://cdn.deepseek.com/api-docs/deepseek_v4_tokenizer.zip' -o .deps/tok.zip
export PYTHONPATH="$PWD/.deps/up/src:$PWD/.deps/estimator:$PWD"
MUJOCO_GL=egl .venv/bin/python scripts/budget.py
```

## 4　从相机到夹爪

| 组件 | 分工 |
| --- | --- |
| [场景和控制](../embodied/world.py) | 通过标定俯视 RGB-D 定位红块，颜色检测蓝色障碍，利用夹爪开度、双指接触和高度确认夹持。物体在接触摩擦作用下移动。 |
| [运行时](../embodied/runtime.py) | 继承上游 SkyDiveRuntime，复用输入切换、历史帧归档和共享上下文。取消旧目标时冻结运动并保留夹持力。 |
| [策略](../embodied/policy.py) | 每次接收俯视和斜视拼图、文字状态与目标，输出一条 pick、place、ask 或 done。禁止桌面操作与 shell 命令。 |
| [执行与复核](../embodied/__main__.py) | 为仿真提供独立时钟。技能执行中检查占用和接触，执行后由模型复核。独立评分器检查真实物体位姿与速度。 |

以上基线按决策和复核接收图像，用固定事件与颜色规则检索历史。新增的 [stream 模式](streaming.md)在推理期间逐帧运行本地分类器，持续向云端发送短时间窗口，支持麦克风、PCM 和语音回放。模型可在会话内选择要查阅的历史帧。两种模式都在仿真中运行。
