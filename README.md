<h1 align="center"><img src="docs/media/fox.svg" alt="" width="44" height="44" align="middle"> codex-swarm</h1>
<p align="center">用一个 OpenAI API Key 组建 AI 研究团队，在看板上实时查看分工、讨论和研究结论。</p>
<p align="center"><a href="docs/quickstart.md">使用指南</a>　·　<a href="examples/openai.json">示例计划</a>　·　<a href="docs/board.md">协作看板</a>　·　<a href="docs/sdk.md">SDK 与缓存</a></p>

<a href="https://cdn.jsdelivr.net/gh/Bui1dMySea/codex-swarm@de00a30/docs/media/codex-swarm.mp4"><img src="docs/media/preview.webp" width="100%" alt="爽约少了一半，空座呢？点击播放 codex-swarm 有声演示"></a>

<p align="center"><a href="https://cdn.jsdelivr.net/gh/Bui1dMySea/codex-swarm@de00a30/docs/media/codex-swarm.mp4">▶ 爽约少了一半，空座呢？</a> · 24 秒 · 真实看板，模拟案例</p>

## 🚀 Quick Start

**图书馆只有一次试点机会，怎么判断预约提醒有没有用？** 用这个问题跑一轮，看看两位研究员各自会怎么设计实验。

### 1. 预览团队（免费）

在 Linux、macOS 或 WSL 上准备 Git 和 Python 3.12（含 `venv`）。

```bash
git clone https://github.com/Bui1dMySea/codex-swarm.git
cd codex-swarm
python3.12 scripts/start.py --dry-run
```

首次运行会自动安装依赖。预览不需要密钥，也不会调用模型。输出中的 `capacity: 2` 表示两位负责人之外，还可以增派两名成员。

| 负责人 | 研究方向 |
| --- | --- |
| 川流 · `river` | 设计一次小规模试点，判断是否值得推广提醒 |
| 松果 · `pine` | 找出爽约率下降的其他原因，设计能区分它们的验证方法 |

### 2. 启动研究

```bash
python3.12 scripts/start.py
```

按提示粘贴 [OpenAI API Key](https://platform.openai.com/api-keys)，终端会隐藏输入。已设置 `OPENAI_API_KEY` 时会直接启动。示例全队共享 **12 次请求、300 秒**的调度预算，按实际 API 用量计费。

打开 [实时看板](http://127.0.0.1:8642/)，点头像看当前工作，点连线读双方对话。运行结束后，终端会打印本次看板链接、请求次数和每位负责人的结论或状态。

> 两人可以直接交流，也可以独立交付。示例只设计试点，单 Key 模式不会执行模型生成的代码。

<details>
<summary><strong>3. 换成自己的研究问题</strong></summary>

把[示例计划](examples/openai.json)复制到 Git 忽略的本地目录。

```bash
mkdir -p .local
cp examples/openai.json .local/plan.json
```

修改 `title`、总目标 `goal` 和各负责人的 `leads[].goal`。例如研究搜索改版时，可以让一人判断用户是否更快找到答案，另一人调查点击率上升是否来自展示位置变化。

```bash
python3.12 scripts/start.py --plan .local/plan.json --dry-run
python3.12 scripts/start.py --plan .local/plan.json
```

用 `member_limit` 限制增员，设为 `0` 就只运行负责人。用 `max_calls` 和 `seconds` 控制预算。模型会收到计划中的研究材料，密钥请留在终端或环境变量里。

</details>

## 🧭 Architecture

每个任务独立管理成员、消息、会话和预算。以接入 Codex 桌面后并行研究两个问题为例。

```text
                            user
                              │
                        codex session
                     目标 · 预算 · 验收
                              │
               ┌──────────────┴──────────────┐
        任务 A · 预约提醒               任务 B · 搜索改版
               │                             │
        ┌──────┴──────┐               ┌──────┴──────┐
     试点设计   ↔   偏差分析          效果评估   ↔   成本分析
        └──────┬──────┘               └──────┬──────┘
               │                             │
          共享成员池 A                   共享成员池 B
       分组设计 ↔ 补位分析              样本分层 ↔ 延迟分析
               │                             │
               └──────────────┬──────────────┘
                              │
                         codex-swarm
            任务调度 · 消息路由 · 版本记录 · 实时看板
                              │
                      OpenAI Agents SDK
```

每个研究方向由一位固定负责人带队。`codex session` 只与负责人交流，同一任务内的负责人和成员可以直接沟通。单 Key 模式下，目标和预算写在计划中，结果直接交回终端。

## ✨ Features

### 让一次追问改变研究方向

> **川流**　提醒之后，爽约的人少了一半。
>
> **松果**　如果只是提前取消了呢？空座真的少了吗？

短片里的模拟试点有 20 个座位。原来 4 人爽约，后来 2 人爽约、2 人提前取消，却没人补位。**两次都只有 16 人入座。** 团队于是把主要指标从爽约率改成了实际入座率。

`/focus` 更新当前问题，保留原始目标。负责人用 `/done` 提交答案。每次[修订](scripts/pool.py#L85-L124)都记录作者和所依据的版本。两人同时修改同一版答案时，系统保留两个分支，后续可以合并，也可以保留分歧。

### 直接交流，按需协商

研究员可以直接向原作者追问，也可以把发现分享给全队。以下操作由 Agent 自主选择。

| 想做什么 | 发给谁 | 系统如何处理 |
| --- | --- | --- |
| `@river 取消后有人补位吗？` | 指定同伴 | 原文进入对方收件箱，等待回复时释放执行位 |
| 直接写一条研究笔记 | 同任务团队 | 其他人下次工作时可见，可以沿用已有证据 |
| `request` 请求协助 | 任一成员 | 成员可拒绝，由创建该成员的负责人裁决 |
| `propose` 约定分工或接口 | 指定同伴 | 对方按提议编号 `accept` 或 `decline`，普通聊天不计作确认 |

### 交付后休眠，有追问再继续

负责人用 `hire` 创建成员，并成为该成员唯一的 Owner。任何同事都能提需求，只有 Owner 能改派任务或控制成员去留。

| 生命周期 | 触发方式 | 之后会发生什么 |
| --- | --- | --- |
| 自动休眠 | 成员用 `/done` 交付 | 结果发给 Owner 和请求方。无待办时休眠，收到追问后沿用原会话 |
| 主动休眠 | Owner 对空闲成员执行 `sleep` | 新消息保留，等 Owner 执行 `wake` 才继续 |
| 退役 | Owner 用 `retire` 留下交接说明 | 已交付、已休眠且无未读消息或未决依赖时释放名额，旧 ID 不复用 |
| 任务结束 | 验收完成或明确终止 | 全员退出，结果与讨论转为只读 |

每个任务最多 **50 名在册成员**，含休眠成员，不含负责人。负责人交回结论后，验收前仍可接收追问。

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

[调度器源码](scripts/pool.py) · [SDK 适配](scripts/sdk_worker.py) · [用量统计口径](docs/sdk.md#验收)

## 💬 Contact Me

[@Bui1dMySea](https://github.com/Bui1dMySea) · [GitHub Issues](https://github.com/Bui1dMySea/codex-swarm/issues)

## 📄 License

[MIT](LICENSE) © 2026 Bui1dMySea
