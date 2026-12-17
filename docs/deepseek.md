# DeepSeek 在哪里接管决策？

> 本文保留早期实验。单臂与双臂接入模型后的结果见 [Panda 集成评测](panda.md)。

[首页](../README.md) · [运行指南](guide.zh-CN.md) · [看实验](vision.md)

[OpenAI Skydive](https://openai.com/zh-Hans-CN/index/meet-skydive/) 提供实时交互的设计参考。[MiniSkydive](https://github.com/MiG-NJU/MiniSkydive/tree/24587d43faf23d546231d3b5f1cf4940358043d8) 是独立的桌面智能体实现。它留出了兼容 OpenAI 消息格式的视觉模型接口。这里运行的是这个开源框架的具身适配，模型由阿里云百炼提供。没有修改 OpenAI 的产品或获取它的内部模型。

## 从一条指令看一次模型调用

假设夹爪已经抓住红块，用户改口“放回收拾前的原位”。

1. **接收改口**。MiniSkydive 的任务管理器收到新文本。我们的[运行时](../embodied/runtime.py) 取消旧的水平移动，控制器继续保持握力。
2. **准备输入**。读取俯视和斜视相机，将两路 RGB 画面拼成一张 JPEG。消息还包含夹持状态、可见区域、障碍、夹爪开度和任务文字。模型接收的是图片，标定深度由本地运动控制使用。
3. **调取历史**。程序按事件索引取出准备场景前的图像。选择 `--evidence image` 时，消息里附上第二张图，省略程序识别的原位字段。早期版本默认两种信息都提供。
4. **发给同一个 DeepSeek 模型**。[百炼适配器](../embodied/bailian.py) 将消息发送到北京工作空间兼容接口的 `/chat/completions`，模型固定为 `deepseek-v4.1-flash-1214`。动作模式关闭思考，流式接收 JSON。开启复核时，同一模型以低强度思考读取动作后的新画面并判断是否完成。两种模式分别计费。
5. **执行和验收**。模型可回复 `{"verb":"place","pad":"B"}`。程序只接受合法的动作与字段。控制器还会检查目标、占用、握力与运动范围。[MuJoCo 场景](../embodied/world.py) 根据接触和摩擦推进物体，最后用真实物体位置、速度和夹爪开度验收。双块分拣另有一次性计划格式。

## 哪些来自上游，哪些由本项目实现？

| 能力 | MiniSkydive 上游 | 本项目 |
| --- | --- | --- |
| 模型配置 | [LLMConfig](https://github.com/MiG-NJU/MiniSkydive/blob/24587d43faf23d546231d3b5f1cf4940358043d8/src/skydive_agent/config.py#L25-L47) 支持模型名、服务地址和密钥来源 | 只使用指定的百炼北京域名和工作空间密钥，逐次预留预算 |
| 快速动作与复核 | [双模式客户端](https://github.com/MiG-NJU/MiniSkydive/blob/24587d43faf23d546231d3b5f1cf4940358043d8/src/skydive_agent/llm/client.py#L143-L178) 支持 DeepSeek 请求方言 | 把思考参数适配为百炼的顶层字段，读流末用量，禁用复核时只要求动作 JSON |
| 观测与记忆 | [运行时](https://github.com/MiG-NJU/MiniSkydive/blob/24587d43faf23d546231d3b5f1cf4940358043d8/src/skydive_agent/agent/runtime.py#L299-L312) 接受自定义图像来源，历史与上下文可回读 | 用仿真相机替换桌面截图，用当前图与历史图做对照 |
| 动作 | 原桌面循环面向键鼠操作 | 覆写任务循环，禁用 shell 和桌面执行，只接受受约束的机器人技能 |

快速模式需要收齐并验证单条机器人命令。新增的 [stream 模式](streaming.md)在一次回复中允许按行给出多个动作，首条通过校验就能开始执行。模型还可以从最近 60 仿真秒的缩略图中选择要查看的帧。长视频检索和直接生成关节力矩仍未验证。
