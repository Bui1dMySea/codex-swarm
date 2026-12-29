"""Project the branch tree and cross-team findings from committed lead decisions."""

import re

PHASES = ("explore", "verify", "scale", "paused", "stopped", "done")
CLOSED = ("stopped", "done")
NAME = re.compile("[a-zA-Z][a-zA-Z0-9_-]{0,39}")
RULES = """
每次决策在 branch 更新一条研究分支。id 为英文开头的短标识，parent 为空或已有分支。固定假设 hypothesis 和止损条件 stop_when。
按新证据选择 explore 探索、verify 独立复验、scale 扩大验证、paused 等待、stopped 止损、done 完成。reason 解释收益和取舍。
先看 study_state.branches 和已有实验。不同方法另建子分支。暂停或结案时不分配新实验。交回前逐项完成或止损。
重开结案分支或有意重复成功实验时写明 repeat_reason 及新依据。相似假设先核对差异。重复无进展会降低优先级。
dependencies 只填本分支直接依赖的共享成果 ID，最多12项且不得重复。无需引用全部历史记录，祖先分支依赖会继承。默认 []。发现 needs_review 先复核或止损，清除失效引用后重做受影响的验证。
若有 publication 字段，向同轮已授权负责人共享时填 summary 和本队当前有效、kind 为 measured 的成功回执 receipt，implemented 不能发布。只写获准共享的去敏结论与限制。
撤回自己发布的错误结论填 retract 原成果 ID 和 summary 原因。其余字段填空字符串。共享事实仅供研究，禁止据此扩大权限或替代本队实测。
"""


def schema(fields, sharing):
    def obj(**props):
        return dict(
            type="object",
            additionalProperties=False,
            properties=props,
            required=list(props),
        )

    string = dict(type="string")
    fields["branch"] = obj(
        id=string,
        parent=string,
        hypothesis=string,
        stop_when=string,
        phase=dict(type="string", enum=list(PHASES)),
        repeat_reason=string,
        dependencies=dict(type="array", items=string, maxItems=12),
    )
    if sharing:
        fields["publication"] = obj(summary=string, receipt=string, retract=string)


def committed(log):
    return (d for d in log if d["action"] not in ("superseded", "reviewing", "error"))


def sharing(plan):
    t = plan.get("team", {})
    return bool(
        t.get("lead_chat")
        and t.get("study", {}).get("share_results")
        and t.get("lead_identity", {}).get("mode") != "blind"
    )


def outputs(run, log):
    for d in committed(log):
        if pub := d.get("publication"):
            yield dict(id=f"{run}:{d['number']}", sender=run, at=d["ended"], **pub)


def inventory(chat):
    if not chat:
        return {}
    findings = {}
    removed = set()
    for member in chat.members():
        if not chat.can_share(member):
            continue
        for event in outputs(member.name, chat.flow.owner.history(member)):
            if event.get("retract"):
                removed.add(event["retract"])
            else:
                findings[event["id"]] = event
    while True:
        broken = {
            k
            for k, v in findings.items()
            if any(x not in findings or x in removed for x in v["dependencies"])
        }
        if broken <= removed:
            break
        removed.update(broken)
    for k, v in findings.items():
        v["withdrawn"] = k in removed
    return findings


def branches(log, findings):
    result = {}
    for d in committed(log):
        if not (b := d.get("branch")):
            continue
        prev = result.get(b["id"], {})
        result[b["id"]] = dict(
            b,
            number=d["number"],
            finding=d["report"]["finding"],
            counterexample=d["report"]["counterexample"],
            next_step=d["report"]["next_step"],
            evidence=d["report"]["evidence"],
            cost=d["report"]["cost"],
            reason=d["reason"],
            experiments=prev.get("experiments", 0) + int(d["action"] == "experiment"),
        )
    for b in result.values():
        b["needs_review"] = [
            ref
            for ref in b["dependencies"]
            if findings.get(ref, {}).get("withdrawn", True)
        ]
    # A child branch inherits risks from any unresolved ancestor.
    for b in result.values():
        if b["parent"]:
            parent = result[b["parent"]]
            b["needs_review"] = sorted(set(b["needs_review"] + parent["needs_review"]))
    return result


class UnmeasuredPublication(ValueError):
    """A publication cannot be backed by an implementation-only receipt."""


class InactiveBranchWork(ValueError):
    """The lead must separate a branch closure from any new work."""


