# Codex Swarm

**让 AI 研究员一起追问，看看哪条证据改变了决定。** 用一枚 OpenAI API Key 启动团队，在实时看板上看他们分工、讨论、修正假设，或保留分歧。

[![爽约少了一半，空座呢？两名研究员重新审视图书馆预约提醒试点的成效。点击打开有声短片。](docs/media/preview.webp)](https://cdn.jsdelivr.net/gh/Bui1dMySea/codex-swarm@de00a30/docs/media/codex-swarm.mp4)

[▶ 播放《空座呢？》 · 24 秒](https://cdn.jsdelivr.net/gh/Bui1dMySea/codex-swarm@de00a30/docs/media/codex-swarm.mp4) · [下载有声 MP4](https://raw.githubusercontent.com/Bui1dMySea/codex-swarm/main/docs/media/codex-swarm.mp4)

短片录自真实看板。两位负责人和四名成员的对话及试点数据均为模拟。

[快速开始](#快速开始) · [换成自己的问题](#换成自己的问题) · [协作看板](docs/board.md) · [接入已有环境](docs/setup.md)

## 快速开始

准备 **Python 3.12**、Git 和一枚有可用额度的 [OpenAI API Key](https://platform.openai.com/api-keys)。建议使用 Linux，Windows 可用 WSL。Python 需包含 `venv`。

```bash
git clone https://github.com/Bui1dMySea/codex-swarm.git
cd codex-swarm
python3.12 scripts/start.py
```

首次启动自动创建隔离环境并安装依赖。看到 `OpenAI API Key` 提示后粘贴密钥并回车，输入时屏幕不会显示字符。程序也能读取已设置的 `OPENAI_API_KEY`。

打开 **[本地看板](http://127.0.0.1:8642/)** 即可观察研究进展。默认示例由两位负责人研究一个问题。

> 图书馆想减少座位预约后未到场的情况。只有一次小规模试点的预算，应该怎样验证提醒是否有用？

川流设计试点，松果寻找可能误导判断的因素。两人可以直接交流，也可以分别交付。是否增员、何时讨论由团队决定。

| 示例预算 | 整个任务共享 |
| --- | --- |
| 模型 | [GPT-5 mini](https://developers.openai.com/api/docs/models/gpt-5-mini)，低推理强度 |
| 人数 | 2 名固定负责人，按需增派最多 2 名成员 |
| 上限 | 最多 12 次模型请求，调度时间 300 秒 |
| 费用 | 按实际 API 用量计费。请求次数不等于费用上限 |

**只想预览？** 运行 `python3.12 scripts/start.py --dry-run`。首次仍会安装依赖，无需密钥，不调用模型。

## 换成自己的问题

复制 [示例计划](examples/openai.json)，修改 `title`、`goal` 和每位负责人的 `goal`。私人计划放在 Git 忽略的 `.local/` 下。

```bash
mkdir -p .local
cp examples/openai.json .local/plan.json
# 编辑 .local/plan.json 后，先预览，再运行
python3.12 scripts/start.py --plan .local/plan.json --dry-run
python3.12 scripts/start.py --plan .local/plan.json
```

负责人在任务开始前确定。把每个方向写成可以独立回答的问题，例如“怎样判断提醒有效”和“什么情况会让爽约率看起来下降”。成员共享同一任务的讨论空间，由创建者管理优先级和生命周期。

```mermaid
flowchart TB
    user["主会话 · 目标与决策"] <--> river["川流 · 试点设计"]
    user <--> pine["松果 · 替代解释"]
    river <--> pine
    river --> a["成员 A · 按需创建"]
    pine --> b["成员 B · 按需创建"]
    a <--> b
    pine -.-> a
```

## 在看板上看什么

- **协作现场**　点头像固定一个人的交流，点连线读双方对话，点空白处返回全队。
- **研究进展**　查看假设、证据、尚未解决的问题和交付结论。讨论没有次数要求。
- **交互历史**　回放消息，区分首次派工和实际讨论。每位 Agent 独立记录上下文、输入、输出和缓存命中情况。

在仓库根目录重新打开看板可运行 `.local/quickstart/bin/python scripts/board.py`。已暂停且确认没有未决调用时，从原目录运行 `python3.12 scripts/start.py --resume RUN_ID`。新建任务会使用新的上下文。

## 权限与数据

单 Key 模式使用官方 Agents SDK 和 OpenAI Responses API。负责人和成员共用你的 API 额度，各自保存会话。密钥只在进程内使用，不写入计划、会话或看板。请勿把密钥粘进研究问题、配置示例或提交记录。

研究材料会发给模型服务。任务记录默认保存在本机 `.codex/dual-source/tal-swarm-runs/`。看板仅监听回环地址，同机其他用户也可能访问，请勿暴露到公网。

单 Key 模式支持研究讨论、成员管理、交付与回放，默认不执行模型生成的代码。已有 Codex 桌面、TAL 通道和 Linux 沙箱的部署继续使用 [双通道配置](docs/setup.md)，无需迁移历史。

## 开发与集成

| 入口 | 用途 |
| --- | --- |
| [使用说明](skill/SKILL.md) | 在 Codex 中使用 `tal-swarm` Skill |
| [调度器](scripts/pool.py) | 团队、交流、任务预算与状态恢复 |
| [SDK 与缓存](docs/sdk.md) | 来源绑定、持久会话与 Token 统计 |
| [本地部署与测试](docs/setup.md) | 运行库、沙箱、桌面桥接和回归测试 |
| [历史兼容](docs/legacy/legacy-workflows.md) | 查阅旧任务的协议和操作边界 |
