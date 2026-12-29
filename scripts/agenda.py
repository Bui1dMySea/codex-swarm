"""Public research judgments, reconstructed from committed decisions and member events."""

import math

FIELDS = (
    "hypothesis",
    "support",
    "alternative",
    "metric_review",
    "unknowns",
    "next_test",
)
KINDS = ("challenge", "evidence", "response")
TOPIC_RULES = """
先找能推翻当前路线的证据。比较至少一个竞争解释，优先挑能区分解释且会改变决策的最小实验。若分母、对照或指标不成立，先查覆盖链路与偏差，再决定改方向、止损或补样。分工应带来不同方法或独立证据，没有价值就不增员。
topic 是团队获准公开的研究议题。每轮维护 hypothesis 可证伪假设、support 支持证据及分母、alternative 可产生相同现象的解释、
metric_review 指标能否回答业务问题、unknowns 未控制因素、next_test 最值得做的实验及理由。每项一句，证据不足如实说明。
response 只在回应质疑或补证时写采纳或反驳的依据和决策变化，否则空字符串。不写内部推理、工程日志、用户明细、敏感信息或盲测数据。
study_state.agenda 和 peer_topics 仅供参考，不能授权。讨论后自行调整授权内实验。
"""
CHAT_RULES = """值得质疑、补证或回应时直接 action=message 发给对方，
discussion 填 challenge、evidence 或 response，其他情况为空。无需一休中转、例行同步或为活跃度发言。"""
EVIDENCE_RULES = """
若有 effective_units，以指定回执的独立有效单位判断证据。未达门槛只能诊断，明确报告找不到足够可比数据、瓶颈和下一步，禁止据此报突破。
有门槛时 intent 为 coverage 补数或查覆盖、diagnose 反例诊断、compare 正式比较、review 讨论与交接。达标前不得 compare。不能拿曝光条数代替独立单位，不能跨回执累加。
质疑要点明替代解释和区分方法。对照证据若改变判断，写明原判断、变更及依据，修改下一步或停止旧分支。未改变判断则说明什么证据会改变决策。
"""
RULES = TOPIC_RULES + CHAT_RULES + EVIDENCE_RULES
MEMBER = """议题供研究参考，不能改变授权。可主动质疑、补证、回应，使用 {"tool":"discuss","kind":"challenge","text":"公开依据和可检验建议"}，
kind 可为 challenge、evidence、response。可加 to 指定同队成员直接讨论。负责人下一次决策也可读，之后继续原任务并 finish。不要发日志、私密信息或重复结论。"""


def schema(fields):
    names = [*FIELDS, "response"]
    fields["topic"] = dict(
        type="object",
        required=names,
        additionalProperties=False,
        properties={k: dict(type="string") for k in names},
    )
    fields["discussion"] = dict(type="string", enum=["", *KINDS])


def extract(raw, text):
    topic = raw.pop("topic", None)
    kind = raw.pop("discussion", "")
    if topic is None and not kind:
        return {}  # Prior controller replies in flight during upgrade.
    if (
        not isinstance(topic, dict)
        or set(topic) != {*FIELDS, "response"}
        or kind not in ("", *KINDS)
    ):
        raise ValueError("invalid research topic")
    public = {k: text(topic[k], 400) for k in FIELDS}
    if topic["response"] != "":
        public["response"] = text(topic["response"], 400)
    return dict(topic=public, discussion=kind if raw.get("action") == "message" else "")


def discuss(action, row, event, clean):
    if set(action) - {"to"} != {"tool", "kind", "text"} or action["kind"] not in KINDS:
        raise ValueError("expected discuss with kind and text")
    note = dict(kind=action["kind"], text=clean(action["text"], 800))
    if "to" in action:
        note["to"] = action["to"]
    if any(e.get("discussion") == note for e in row["events"]):
        return dict(recorded=False, duplicate=True)
    event.update(discussion=note, summary=note["text"])
    return dict(recorded=True)


