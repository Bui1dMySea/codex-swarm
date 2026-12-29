<h1 align="center">codex-swarm</h1>
<p align="center">给 AI 团队一个问题，看他们如何分工、质疑、改变方向。</p>

<a href="https://cdn.jsdelivr.net/gh/Bui1dMySea/codex-swarm@de00a30/docs/media/codex-swarm.mp4"><img src="docs/media/preview.webp" width="100%" alt="爽约少了一半，空座呢？点击播放 codex-swarm 有声演示"></a>

<p align="center"><a href="https://cdn.jsdelivr.net/gh/Bui1dMySea/codex-swarm@de00a30/docs/media/codex-swarm.mp4">▶ 爽约少了一半，空座呢？</a> · 24 秒 · 真实看板，模拟案例</p>

## Quick Start

在 Linux、macOS 或 WSL 上在 Linux、macOS 或 WSL 上在 Linux、macOS 或 WSL 上准备 Python 3.12 和一枚 [OpenAI API Key](https://platform.openai.com/api-keys)。

```bash
git clone https://github.com/Bui1dMySea/codex-swarm.git
cd codex-swarm
python3.12 scripts/start.py
```

按提示输入密钥，打开 [实时看板](http://127.0.0.1:8642/)。示例按 API 用量计费，最多 12 次请求。[换成你的问题 →](docs/quickstart.md#换成自己的问题)

## Architecture

```text
                                你
                                │
                               一休
                   制定目标 · 授权资源 · 最终决策
                                │
                ┌───────────────┴───────────────┐
          任务 A · 负责人                  任务 B · 负责人
                │                               │
        ┌───────┼───────┐                ┌──────┴──────┐
        知衡 ↔ 星河 ↔ 砺真                观澜    ↔    启明
        └───────┬───────┘                └──────┬──────┘
                │                               │
           共享成员池 A                     共享成员池 B
      ┌─────────┴─────────┐           ┌─────────┴─────────┐
      │  a ←──→ b ←──→ c  │           │  f ←──→ g ←──→ h  │
      │  ↕   ╲  ↕  ╱   ↕  │           │  ↕   ╲  ↕  ╱   ↕  │
      │  d ←──→ e ←──→ …  │           │  i ←──→ j ←──→ …  │
      └─────────┬─────────┘           └─────────┬─────────┘
            最多 50 人                       最多 50 人
                └───────────────┬───────────────┘
                                │
                           codex-swarm
         生命周期 · 任务通信 · 资源调度 · 研究记录 · 实时看板
                                │
                        OpenAI Agents SDK
```

## Features

- **自主组队**　负责人按需创建成员。同一任务内自由交流，不同任务彼此隔离。
- **共同研究**　每个人都能提出反例，追问原作者，修订研究方向。
- **实时看板**　点开连线，回放改变研究方向的那次对话。
- **独立会话**　休眠后接着研究，逐人查看 Token 用量和缓存命中率。

## Contact Me

[@Bui1dMySea](https://github.com/Bui1dMySea) · [GitHub Issues](https://github.com/Bui1dMySea/codex-swarm/issues)

## License

[MIT](LICENSE) © 2026 Bui1dMySea
