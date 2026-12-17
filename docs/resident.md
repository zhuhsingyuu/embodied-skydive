# 让一台 Panda 连续工作

[项目首页](../README.md) · [服务实现](../embodied/resident/runtime.py) · [复核逻辑](../embodied/resident/review.py) · [桌面仿真](../benchmarks/arms/table_worker.py)

常驻模式把一串搬运任务放在同一个 MuJoCo 场景里。任务之间机械臂停在观察位，桌上的红块保留上一次放置的结果。每条任务都重新拍摄、识别位置、规划并验收。试验限于标定相机、已知尺寸和颜色的两块积木。

## 在两个终端复现一次纠正

先按首页安装运行环境。终端 A 用本地规则启动服务，开启专门用于模拟错放的开关。

```bash
./run.sh resident serve --fast --diagnostics
```

终端 B 下达三次任务，第三次故意改变控制器收到的第一个落点。

```bash
./run.sh resident run left --seed 2101 --save home
./run.sh resident run opposite --from home --save far
./run.sh resident run repeat --from home --misplace
./run.sh resident history
./run.sh resident shutdown
```

第三条记录应引用第一条记录的 `id`。展开 `attempts`，对照 `skills` 和 `completed` 可以看到指令和实际执行的技能。两次尝试之间没有重建工作台。

| 尝试 | 请求落点 | 实际落点 | 复核结果 | 独立评分 | 下一步 |
| --- | --- | --- | --- | --- | --- |
| 1 | 左 | 右 | `RETRY_LEFT` | 未通过 | 按当前观测从右侧重新抓取 |
| 2 | 左 | 左 | `ACCEPT` | 通过 | 记为 `verified` |

要验证重启，等终端 A 退出后重新运行启动命令，然后在终端 B 执行 `./run.sh resident run repeat --from far --seed 2102`。应从新场景的实际位置抓取，送到上次保存的右侧。

[自然语言检索、多阶段纠错和 24 小时测试](semantic.md)涵盖了更新后的能力。下文的命名记忆仍可独立使用。

## 谁负责记忆和复核

- **查找目标**　`left`、`right`、`stack` 分别是放左、放右、叠到绿块上。`repeat` 复用成功目标，`opposite` 只对左右有效。省略 `--from` 会取最近一次成功记录。命名记录不存在、已过期或没有相反方向时返回 `no_reference`。检索和方向换算由程序完成。
- **规划动作**　服务将历史照片单独标注，再附上当前画面。模型输出技能序列，本地控制器依据当前 RGB-D 观测生成运动。已经在目标位置时跳过搬运，仍然复核。连续任务不会沿用旧的抓取坐标。
- **验收结果**　云端模式发送前后画面、红块所在区域、夹爪和遮挡信息。模型看不到独立评分或故障注入标志。它可以接受、请求按原目标重做、或请求帮助。本地模式用规则生成相同形式的结论。
- **限制纠正**　只有夹爪已打开、没有遮挡、红块仍在可识别的桌面区域且模型请求的目标与原目标一致，才能重抓，最多两次，连续两次错放到同一位置则停止。左右落点按距离小于 20 mm 验收，堆叠要求仿真成功条件连续成立。模型与相机或仿真评分矛盾时停止。系统没有开放式反思文本，也不会自行修改控制代码。
## 运行与隐私

| 需要做什么 | 命令或行为 |
| --- | --- |
| 查状态 | `./run.sh resident status` 显示服务和仿真进程、运行时长、场景编号、保留条数和是否需要重置 |
| 中止任务 | `./run.sh resident stop`。新任务不会排队，忙时直接返回 `busy`。停止后等服务回到空闲 |
| 重新开桌 | 给下一条 `run` 指定 `--seed`。堆叠成功、保护拒绝、超时或停止后，同一服务要求重置 |
| 查看和删除 | `./run.sh resident history` 查看最近十项，`./run.sh resident forget home` 删除标签为 home 的所有记录 |
| 限制开销 | `serve --keep 128 --timeout 160 --max-requests 10 --repairs 2` 是默认值。超时按秒计，请求上限包含复核 |
| 退出 | `./run.sh resident shutdown`，或向服务发送 SIGTERM。仿真子进程随服务关闭 |

默认目录为 `.state/resident/`，只允许当前用户访问。服务使用 Unix 套接字，不监听网络端口。可在所有命令中把 `--home 目录` 放到子命令之前来隔离工作台。请使用独立的私有目录。一个目录只能运行一个实例。

