"""Per-lead checkpoints. Only the scheduler decides whether execution may resume."""

import re
import goal_evidence

RULES = """
你处于负责人 Goal 模式。team.goal 与 acceptance 是总约束，study.goal_mode 列出本队验收项。
每次决策按原键完整填写 goal_review。每项 state 取 open（仍有工作）、verified（有验证证据，含负结果）、
limited（已核验数据或能力边界，授权内确实无法进一步验证）。evidence 填具体回执、实验序号或缺口。
先看 study_state.goal_review 和最新回执，结论被推翻应重新打开。不以成员交付或派工替代验收。
有 open 就继续推进可执行的步骤，明确依赖用 wait_for，需决策用 decision，持续阻塞用 blocked。
没有工作缺口才可 handoff，limited 须说明排查证据、局限和补证条件。只代表请求一休验收。
字符串目标默认 measured。已验证项必须在 receipts 填入 study_state.receipts 的真实键，不能用文字代替。
实测实验末尾 print 一行 RESULT 加空格和指标的数值 JSON。按指定快照和指标执行，replay 要求不同执行者在同输入上结果一致。
tested 需 test 回执，implemented 可用 test 或有产物的实验回执。analysis 理论推导用 review 待一休审核。limited 须在 evidence 说明排查及局限，在 followup 说明补证条件。
不适用的 receipts 和 followup 分别填 [] 和空字符串。issue 提示上轮未通过的原因。
"""


def validate(goals, text):
    if not isinstance(goals, dict) or not 1 <= len(goals) <= 12:
        raise ValueError("goal_mode requires 1-12 named checks")
    if any(
        not isinstance(k, str)
        or not re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,39}", k)
        or k in ("constructor", "prototype")
        for k in goals
    ):
        raise ValueError("invalid goal key")
    return {k: goal_evidence.requirement(v, text) for k, v in goals.items()}


def schema(goals):
    def obj(props):
        return dict(
            type="object",
            additionalProperties=False,
            required=list(props),
            properties=props,
        )

    return obj(
        {
            k: obj(
                dict(
                    state=dict(
                        type="string", enum=["open", "verified", "limited", "review"]
                    ),
                    evidence=dict(type="string"),
                    followup=dict(type="string"),
                    receipts=dict(type="array", items=dict(type="string")),
                )
            )
            for k in goals
        }
    )


def extract(raw, goals, text, receipts=None):
    checks = raw.pop("goal_review", None)
    if not isinstance(checks, dict) or set(checks) != set(goals):
        raise ValueError("missing lead goal checks")
    receipts = receipts or {}
    for key, row in checks.items():
        if (
            not isinstance(row, dict)
            or row.keys() - {"state", "evidence", "receipts", "followup"}
            or row.get("state") not in ("open", "verified", "limited", "review")
        ):
            raise ValueError("invalid lead goal check")
        row = dict(row)
        checks[key] = row
        row["evidence"] = text(row.get("evidence"), 400)
        refs = row.get("receipts", [])
        if (
            not isinstance(refs, list)
            or len(refs) > 4
            or any(type(k) is not str or len(k) > 128 for k in refs)
            or len(set(refs)) != len(refs)
        ):
            raise ValueError("invalid goal references")
        if row.get("followup", "") != "":
            row["followup"] = text(row["followup"], 400)
        if issue := goal_evidence.check(goals[key], row, receipts):
            row.update(state="open", issue=issue)
        elif row["state"] == "verified":
            row["proofs"] = {k: receipts[k] for k in refs}
    if raw.get("action") == "handoff" and any(
        c["state"] == "open" for c in checks.values()
    ):
        # Never apply release controls for an incomplete handoff.
        raw.update(action="wait", reason="验收项未完成，请核对缺口后继续。")
        if "controls" in raw:
            raw["controls"] = []
    return checks


def latest(log):
    return next(
        (
            x["goal_review"]
            for x in reversed(log)
            if x.get("goal_review") and x["action"] not in ("error", "superseded")
        ),
        {},
    )


def attach(flow, path, checks):
    """Bind checks only, never rewrite the original plan or its downstream grants."""
    import study

    with flow.gate(path):
        flow.owner.require_open(path)
        payload = flow.payload_for(path)
        cfg = payload["plan"].get("team", {})
        if (
            flow.paused(path)
            or cfg.get("lead") != "astra"
            or not payload.get("origin")
            or "study" not in cfg
            or "goal_mode" in cfg["study"]
            or payload["cwd"] != str(flow.Path.cwd().resolve())
        ):
            raise ValueError(
                "expected an open, bound study run in the original project"
            )
        record = dict(
            run=path.name,
            plan=flow.digest(payload),
            checks=validate(checks, study.text),
        )
        file = path / ".lead-goal.json"
        prior = study.read(file)
        if prior is None:
            flow.save(file, record)
        elif prior != record:
            raise ValueError("lead goals already bound")


def restore(flow, path, payload, plan):
    import study

    record = study.read(path / ".lead-goal.json")
    if record is None:
        return
    if (
        record.get("run") != path.name
        or record.get("plan") != flow.digest(payload)
        or not payload.get("origin")
        or "study" not in plan["team"]
        or "goal_mode" in plan["team"]["study"]
    ):
        raise ValueError("invalid lead goal binding")
    plan["team"]["study"] = dict(
        plan["team"]["study"], goal_mode=validate(record["checks"], study.text)
    )
