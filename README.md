<p align="center"><strong>简体中文</strong> · <a href="README.en.md">English</a></p>

<h1 align="center"><img src="docs/media/fox.svg" alt="" width="44" height="44" align="middle"> codex-swarm</h1>
<p align="center"><strong>多 Agent 高效协作 Swarm</strong></p>
<p align="center"><a href="docs/quickstart.md">使用指南</a>　·　<a href="examples/openai.json">示例计划</a>　·　<a href="docs/board.md">协作看板</a>　·　<a href="docs/sdk.md">SDK 与缓存</a></p>

<a href="https://cdn.jsdelivr.net/gh/Bui1dMySea/codex-swarm@de00a30/docs/media/codex-swarm.mp4"><img src="docs/media/preview.webp" width="100%" alt="爽约少了一半，空座呢？点击播放 codex-swarm 有声演示"></a>

## 🚀 Quick Start

准备 Git、Python 3.12（含 `venv`）和 [OpenAI API Key](https://platform.openai.com/api-keys)。支持 Linux、macOS 和 WSL。

**1. 克隆项目**

```bash
git clone https://github.com/Bui1dMySea/codex-swarm.git
cd codex-swarm
```

**2. 启动团队**

```bash
python3.12 scripts/start.py
```

首次运行会自动安装依赖。按提示粘贴密钥并回车，输入时不会显示字符。运行示例按 API 用量计费。

**3. 打开 [实时看板](http://127.0.0.1:8642/)**

点头像看工作进度，点连线读对话。运行结束后，在终端查看结果。

[换成自己的任务 →](docs/quickstart.md#换成自己的问题) · [无密钥预览 →](docs/quickstart.md#快速开始)

## 🧭 Architecture

一个 `codex session` 可同时管理多个任务。每个任务有自己的负责人和共享成员池，成员、消息和预算互相隔离。

```text
                                 user
                                   │
                             codex session
                                   │
                  ┌────────────────┴────────────────┐
                任务 A                            任务 B
                  │                                 │
           ┌──────┴──────┐                   ┌──────┴──────┐
       负责人 A1   ↔   负责人 A2           负责人 B1   ↔   负责人 B2
           └──────┬──────┘                   └──────┬──────┘
                  │                                 │
             共享成员池 A                       共享成员池 B
         ┌────────┼────────┐               ┌────────┼────────┐
      成员 A1 ↔ 成员 A2 ↔ 成员 A3         成员 B1 ↔ 成员 B2 ↔ 成员 B3
         └────────┬────────┘               └────────┬────────┘
                  │                                 │
                  └────────────────┬────────────────┘
                                   │
                              codex-swarm
                 任务调度 · 消息路由 · 版本记录 · 实时看板
                                   │
                           OpenAI Agents SDK
```

### 分层与权限

| 层级 | 负责什么 | 权限边界 |
| --- | --- | --- |
| **`user`** | 定义问题、成功标准和资源预算 | 决定授权范围、负责人和模型，保留停止任务的决定权 |
| **`codex session`** | 创建任务、处理阻塞、验收和报告 | 可查全队记录、暂停任务、休眠或唤醒负责人。只与负责人通信，不能直接给成员派工 |
| **任务** | 隔离目标、名册、会话、消息和预算 | 同一任务内共享资源。不同任务不能互发消息或借用成员 |
| **负责人** | 各自对一个完整研究方向负责，根据证据调整路线 | 启动后人选固定。可创建成员、向任意同任务成员提需求，只有创建者能改派或退役自己的成员 |
| **共享成员池** | 让同一任务的多个方向复用专业能力 | 每个任务最多 50 名在册成员，休眠计入，负责人和已退役成员不计入 |
| **成员** | 自主探索、质疑、补证和交付 | 可跨方向联系同伴、拒绝需求。不能增员、控制他人或越级联系 `codex session` |
| **`codex-swarm`** | 校验动作、分配执行机会、保存版本和展示进展 | 执行归属和预算限制。收到消息不会获得额外权限 |
| **OpenAI Agents SDK** | 执行模型调用、续接会话、返回用量 | 通过配置的模型连接工作，团队权限和生命周期由调度器控制 |

**单 Key 模式**可独立运行。目标与预算写在计划里，结论交回终端，无需额外启动 `codex session`。

## ✨ Features

- **自主组队**　负责人按需创建成员、调整分工，同一任务内跨组共享成员。
- **直接交流**　负责人和成员可以互相追问、补充证据、协商分工，无需中转。
- **共同研究**　研究问题和结论可持续修订，保留历史版本和并行观点。
- **持久会话**　每个 Agent 独享上下文，交付后自动休眠，收到追问可接续原会话。
- **[项目库与工作流](docs/workspace.md)**　按版本复用验收成果，给指定负责人分配带教模板，按事件或定时计划启动任务。
- **并发调度**　多个任务可并行运行，各自独立管理成员、消息和预算。
- **实时看板**　可视化展示分工、状态和消息流，支持双人对话回放与逐人用量统计。
- **缓存复用**　按 Agent 统计输入缓存命中率。[双通道实测](docs/cache-benchmark.md)中，3 位 Agent 共 35 次请求，团队全程命中率 **94.46%**，去掉各自首轮后为 **97.02%**。

## 💬 Contact Me

[@Bui1dMySea](https://github.com/Bui1dMySea) · [GitHub Issues](https://github.com/Bui1dMySea/codex-swarm/issues)

## 📄 License

[MIT](LICENSE) © 2026 Bui1dMySea
