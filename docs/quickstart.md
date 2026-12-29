# 用 OpenAI API Key 启动 codex-swarm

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

复制 [示例计划](../examples/openai.json)，修改 `title`、`goal` 和每位负责人的 `goal`。私人计划放在 Git 忽略的 `.local/` 下。

```bash
mkdir -p .local
cp examples/openai.json .local/plan.json
# 编辑 .local/plan.json 后，先预览，再运行
python3.12 scripts/start.py --plan .local/plan.json --dry-run
python3.12 scripts/start.py --plan .local/plan.json
```

负责人在任务开始前确定。把每个方向写成可以独立回答的问题，例如“怎样判断提醒有效”和“什么情况会让爽约率看起来下降”。成员共享同一任务的讨论空间，由创建者管理优先级和生命周期。

## 在看板上看什么

- **协作现场**　点头像固定一个人的交流，点连线读双方对话，点空白处返回全队。
- **研究进展**　查看假设、证据、尚未解决的问题和交付结论。讨论没有次数要求。
- **交互历史**　回放消息，区分首次派工和实际讨论。每位 Agent 独立记录上下文、输入、输出和缓存命中情况。

在仓库根目录重新打开看板可运行 `.local/quickstart/bin/python scripts/board.py`。已暂停且确认没有未决调用时，从原目录运行 `python3.12 scripts/start.py --resume RUN_ID`。新建任务会使用新的上下文。

## 协作机制

### 研究问题与答案版本

`/focus` 更新当前问题，保留原始目标。负责人用 `/done` 提交答案。每次[修订](../scripts/pool.py#L85-L124)都记录作者和所依据的版本。两人同时修改同一版答案时，系统保留两个分支，后续可以合并，也可以保留分歧。

### 直接交流，按需协商

研究员可以直接向原作者追问，也可以把发现分享给全队。以下操作由 Agent 自主选择。

| 想做什么 | 发给谁 | 系统如何处理 |
| --- | --- | --- |
| `@river 取消后有人补位吗？` | 指定同伴 | 原文进入对方收件箱，等待回复时释放执行位 |
| 直接写一条研究笔记 | 同任务团队 | 其他人下次工作时可见，可以沿用已有证据 |
| `request` 请求协助 | 任一成员 | 成员可拒绝，由创建该成员的负责人裁决 |
| `propose` 约定分工或接口 | 指定同伴 | 对方按提议编号 `accept` 或 `decline`，普通聊天不计作确认 |

### 交付后休眠，有追问再继续

负责人用 `hire` 创建成员，成为该成员的 Owner。其他负责人可以向成员提出需求。若成员拒绝，由 Owner 裁决。

| 生命周期 | 触发方式 | 之后会发生什么 |
| --- | --- | --- |
| 自动休眠 | 成员用 `/done` 交付 | 结果发给 Owner 和请求方。无待办时休眠，收到追问后沿用原会话 |
| 主动休眠 | Owner 对空闲成员执行 `sleep` | 新消息保留，等 Owner 执行 `wake` 才继续 |
| 退役 | Owner 用 `retire` 留下交接说明 | 已交付、已休眠且无未读消息或未决依赖时释放名额，旧 ID 不复用 |
| 任务结束 | 验收完成或明确终止 | 全员退出，结果与讨论转为只读 |

负责人交回结论后，验收前仍可接收追问。

### 会话、调度与缓存

- **独立会话**　单 Key 模式通过 OpenAI Agents SDK 调用 Responses API。每个 Agent 用独立的 `SQLiteSession` 保存本地历史，每次请求携带该会话的 `prompt_cache_key`。
- **并发调度**　文件锁保证每个任务只有一个调度器。线程池并行处理就绪成员，派工前检查预算。中断后结果未知的请求标记为 `uncertain`，等待核实。
- **实时看板**　点头像看谁创建了成员、谁提出了需求，以及每人用了多少 Token。缓存命中率按「缓存输入 ÷ 总输入」计算，分别显示全程和扣除首轮的结果。续接会话不保证命中缓存。

<details>
<summary>从命令行查看任务状态和通信记录</summary>

在原项目目录运行以下命令。把 `RUN_ID` 换成看板链接中 `#run=` 后的 32 位 ID。两条查询都不会调用模型。

```bash
RUN_ID="替换为运行ID"
.local/quickstart/bin/python scripts/flow.py --status "$RUN_ID"
.local/quickstart/bin/python scripts/flow.py --messages "$RUN_ID"
```

`handoff: true` 表示所有负责人都已交回结论，成员已休眠或退役，没有未读消息或未决请求。此时任务尚未封存。

</details>

[调度器源码](../scripts/pool.py) · [SDK 适配](../scripts/sdk_worker.py) · [用量统计口径](sdk.md#验收)

## 权限与数据

单 Key 模式使用官方 Agents SDK 和 OpenAI Responses API。负责人和成员共用你的 API 额度，各自保存会话。密钥只在进程内使用，不写入计划、会话或看板。请勿把密钥粘进研究问题、配置示例或提交记录。

研究材料会发给模型服务。任务记录默认保存在本机 `.codex/dual-source/tal-swarm-runs/`。看板仅监听回环地址，同机其他用户也可能访问，请勿暴露到公网。

单 Key 模式支持研究讨论、成员管理、交付与回放，默认不执行模型生成的代码。已有 Codex 桌面、私有通道和 Linux 沙箱的部署继续使用 [双通道配置](setup.md)，无需迁移历史。

## 开发与集成

| 入口 | 用途 |
| --- | --- |
| [使用说明](../skill/SKILL.md) | 在 Codex 中使用 `codex-swarm` Skill |
| [调度器](../scripts/pool.py) | 团队、交流、任务预算与状态恢复 |
| [SDK 与缓存](sdk.md) | 来源绑定、持久会话与 Token 统计 |
| [本地部署与测试](setup.md) | 运行库、沙箱、桌面桥接和回归测试 |
| [历史兼容](legacy/legacy-workflows.md) | 查阅旧任务的协议和操作边界 |