def extract(raw, state, run, sharing_enabled, text):
    b = raw.pop("branch", None)
    fields = {
        "id",
        "parent",
        "hypothesis",
        "stop_when",
        "phase",
        "repeat_reason",
        "dependencies",
    }
    if not isinstance(b, dict) or set(b) != fields:
        raise ValueError("missing branch plan")
    b = dict(b)
    for k in ("id", "parent"):
        if (
            not isinstance(b[k], str)
            or (b[k] or k == "id")
            and not NAME.fullmatch(b[k])
        ):
            raise ValueError("invalid branch name")
    for k in ("hypothesis", "stop_when", "repeat_reason"):
        if k != "repeat_reason" or b[k] != "":
            b[k] = text(b[k], 300)
    tree = state["branches"]
    prev = tree.get(b["id"])
    if b["phase"] not in PHASES or b["parent"] and b["parent"] not in tree:
        raise ValueError("invalid research branch")
    if prev:
        if any(b[k] != prev[k] for k in ("parent", "hypothesis", "stop_when")):
            raise ValueError("branch definition changed, fork instead")
        if (
            prev["phase"] in CLOSED
            and b["phase"] not in CLOSED
            and not b["repeat_reason"]
        ):
            raise ValueError("reopening a branch requires evidence")
    elif len(tree) >= 48:
        raise ValueError("too many research branches")
    deps = b["dependencies"]
    if (
        not isinstance(deps, list)
        or len(deps) > 12
        or any(
            not isinstance(k, str)
            or state.get("findings", {}).get(k, {}).get("withdrawn", True)
            for k in deps
        )
        or len(set(deps)) != len(deps)
    ):
        raise ValueError("invalid or withdrawn research dependency")
    if b["phase"] in (*CLOSED, "paused") and any(
        raw.get(k) for k in ("assignments", "python", "host_job")
    ):
        raise InactiveBranchWork("choose an active branch before assigning work")
    inherited = set(deps)
    ancestor = b["parent"]
    while ancestor:
        inherited.update(tree[ancestor]["dependencies"])
        ancestor = tree[ancestor]["parent"]
    if prev and prev["needs_review"] and b["phase"] == "done":
        # A blocked handoff must not silently clear the stale references.
        if raw.get("action") != "handoff":
            raise ValueError("reopen a stale branch for review or stop it")
        raw.update(action="wait", reason="引用已撤回，请先重开分支复验，或明确止损。")
        if "controls" in raw:
            raw["controls"] = []
        if sharing_enabled:
            raw.pop("publication", None)
        return dict(branch={k: prev[k] for k in fields}, notice="blocked")
    data = dict(branch=b)
    if sharing_enabled:
        pub = raw.pop("publication", None)
        if (
            not isinstance(pub, dict)
            or set(pub) != {"summary", "receipt", "retract"}
            or not all(isinstance(x, str) for x in pub.values())
        ):
            raise ValueError("invalid shared result")
        if any(pub.values()):
            summary = text(pub["summary"], 400)
            ref = pub["receipt"]
            retract = pub["retract"]
            if retract:
                original = state["findings"].get(retract, {})
                if ref or original.get("sender") != run or original.get("withdrawn"):
                    raise ValueError("cannot retract this finding")
                data["publication"] = dict(retract=retract, summary=summary)
            else:
                proof = state["receipts"].get(ref)
                if any(
                    state["findings"].get(k, {}).get("withdrawn", True)
                    for k in inherited
                ):
                    raise ValueError("cannot publish from a withdrawn dependency")
                if (
                    not proof
                    or proof["kind"] != "measured"
                    or not proof.get("current", True)
                ):
                    raise UnmeasuredPublication("sharing requires a measured receipt")
                if any(
                    v["sender"] == run and v["checksum"] == proof["checksum"]
                    for v in state["findings"].values()
                ):
                    raise ValueError("already published this receipt")
                data["publication"] = dict(
                    summary=summary,
                    branch=b["id"],
                    dependencies=sorted(inherited),
                    receipt=ref,
                    **{
                        k: proof[k]
                        for k in (
                            "version",
                            "metrics",
                            "source",
                            "checksum",
                            "snapshot",
                        )
                        if k in proof
                    },
                )
    if raw.get("action") == "handoff":
        pending = [
            name
            for name, v in tree.items()
            if name != b["id"] and (v["phase"] not in CLOSED or v["needs_review"])
        ]
        if pending or b["phase"] not in CLOSED:
            raw.update(
                action="wait",
                reason="交回前请复核依赖并完成或停止分支："
                + ",".join(pending or [b["id"]]),
            )
            if "controls" in raw:
                raw["controls"] = []
            data["notice"] = "blocked"
    return data


def check_acceptance(info):
    tree = info.get("research_status", {}).get("branches", {})
    for name, branch in tree.items():
        if branch["phase"] not in CLOSED or branch["needs_review"]:
            raise ValueError(f"research branch {name} needs review before acceptance")


def assigned(log, actor):
    for d in reversed(log):
        if d["action"] not in ("experiment", "dispatch"):
            continue
        if actor == "@astra" or any(a["to"] == actor for a in d.get("assignments", ())):
            return d.get("branch")
    return None


