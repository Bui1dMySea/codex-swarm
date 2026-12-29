# Agent 连接与缓存审计

## 公开版单 Key 模式

[启动入口](../scripts/start.py) 使用 [示例计划](../examples/openai.json)。`source=openai_api` 明确选择 OpenAI Responses API。负责人和成员都使用同一来源、同一 GPT-5 mini 快照及计划指定的推理强度，不依赖桌面或 TAL。密钥只经隐藏输入或 `OPENAI_API_KEY` 传入。

每人独享 SQLite 历史和缓存键。新任务不复用其他任务的历史。API 模式不能混入桌面角色，不执行本机生成代码，也不会根据环境变量自动切换已有任务。

## 已有桌面双通道

一休保持桌面原会话。项目目录下由 `$SWARM_ROOT/scripts/flow.py` 创建的新运行共用官方 Agents SDK 的 Agent 和 Runner。权限、角色、额度和可选模型仍由既有派工规则约束。每次 Runner 最多处理一个模型动作，工具和生命周期由原调度器验证并执行。

| 来源 | 连接和会话 | 适用范围 |
|---|---|---|
| OpenAI | SDK 自定义 Model 通过个人 Codex App Server 登录，沿用持久线程和服务端压缩 | 按计划指定的负责人 |
| TAL | SDK OpenAIResponsesModel 走个人 TAL 网关，SQLiteSession 管理独立本地历史 | 选用 Sol 的负责人 |
| TAL | SDK 自定义 Model 走原 TAL Codex 连接，沿用持久线程 | 选用 Flash、Terra 的负责人及 Flash 成员 |

## 桌面成员池的来源绑定

在原项目目录对新计划执行 `--dry-run`，检查 `agent_runtime=sdk`、`leads` 中每人的 `source` 和 `model`、统一的 `openai_effort`、`member=tal/flash/max` 及 `capacity`。预览校验计划，不调用模型，也不证明账号可用。

`pool.ask` 每次按原计划写入每位 Agent 独立的 `.actors/<ID>/.sdk-sources.json`。会话位于该角色的 `.owner` 目录。SDK 路由取决于来源和模型能力。不能借恢复操作切换模型、复用其他角色的历史或更换主会话渠道。

成员池固定使用 SDK，Responses 上下文策略为 `dialogue`。旧版预览字段 `sdk_sources`、`models` 和环境变量 `TAL_SWARM_OPENAI_MODEL`、`TAL_SWARM_RUNTIME`、`TAL_SWARM_CONTEXT` 不作为成员池配置入口。旧运行按其快照核查。

Codex 连接续用持久线程。Responses 连接按运行和角色隔离 SQLite 历史与缓存键，`store=false` 时仍发送历史。续接表示沿用历史，不能据此推断服务端缓存命中。核对实际用量时，按人分别计算，不用任务平均值替代个人结果。

## 验收

- `--status RUN_ID` 的 sessions 按人给出 usage、first_usage、last_usage、turns、metered 和 cache。协作现场点负责人或成员查看来源、首轮、全程和续接。目标为每位 Agent 全程命中率 ≥90%。首轮可能命中已有前缀，对照时先核对起点；不同会话不共享身份，不保证网关缓存独占。记录不完整时 target_met 为 null。
- 全程命中率为 sum(cachedInputTokens) / sum(inputTokens)，保留冷启动。续接按人扣除首轮的分子与分母。没有续接则报暂无。累计输入减累计缓存为未缓存输入，另列输出。两端单价、任务质量和输出量不明时不能推断账单。
- 按同一任务和成员比较各版本完整执行，轮数变化也保留。不要将不同来源相减后当作实测收益。短任务未达标只作如实报告，不为指标延长会话或扩大上下文。
- 各 SDK 角色的 .usage.jsonl 仅记录启用时起的轮次和计数，完整累计数以检查点为准。诊断时同时核对输入增长、丢失的旧前缀、上下文轮换、空闲间隔与模型路由。

## 依赖

运行库在 `$SWARM_WORKSPACE/.codex/dual-source/tal-swarm-runtime/sdk-0.30.0`，依赖清单在 `$SWARM_ROOT/requirements-sdk.txt`。适配器覆盖 SDK 的 _fetch_response 获取原始用量并验模型。升级前跑`scripts/test/test_sdk_worker.py` 和真实隔离续接。禁止将个人凭据、SQLite 或消息正文上传到诊断日志。
