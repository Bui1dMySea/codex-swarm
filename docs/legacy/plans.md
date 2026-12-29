# codex-swarm 计划和恢复

> **仅供旧运行核查与恢复。** 沿用原 ID、原授权和快照，已封存的只读。以下新建示例及配额属于旧版。新任务请按 [固定负责人和任务成员池](../../skill/SKILL.md#启动与核对) 使用一份含 `leads` 的计划。

从目标项目目录运行 `$SWARM_ROOT/scripts/flow.py`。标准输入是单个 JSON 对象。新计划会以私有权限保存原始材料和回复，先脱敏。

持续研发、成员互发消息和跨会话返工见[团队计划](team.md)。下文介绍普通计划。

## 两种写法

模板用 `{"mode":"review","task":"需求、原始材料和验收标准"}`。可选 `review`、`challenge`、`development`、`sandbox`，全部默认走 Flash，推理档位为 Max。若需指定角色、难度或自定义依赖，使用 `tasks`，不与模板混用。

以下小样本仅演示预演语法。实际工作中这类简单统计由一休直接完成。下游只接收直接依赖项的回答，不继承其他回复或上游任务原文。需要原始材料时显式放进当前 `task`。

```bash
FLOW=$SWARM_ROOT/scripts/flow.py
"$FLOW" --dry-run <<'JSON'
{
  "title": "两批检索命中率核算",
  "parallel": 2,
  "retries": 1,
  "timeout": 120,
  "tasks": [
    {"id":"a","task":"甲组命中 6/10。只列命中数和样本数。"},
    {"id":"b","task":"乙组命中 18/20。只列命中数和样本数。"},
    {"id":"merge","needs":["a","b"],"role":"synthesize","task":"两组样本互斥。按样本合并，给出分子、分母和比率。"}
  ]
}
JSON
```

去掉 `--dry-run` 即发起真实请求。计划先校验所有节点，拒绝重复 ID、未知依赖、环路、额外字段和无理由的高难度模型。按依赖和配额派工，执行位一释放就按剩余路径工作量补位。预演的 waves 是静态分组。详见[派工算法与带队示例](dispatch.md)。

| 字段 | 含义 |
|---|---|
| 顶层 `series` | 连续派工必填，单次独立任务可省略。最多 60 个可打印字符。续批从上一批计划或看板 API 逐字复制，在同一工作目录下按创建时间关联 |
| 顶层 `sandbox_repairs` | 仅单文件沙箱生效。新任务默认 2，取值 0 至 2。每个任务累计最多追加指定次数的 Flash Max 修复调用，暂停后保留剩余次数。旧计划未记录该字段时仍按 0 执行 |
| 顶层 `title` | 看板中的批次名，最多 100 个字符，普通计划和模板都支持。系列内统一为 `系列名｜批次目标` |
| `id`、`task` | 必填。ID 由 1 至 64 个英文字母、数字、下划线或短横线组成。任务需包含材料 |
| `needs` | 上游 ID 数组，默认空。要盲评时各评审只依赖同一原始材料，彼此不依赖 |
| `role` | 默认 `analyze`。可选 `derive`、`diagnose`、`experiment`、`propose`、`critique`、`revise`、`patch`、`spec`、`quality`、`synthesize` |
| `difficulty`、`work_units` | 难度可填 `standard`、`deep`、`hard`。相对工作量为正整数，独立于模型和时间预算 |
| `model`、`hard_reason` | 默认 `flash`。仅特别难的节点用 `sol` 或 `terra`，且需逐项说明难点。工具校验理由非空，难度由一休判断 |
| `parallel` | 整个计划并发 1 至 40，默认 40。各运行共用 Flash 20、Sol 10、Terra 10 个模型名额。持久团队的成员数上限为 25 |
| `timeout`、`retries` | 单次请求限时 10 至 3600 秒，默认 600。明确可重试错误额外重试 0 至 2 次，默认 1 次 |

## 查结果和恢复

```bash
FLOW=$SWARM_ROOT/scripts/flow.py
"$FLOW" --status "$RUN_ID"
"$FLOW" --resume "$RUN_ID"
```

`RUN_ID` 使用首次运行输出的 32 位 ID。在原工作目录操作，状态保存在 `$SWARM_WORKSPACE/.codex/dual-source/tal-swarm-runs/<RUN_ID>/`。每项的 `<id>.json` 包含状态、尝试次数和成功回复。不要手改记录。

- 退出码 0 表示命令成功。执行模式下 1 表示仍有未完成项，2 表示输入、锁或运行环境错误，3 表示派工暂停。名额忙时保留 ID，稍后续跑，不能换渠道。
- 同一运行只能有一个执行者。`--resume` 跳过 `done`，重试 `failed` 并调度可运行的 `pending`。失败依赖会阻塞对应下游，独立分支仍可继续。
- 连接被拒或明确的服务端临时失败会按配置重试。超时、连接中断或上次遗留的 `running` 可能已计费。先核实原运行已结束且没有已保存结果。Flash 已获准在预算内恢复。其他模型须先确认重复请求成本。仅确认重发范围后使用 `--resume "$RUN_ID" --retry-uncertain`。
- 若材料、依赖或代码版本已变，使用新计划。恢复沿用旧计划和已完成的证据，不会自动重新读代码。

## 沙箱修复

在工作区从命令行运行 `"$FLOW" --sandbox-slots 40` 可设置共享并发上限。允许 1 至 40，当前配置为 40，缺少配置时回退到 2。配置保存到个人 TAL 运行目录，Linux 和 WASI 共用。该命令单独执行，不发模型请求。预演输出 `sandbox_slots` 显示当前值。降低容量时已启动的进程继续执行，新测试在可用位置排队。单个位置可以执行一整套测试。这个设置与 `parallel`、模型额度、宿主训练并行数相互独立。

以下是可预演的最小例子。真实任务先由一休确定函数签名、验收用例、模型和代码披露范围。模型只返回 JSON 候选文件，不能向宿主发命令。

```json
{
  "title": "示例 · 修复计分偏移",
  "mode": "sandbox",
  "task": "score(x) 应返回 x 加一，保持函数名和输入不变。",
  "sandbox": {
    "file": "score.py",
    "source": "def score(x):\n    return x - 1\n",
    "function": "score",
    "cases": [
      {"name": "零值", "args": [0], "expected": 1},
      {"name": "负数", "args": [-3], "expected": -2}
    ]
  }
}
```

- `mode=sandbox` 只派一个 Flash。使用 `mode=development` 附上同样的 `sandbox` 时，修复通过后才派两项独立评审。显式 `tasks` 可在任意 `role=patch` 节点使用此字段，适合多分支并行。省略该字段的旧计划继续只读。
- 只传源码文本，文件名为简单的 `.py` 名称。单文件 32 KiB 以内，1 至 200 个 JSON 用例合计 64 KiB 以内。调用为 `function(*args)`，返回值按 JSON 比对。首轮提供前 3 个用例。重试可附上一版差异与失败摘要，所有材料均须脱敏。
- `--dry-run` 校验结构、运行时文件和依赖。正常执行直接读标准输入。使用 `--start-paused` 只建记录，等看板继续或用命令行 `--resume`。看板暂停阻止该运行发出新任务，已发出的任务继续完成。浏览器关闭不会中止已提交的调度。
- 看板重试只重发选中节点，随后调度就绪的等待项。其他失败、结果未知和已成功的节点不会被一起重发。上次结果未知时先查账单，确认可以承担重复计费再操作。命令行 `--resume` 仍按上方批量恢复语义处理。
- `validation` 包含补丁、基线与候选的通过数、用例细节和用时。工作副本、差异文件位于 `$SWARM_WORKSPACE/.codex/dual-source/tal-swarm-runs/<RUN_ID>/.sandbox/<任务 ID>/<尝试次数>/`。历次记录保存在该运行的 `.attempts` 子目录。
- 沙箱运行时位于 `$SWARM_WORKSPACE/.codex/dual-source/tal-swarm-runtime/`。使用 Wasmtime 和 CPython 3.14 WASI，与 Linux 项目测试共享并发名额，超出排队。每个实例线性内存上限 192 MiB、指令预算 30 亿单位，单次验证子进程超时 50 秒。仅可信写入步骤可以写副本，执行原版与候选时只读挂载。无宿主凭据、任意 Shell、GPU、原生扩展或业务目录挂载。
