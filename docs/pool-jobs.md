# 给新成员池授权本机计算

本地操作者审核程序、输入、数据范围和资源后，可以在首次启动前为指定负责人或成员开放具名操作。普通 `experiment` 继续在隔离环境运行。模型只选择操作名。没有通用 shell、自由 URL 或附加参数入口。

## 使用

1. 在项目目录按 Skill 预览计划，使用 `--start-paused` 创建新的桌面任务。先按工作区规则确认 GPU、用途和时间。公开 API、事件工作流和已运行的团队不支持追加授权。
2. 准备本地清单。以下示例由操作者提供已审核的程序绝对路径 `ADAPTER`、任务 ID `RUN`、项目根 `SWARM_ROOT`、Python 解释器 `P` 和新清单绝对路径 `MANIFEST`。负责人 ID 为 `lead`。示例默认只允许 CPU。
3. 核对 `--status` 中的 `host_jobs`，确认授权匹配后按原有流程启动。负责人或成员收到可用菜单，回复 `/job fit` 即可申请执行。负责人可以看到自己所辖成员的授权，不能代成员执行。

```bash
"$P" - "$ADAPTER" "$MANIFEST" <<'PY'
import hashlib, json, pathlib, sys, time
script = pathlib.Path(sys.argv[1]).resolve(strict=True)
job = dict(actor="lead", owner=None, description="计算固定样本的误差",
           script=str(script), pins={str(script): hashlib.sha256(script.read_bytes()).hexdigest()},
           input={}, metrics=["mse"], memory_mb=1024, seconds=60, gpu=None)
with open(sys.argv[2], "x") as stream:
    json.dump(dict(deadline=int(time.time()) + 600, jobs=dict(fit=job)), stream)
PY
"$P" "$SWARM_ROOT/scripts/host_jobs.py" "$RUN" "$MANIFEST"
"$P" "$SWARM_ROOT/scripts/flow.py" --status "$RUN"
```

## 权限与资源

- `actor` 是固定 ID。负责人配 `owner: null`。成员填写成员 ID 和创建者 ID，二者都匹配才可用。操作者须确认成员可读取依赖产物。授权绑定任务和计划摘要，重新命名不改变 ID。
- `gpu` 为 null 时隐藏设备，可由审核过的程序访问预定本机推理服务。整数指定物理 GPU。运行前核对空闲状态、可用显存和同卡互斥锁。设备忙返回 `busy`，不会改卡、停服或提交云任务。
- 调度器按 `memory_mb` 预留项目内存，执行用时取任务剩余时间、授权截止时间、单次上限中的最小值。每次真正领取计入工具预算。暂停或预算耗尽后不再派发。
- **只允许可信的单进程程序**。程序以宿主身份运行，必须自行限制数据访问、服务地址、显存、内存和输出，禁止加载模型生成的脚本、执行动态指令、派生后台作业或记录密钥。CPU 路径另限虚拟内存。GPU 路径保留 CUDA 映射空间，项目预留和设备锁无法强制约束外部进程。
- 清单及所有 `pins` 只由操作者生成。脚本从标准输入读固定 JSON，在专属目录写 `metrics.json` 数值字典。回执保留进程号、操作摘要、发起人、时间、退出状态、指标和最后 1200 字节日志。目录为对应运行下的 `.host-jobs/<操作名>/`。完整日志在 `worker.log`，回执在 `receipt.json`。

## 续接与故障

每个操作名最多执行一次。重复请求返回原回执。目录已出现而回执缺失时显示 `unknown`。遇到失联、未确认结束的 `running` 或 `claimed`，先核实进程、产物和回执。

需要续训时，在前序操作设置 `artifact: true`，让程序完整写出单文件 `artifact`。后续操作指定 `after` 为前序操作名，启动前校验文件摘要，通过环境变量 `SWARM_CHECKPOINT` 传入路径。

前序程序正常结束并返回 0 时可直接续接。若程序已保存一致的中间断点并主动返回 75，只有同时配置 `resume_partial: true` 的后续操作可以续接。崩溃、超时和普通失败都不能使用残留文件。