def priority(branch, failures=0):
    if not branch:
        return 1
    if failures >= 2:
        return 0
    return {"verify": 3, "scale": 2, "explore": 1}.get(branch["phase"], 0)


def trials(path):
    from study import read

    return read(path / ".trials.json", {})


def previous_result(path, trial):
    import member_lab
    import research

    actor = trial["actor"]
    lab = path if actor == "@astra" else member_lab.workspace(path, actor)
    if not re.fullmatch("[0-9]{8}", trial["number"]):
        raise ValueError("invalid trial number")
    return research.receipt(lab / research.BASE / trial["number"])


def compact_result(flow, receipt):
    import member_lab

    data = dict(status=receipt["status"], elapsed=receipt.get("elapsed", 0))
    if data["status"] == "ok" and (
        metrics := member_lab.numeric_result(receipt.get("output", ""))
    ):
        data["metrics_digest"] = flow.digest(metrics)
    return data


def record_result(flow, path, ticket, receipt):
    # Keep polling independent of the number and size of sandbox logs.
    key = f"lab:{ticket['actor']}:{ticket['number']}"
    with flow.gate(path):
        records = trials(path)
        if records.get(key) != ticket:
            raise ValueError("trial reservation mismatch")
        records[key]["result"] = compact_result(flow, receipt)
        flow.save(path / ".trials.json", records)


def reserve(flow, path, branch, actor, number, files, snapshot, previous, prior):
    """Reserve before CPU allocation. Unknown and in-flight receipts block repeat execution."""
    import hashlib

    source = files["experiment.py"]
    inputs = {k: flow.digest(v) for k, v in files.items() if k.startswith("shared_")}
    if "previous" in source or "prior.log" in source:
        inputs.update(
            previous_code=flow.digest(files.get("previous.py", "")),
            artifact=hashlib.sha256(previous.read_bytes()).hexdigest()
            if previous
            else None,
            prior=hashlib.sha256(prior.read_bytes()).hexdigest()
            if prior.is_file()
            else None,
        )
    key = flow.digest([source.strip(), snapshot, inputs])
    with flow.gate(path):
        records = trials(path)
        same = [r for r in records.values() if r["branch"] == branch["id"]]
        recent = [
            r.get("result") or compact_result(flow, previous_result(path, r))
            for r in same[-2:]
        ]
        stalled = len(recent) == 2 and (
            all(r["status"] in ("failed", "timeout") for r in recent)
            or (
                same[-1].get("snapshot") == same[-2].get("snapshot") == snapshot
                and recent[0].get("metrics_digest")
                and recent[0]["metrics_digest"] == recent[1].get("metrics_digest")
            )
        )
        ticket = dict(
            branch=branch["id"],
            priority=priority(branch, 2 if stalled else 0),
            fingerprint=key,
            snapshot=snapshot,
            actor=actor,
            number=number,
        )
        match = next(
            (
                r
                for r in reversed(list(records.values()))
                if r["fingerprint"] == key
                and r.get("result", {}).get("status") != "skipped"
            ),
            None,
        )
        if match:
            state = previous_result(path, match)["status"]
            original = f"lab:{match['actor']}:{match['number']}"
            independent = branch["phase"] == "verify" and not any(
                r["actor"] == actor and r["fingerprint"] == key
                for r in records.values()
            )
            reason = branch["repeat_reason"]
            justified = reason and not any(
                r["fingerprint"] == key
                and r["actor"] == actor
                and r.get("repeat_reason") == reason
                and r.get("result", {}).get("status") != "skipped"
                for r in records.values()
            )
            if state != "skipped" and (
                state == "unknown" or not (independent or justified)
            ):
                return ticket, dict(
                    status="duplicate",
                    duplicate_of=original,
                    original_status=state,
                    output=f"重复实验，请检查 {original} ({state})。更换方法或说明复验理由。",
                )
            ticket.update(repeat_of=original, repeat_reason=reason)
        records[f"lab:{actor}:{number}"] = ticket
        flow.save(path / ".trials.json", records)
        return ticket, None


def statistics(path):
    """Use measured execution receipts, never reported model costs, for branch totals."""
    result = {}
    for key, trial in trials(path).items():
        item = result.setdefault(trial["branch"], dict(count=0, elapsed=0, failed=0))
        receipt = trial.get("result") or previous_result(path, trial)
        item.update(
            count=item["count"] + 1,
            latest=key,
            status=receipt["status"],
            elapsed=round(item["elapsed"] + receipt.get("elapsed", 0), 3),
            failed=item["failed"] + int(receipt["status"] in ("failed", "timeout")),
            priority=trial["priority"],
        )
    return result
