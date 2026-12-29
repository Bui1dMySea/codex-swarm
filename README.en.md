<p align="center"><a href="README.md">简体中文</a> · <strong>English</strong></p>

<h1 align="center"><img src="docs/media/fox.svg" alt="" width="44" height="44" align="middle"> codex-swarm</h1>
<p align="center"><strong>Multi-agent research teams that work in parallel and share what they learn.</strong></p>
<p align="center"><a href="docs/quickstart.md">User guide</a> · <a href="examples/openai.json">Example plan</a> · <a href="docs/board.md">Dashboard</a> · <a href="docs/sdk.md">SDK and caching</a></p>

<a href="https://cdn.jsdelivr.net/gh/Bui1dMySea/codex-swarm@de00a30/docs/media/codex-swarm.mp4"><img src="docs/media/preview.webp" width="100%" alt="Play the demo in Chinese. No-shows fell by half. Did more people get a seat?"></a>

## 🚀 Quick Start

You'll need Git, Python 3.12 with `venv`, and an [OpenAI API key](https://platform.openai.com/api-keys). Use Linux, macOS, or WSL.

**1. Clone the repository**

```bash
git clone https://github.com/Bui1dMySea/codex-swarm.git
cd codex-swarm
```

**2. Start the team**

```bash
python3.12 scripts/start.py
```

The first run installs dependencies automatically. At the `OpenAI API Key` prompt, paste your key and press Enter. The terminal hides your input. Standard API charges apply.

**3. Open the [live dashboard](http://127.0.0.1:8642/)**

Click an avatar to check progress or a line between two agents to read their conversation. When the run finishes, the terminal prints the results.

To [preview the plan](docs/quickstart.md#快速开始) without a key or API charges, run `python3.12 scripts/start.py --dry-run`. To [run your own task](docs/quickstart.md#换成自己的问题), copy the [example plan](examples/openai.json), edit the goals, and pass the file with `--plan`.

The dashboard, example plan, and linked guides are in Chinese.

## 🧭 Architecture

One `codex session` can oversee multiple tasks at once. Each task has its own leads, shared member pool, messages, and budget.

```text
                                 user
                                   │
                             codex session
                                   │
                  ┌────────────────┴────────────────┐
                Task A                            Task B
                  │                                 │
           ┌──────┴──────┐                   ┌──────┴──────┐
        Lead A1    ↔   Lead A2            Lead B1    ↔   Lead B2
           └──────┬──────┘                   └──────┬──────┘
                  │                                 │
         Shared member pool A              Shared member pool B
       ┌──────────┼──────────┐           ┌──────────┼──────────┐
    Member 1 ↔ Member 2 ↔ Member 3    Member 1 ↔ Member 2 ↔ Member 3
       └──────────┬──────────┘           └──────────┬──────────┘
                  │                                 │
                  └────────────────┬────────────────┘
                                   │
                              codex-swarm
           Scheduling · Messaging · Revision history · Dashboard
                                   │
                           OpenAI Agents SDK
```

### Roles and permissions

| Layer | Responsibility | Scope and limits |
| --- | --- | --- |
| **`user`** | Sets the question, success criteria, and budget. | Chooses leads and models, grants permissions, and can stop the task. |
| **`codex session`** | Creates tasks, resolves blockers, reviews results, and reports back. | Can inspect all team records, pause tasks, and put leads to sleep or wake them. Communicates only with leads and cannot assign work directly to members. |
| **Task** | Keeps a separate goal, roster, sessions, messages, and budget. | Agents share resources within a task. They cannot message or borrow members from another task. |
| **Lead** | Owns a research question and can change direction as evidence emerges. | Leads stay fixed for the life of the task. They can create members and request help from any member in the task. Only a member's creator can reassign or retire them. |
| **Shared member pool** | Lets leads share expertise across research questions. | Up to 50 members per task, including sleeping members. Leads and retired members do not count toward the limit. |
| **Member** | Investigates, challenges assumptions, contributes evidence, and delivers findings. | Can contact peers and decline requests. Cannot create or manage agents or contact the `codex session` directly. |
| **`codex-swarm`** | Validates actions, schedules work, stores revisions, and displays progress. | Enforces ownership and budget limits. Messages cannot grant permissions. |
| **OpenAI Agents SDK** | Runs model calls, resumes sessions, and reports usage. | Uses the configured model connection. The scheduler controls permissions and agent lifecycles. |

**Single-key mode** works without a separate `codex session`. Set the goal and budget in the plan and review results in the terminal.

## ✨ Features

- **Dynamic teams** — Leads recruit members as needed, adjust assignments, and share expertise within a task.
- **Direct communication** — Leads and members can ask follow-up questions, share evidence, and agree on a division of work without a relay.
- **Shared research** — Agents revise questions and conclusions together. Version history preserves earlier findings and competing explanations.
- **Persistent sessions** — Each agent has its own context. Members sleep after handing off their work and can resume the same conversation when a follow-up arrives.
- **[Project library and workflows](docs/workspace.md)** — Pin reviewed results, share guidance with selected leads, and trigger repeatable plans from local events or timers.
- **Parallel scheduling** — Run multiple tasks concurrently with independent rosters, messages, and budgets.
- **Live dashboard** — See who owns each assignment, follow status changes, replay conversations, and inspect token usage per agent.
- **Prompt caching** — Track cache hits per agent. In a [dual-provider benchmark](docs/cache-benchmark.md) with 3 agents and 35 requests, **94.46%** of input tokens were cached across the full run, or **97.02%** excluding each agent's first request.

## 💬 Contact Me

[@Bui1dMySea](https://github.com/Bui1dMySea) · [GitHub Issues](https://github.com/Bui1dMySea/codex-swarm/issues)

## 📄 License

[MIT](LICENSE) © 2026 Bui1dMySea
