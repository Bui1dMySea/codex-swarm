# 项目库与工作流

在同一个项目目录中操作。先将 `SWARM_ROOT` 设为仓库绝对路径，将 `P` 设为已安装项目依赖的 Python 3.12 解释器。看板从所选任务定位项目，左侧「项目库」列出成果、带教模板与工作流。右侧「本次引用」显示固定版本、接收人和来源任务。

## 选择哪些经验可以复用

任务默认不读任何旧会话。项目由工作目录的真实路径确定，同名目录各自独立。符号链接指向同一真实目录时属于同一项目。移动项目目录不会自动迁移项目库。

```bash
W="$SWARM_ROOT/scripts/workspace.py"
"$P" "$W" list
# 先核对已完成任务的指定负责人最终答复，再发布整条答复。
"$P" "$W" publish "$RUN" "$LEAD" finding --confirm
printf '%s\n' '先判断观测能否排除另一种解释。' | "$P" "$W" teach method --confirm
printf '%s\n' '把另一种解释写成反例，再验证能否排除。' | "$P" "$W" teach method --previous 1 --confirm
"$P" "$W" show method@2
```

`publish` 仅取同一项目内验收完成任务的指定负责人最终答复。不会自动复制文件、私信、线程、环境变量或授权。需要复用源码时，先审阅内容，再通过新计划的 `files` 单独提供。模板从标准输入读取，修订时指定最新版本号。

向新任务计划加入以下可选字段，先用 `flow.py --dry-run` 查看引用与接收者清单。

```json
{
  "use": ["finding@1"],
  "teach": {"writer": ["method@2"]}
}
```

- `use` 发给全队，包括随后创建的成员。`teach` 只将模板直接投递给指定负责人，键必须是计划中的负责人 ID。任务内允许交流，不能用它隔离机密或做盲测。
- 名称以小写英文字母开头，可含数字、下划线、短横线，最多 40 字符。引用必须写正整数版本，每任务合计最多 8 条，每条最多 16000 字符。
- `"$P" "$W" withdraw method@1 '已改用反例验证'` 阻止新引用。已有任务保留创建时的快照，恢复时不会切换版本。撤回保留历史可查。
- 成果只提供参考，无法触发动作或扩权。打开来源任务可以核对上下文。盲测应另开任务，不选用可能暴露答案的资料。

## 注册与触发

工作流由一个触发条件和有序的完整成员池计划组成。以下预览使用仓库中的公开示例。预览不会调用模型。

```bash
F="$SWARM_ROOT/scripts/workflow.py"
"$P" - "$SWARM_ROOT/examples/openai.json" <<'PY' > workflow.json
import json, sys
with open(sys.argv[1]) as f:
    plan = json.load(f)
print(json.dumps({"trigger":{"type":"event","topic":"review.ready"},"steps":[plan]}))
PY
"$P" "$F" register review-v1 < workflow.json
# 核对每一步的来源、模型、成员上限、材料和预算后再确认。
"$P" "$F" register review-v1 --confirm < workflow.json
printf '%s\n' '{"type":"event","topic":"review.ready","id":"review-001"}' | "$P" "$F" trigger review-v1
```

触发默认新建暂停任务。核对返回的 `id`，用 `flow.py --status` 检查，再用 `flow.py --resume` 启动。若已授权自动执行，可给 `trigger`、`tick` 或 `advance` 加 `--execute`。它只启动本次新建的任务，需要可用的模型登录或 API Key。

| 触发条件 | 如何使用 |
| --- | --- |
| `{"type":"manual"}` | 向 `trigger` 输入 `{"type":"manual","id":"review-001"}` |
| `{"type":"event","topic":"review.ready"}` | 由可信本地调用方投递相同类型、主题和唯一事件 ID。拒绝额外字段 |
| `{"type":"schedule","every_minutes":60}` | 由本地定时器调用 `tick 名称`。从注册起满一个间隔后开始，每个间隔最多一次，错过不补跑 |

同项目、工作流名、事件 ID 和步骤对应一个任务。重复投递返回已有 ID，保留暂停或封存状态。中断时先用同一事件查 ID 和状态。每个新事件都有独立预算，调用方须限制事件数，禁止把外部请求直接接入 CLI。

多步流程用 `advance 名称 上一步运行ID` 进入下一步，仅接受已验收的前一步。步骤之间也独立，显式选用的资料在各自创建时再次校验。流程注册后不可覆盖，修订时另取名称。用 `list` 查询，`disable 名称` 停止新触发，已创建的任务不受影响。不同工作流名的事件不互相去重。

所有记录保存在本地私有状态目录。注册不会安装后台服务、网络监听器或定时任务。
