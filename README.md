# codex-swarm

在 Codex 里组织一项持续研究。负责人围绕同一个问题提出假设、共享发现、追问证据，也可以独立交付。看板能回放讨论、查看每个人的研究结论和缓存用量。原有 Skill 和命令仍叫 `tal-swarm`。

## 本地预览

在 Linux 上使用 Python 3.12。以下命令从仓库根目录执行。默认把仓库本身作为工作区，预览计划不调用模型。

```bash
export SWARM_ROOT="$PWD"
python3.12 -m venv .venv
export SWARM_PYTHON="$SWARM_ROOT/.venv/bin/python"
"$SWARM_PYTHON" -m pip install -r requirements.txt
"$SWARM_PYTHON" scripts/flow.py --dry-run < examples/plan.json
"$SWARM_PYTHON" scripts/board.py --serve
```

打开 [本地看板](http://127.0.0.1:8642/)。新工作区没有历史任务。服务只监听回环地址，本机其他用户也可能访问，勿将含研究记录的看板对外开放。

## 接入已有工作区

1. 参考 [config.example.toml](config.example.toml) 在仓库根目录创建 `config.local.toml`。将 `workspace` 指向原工作区绝对路径。计划和控制命令在工作区内的目标项目目录执行。
2. 运行、看板摘要和运行库分别保存在工作区的 `.codex/dual-source/` 下的 `tal-swarm-runs`、`tal-swarm-board` 和 `tal-swarm-runtime`。保留这些目录，先用 `--teams` 和 `--status RUN_ID` 核对记录。已封存任务只读。
3. 按 [Skill 使用说明](skill/SKILL.md) 指定负责人和来源，先预览。使用 Skill 时可让技能目录 `tal-swarm` 指向本仓库的 `skill/`，并设置上述两个环境变量。团队的创建、暂停、恢复和封存都走 `scripts/flow.py`。

## 实际运行的依赖

仓库包含调度、SDK 适配、沙箱代码和看板。账号、模型权限、宿主连接、运行记录和二进制运行库由使用者单独准备。只有预览和空看板可直接按上面的步骤运行。

在新工作区设置 `SWARM_WORKSPACE`，使其与配置中的 `workspace` 一致。已有运行库请先核对版本，避免覆盖。

```bash
export SWARM_WORKSPACE="${SWARM_WORKSPACE:-$SWARM_ROOT}"
runtime="$SWARM_WORKSPACE/.codex/dual-source/tal-swarm-runtime"
mkdir -p "$runtime"
"$SWARM_PYTHON" -m pip install --target "$runtime/sdk-0.30.0" -r "$SWARM_ROOT/requirements-sdk.txt"
```

| 能力 | 宿主需要提供 |
| --- | --- |
| OpenAI | 在 `.codex/dual-source` 下准备已登录的 `openai/`、模型目录 `openai/models_cache.json` 和可执行的 `openai-cli`。使用个人 Codex App Server |
| TAL | 授权的 Codex 服务与工作区 `.codex/app-server-control/app-server-control.sock`。直连适配器仅用于受信的内部网络，另需 `dig`、本机网关和 DNS 配置，以及匹配的私有 `.codex/config.toml`。不同来源不自动回退 |
| Linux 实验 | 受控 Linux 主机、具备隔离能力的特权引导环境和 Python 3.12。首次在受信解释器中运行 `scripts/prepare_linux.py` 构建只读测试库。研究任务另需 NumPy、PyTorch。不要在个人主机直接以特权身份运行不受信代码 |
| 旧版 WASI | 另备运行库中的 `cpython/python.wasm`、Python 3.14 标准库和 `py/wasmtime` |
| 桌面通知 | `integrations/codex/` 提供会话过滤和事件唤醒模块，由宿主桥接程序加载并注入 RPC、连接和忙闲状态。桌面桥接、可选的业务扩展及登录凭据不随仓库发布 |

## 验证与文档

```bash
"$SWARM_PYTHON" -m pytest -q scripts/test/test_pool.py -k 'member_rights or concurrent_capacity_and_isolation'
node integrations/codex/test/swarm-visibility.cjs
node integrations/codex/test/swarm-wake.cjs
```

完整 `python -m pytest` 需准备上述运行库、模型目录和隔离环境。使用专门的测试工作区。浏览器验收脚本另需 Playwright 和 Chromium，部分旧版回放检查要用本机样本 ID，见 [看板说明](docs/board.md)。

[角色与命令](skill/SKILL.md) · [双来源与缓存](docs/sdk.md) · [历史运行兼容](docs/legacy/legacy-workflows.md)