SQLite 存储任务状态、来源编号、复核和执行摘要。通过验收的记录另存一张 JPEG。按条数滚动淘汰，失败记录也占用名额。数据库未加密，删除标签不保证物理擦除。服务意外退出后，未完成记录会标记为 `interrupted`。重启不会自动重放动作，也不会自动请求模型。重启后的首个任务未指定种子时默认使用 320。

如需登录会话内自动恢复，可将[示例单元](../examples/embodied-skydive.service)放到用户级 systemd 配置目录，按实际路径调整后启用。示例默认仅运行本地模式。它没有随项目自动安装。

## 切换到 DeepSeek

在服务进程的环境里安全设置 `BAILIAN_BASE_URL` 和 `DASHSCOPE_API_KEY`。前者使用百炼北京工作空间的 OpenAI 兼容地址，后者通过终端静默输入或凭据管理器提供。停止原来的本地服务，执行以下命令。

```bash
./run.sh budget
./run.sh resident serve --backend bailian --max-requests 8
```

云端模式使用 DeepSeek V4.1 Flash。开始任务就会发送任务描述、仿真照片和必要的观测，引用历史任务时也会发送成功照片。服务空闲时没有模型请求。`run language` 会发送当前指令与最近至多 128 条成功记录的摘要，预览也会计费。仿真子进程不接收密钥。所有工作台共享当前项目副本的本地费用账本，上限 200 元。未确认用量保留预占，账本不涵盖其他项目副本或账号外部消费。
## 首版常驻模式的结果与原始记录

| 测试 | 条件 | 结果 |
| --- | --- | --- |
| [连续搬运](../reports/resident/soak.jsonl) | 本地加速模式，种子 2101，按上一轮目标反向搬运，每 6 轮注入一次错放 | 64/64 通过，10/10 次纠正成功，连续 28,758 个物理控制步 |
| [真实模型复测](../reports/resident/cloud.jsonl) | 两个进程依次复用一个数据库，场景种子 2101、2102 | 6/6 验收通过，三次错放都只重抓一次，合计 18 次 API 请求 |
| [本地初测](../reports/resident/local-pilot.jsonl) | 修正姿态控制前 | 15/16，第 16 轮触发释放保护 |
| [云端初测](../reports/resident/cloud-pilot.jsonl) | 同一组六项任务，修正前 | 5/6，最后一次堆叠重试在释放前被拒绝 |

在云端复测中，第 2 项保存右侧目标。进程退出后，第 4 项仍引用第 2 项，重新拍摄新工作台后完成右侧放置。第 3、5、6 项分别收到 `RETRY_LEFT`、`RETRY_LEFT` 和 `RETRY_STACK`，随后模型与独立评分都确认成功。这组测试没有覆盖所有方向的重试，也不能推断任意失败的恢复率。

本地初测复现时，第 16 轮夹爪距释放目标高度约 22 mm，超过 18 mm 容差。修正后在控制回路里持续校正工具轴倾角，在高位转正方块，给较长的横移留出更多时间。释放保护阈值保持不变。初测与复测使用了同一批布局。

连续组的最后一次状态查询显示服务运行了 **461.75 秒**。每轮结束时记录的进程编号一致，前一轮结束步和下一轮开始步连续。保留上限设为 16 条，第 16 轮起记录数维持在 16。按每轮结束时采样，服务驻留内存范围为 111.9–112.2 MiB，仿真进程为 859.7–859.9 MiB，未包含 GPU 显存或轮内峰值。空闲时不轮询模型。以上短时连续任务只能检验该负载下的行为，尚未验证全天稳定性、断电时的物理恢复或真机安全。

### 独立复跑

以下命令在项目根目录执行。每次基准测试使用新的临时目录，结束后删除临时数据库。标准输出每行一条 JSON，包含任务编号、引用、计划、实际技能、复核、评分、进程连续性和驻留内存采样。首页动图单独录制，[这一轮事件](../reports/resident/demo.json)使用本地规则。

```bash
mkdir -p runs
export PYTHONPATH="$PWD/.deps/up/src:$PWD"
.venv/bin/python scripts/resident_check.py --rounds 64 > runs/soak.jsonl
.venv/bin/python scripts/resident_demo.py
./run.sh test
```

复跑云端组六项任务会产生 API 费用。配置好凭据和预算后，单独执行以下命令。

```bash
.venv/bin/python scripts/resident_check.py --backend bailian > runs/cloud.jsonl
./run.sh budget
```