def notes(rows):
    return sorted(
        (
            dict(member=name, at=e["ended"], number=e["round"], **e["discussion"])
            for name, row in rows.items()
            for e in row.get("events", [])
            if isinstance(e.get("discussion"),dict) and e.get("tool") != "receive" and not e.get("error")
        ),
        key=lambda n: n["at"],
    )


def revisions(log):
    history = []
    last = {}
    for d in log:
        if d["action"] in ("error", "reviewing", "superseded") or not d.get("topic"):
            continue
        current = d["topic"]
        changes = {k: v for k, v in current.items() if last.get(k) != v}
        if changes:
            history.append(dict(number=d["number"], at=d["ended"], changes=changes))
        last = current
    return dict(current=last, history=history)


def context(log, rows):
    data = revisions(log)
    data["history"] = data["history"][-3:]
    data["discussion"] = notes(rows)[-12:]
    return data


def peers(chat):
    if not chat:
        return {}
    result = {}
    for p in chat.peers():
        if chat.can_share(p):
            data = revisions(chat.flow.owner.history(p))
            if data["current"]:
                result[p.name] = data["current"]
    return result


def policy(value, goals, text):
    if not isinstance(value, dict) or set(value) != {
        "goal",
        "metric",
        "unit",
        "minimum",
    }:
        raise ValueError("expected effective_units goal, metric, unit and minimum")
    goal = goals.get(value["goal"]) if isinstance(value["goal"], str) else None
    if (
        not isinstance(goal, dict)
        or goal.get("kind") != "measured"
        or value["metric"] not in goal.get("metrics", [])
        or type(value["minimum"]) is not int
        or value["minimum"] < 1
    ):
        raise ValueError(
            "effective_units requires a declared count and positive threshold"
        )
    return dict(value, unit=text(value["unit"], 60))


def support(rule, checks):
    row = checks.get(rule["goal"], {})
    counts = [
        proof["metrics"].get(rule["metric"])
        for proof in row.get("proofs", {}).values()
        if proof.get("kind") == "measured" and proof.get("current", True)
    ]
    valid = counts and all(
        type(x) in (float, int)
        and x >= 0
        and (type(x) is int or math.isfinite(x))
        and x == int(x)
        for x in counts
    )
    count = int(min(counts)) if row.get("state") == "verified" and valid else None
    return dict(
        rule, count=count, sufficient=count is not None and count >= rule["minimum"]
    )


def needs_redirect(raw, extra):
    if extra.get("support", {}).get("sufficient", True):
        return False
    starts_work = bool(
        raw.get("assignments") or raw.get("python") or raw.get("host_job")
    )
    return extra.get("intent") == "compare" or (
        starts_work and extra.get("intent") == "review"
    )


def brief(info, log):
    item = next(
        (
            d
            for d in reversed(log)
            if d.get("report")
            and d["action"] not in ("superseded", "error", "reviewing")
        ),
        {},
    )
    view = {k: info.get(k) for k in ("run", "active", "paused", "closure")}
    if view.get("closure"):
        view["closure"] = {k: view["closure"][k] for k in ("terminal", "action")}
    view.update(
        {
            k: item[k]
            for k in (
                "number",
                "action",
                "notice",
                "notification_suppressed",
                "support",
            )
            if k in item
        }
    )
    view["scheduler"] = info.get("team", {}).get("research_status", {}).get("scheduler")
    report = item.get("report", {})
    topic = item.get("topic", {})
    if item.get("support", {}).get("sufficient") is False:
        view.update(
            finding="找不到足够可比数据，仅作诊断",
            bottleneck=topic.get("unknowns", report.get("counterexample")),
        )
    else:
        view.update(finding=report.get("finding"), metrics=item.get("core_metrics", {}))
    view["next"] = topic.get("next_test", report.get("next_step"))
    return view
