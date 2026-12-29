"""Only controller-owned, successful, in-run receipts can substantiate measured goals."""

import re
import host_jobs
import lab_snapshot
import member_lab
import research


def requirement(goal, text):
    if isinstance(goal, str):
        return text(goal, 400)
    if not isinstance(goal, dict) or goal.keys() - {
        "description",
        "kind",
        "metrics",
        "snapshot",
    }:
        raise ValueError("invalid goal evidence policy")
    kind = goal.get("kind")
    metrics = goal.get("metrics", [])
    snapshot = goal.get("snapshot", "")
    if (
        kind not in ("measured", "replay", "tested", "implemented", "analysis")
        or not isinstance(metrics, list)
        or len(metrics) > 24
        or any(
            not isinstance(k, str) or not host_jobs.NAME.fullmatch(k) for k in metrics
        )
        or len(set(metrics)) != len(metrics)
        or not isinstance(snapshot, str)
        or "snapshot" in goal
        and snapshot != "@base"
        and not re.fullmatch(r"(?:host:)?[A-Za-z][A-Za-z0-9_-]{0,63}", snapshot)
        or kind not in ("measured", "replay")
        and (metrics or snapshot)
        or kind == "replay"
        and not metrics
    ):
        raise ValueError("invalid goal kind, metrics or snapshot")
    return dict(goal, description=text(goal.get("description"), 400))


def catalog(flow, path, rows, previous):
    # Keep the prompt bounded. Re-read previously cited originals even after a long run.
    from study import read

    proofs = {}
    cited = {ref for check in previous.values() for ref in check.get("receipts", [])}

    def add(key, raw, **facts):
        proofs[key] = dict(facts, checksum=flow.digest([path.name, key, raw]))

    for name, row in rows.items():
        v = row.get("validation") or {}
        if (
            row["status"] == "done"
            and v.get("diff")
            and not v.get("stale")
            and v.get("replayed")
            and v.get("total")
            and v.get("passed") == v["total"]
            and not v.get("error")
            and row.get("validation_checksum") == flow.digest(v)
        ):
            add(
                "test:" + name,
                v,
                kind="tested",
                actor=name,
                passed=v["passed"],
                total=v["total"],
            )

    profile = host_jobs.profile(flow, path)
    if not profile:
        return proofs
    for name, job in profile["jobs"].items():
        file = path / host_jobs.WORK / name / "receipt.json"
        if file.resolve() != file:
            continue
        raw = read(file, {})
        if (
            raw.get("status") == "ok"
            and raw.get("run") == path.name
            and raw.get("job") == name
            and raw.get("recipe") == flow.digest(job)
            and raw.get("exit_code") == 0
        ):
            add(
                "host:" + name,
                raw,
                kind="measured",
                actor=raw.get("member", "@astra"),
                metrics=host_jobs.metrics(job, raw["metrics"]),
                snapshot="host:" + name,
                version=raw["input_version"],
            )
    if "research" not in profile:
        return proofs
    versions = {"@base": flow.digest(profile["research"]["files"])}
    versions.update(
        {
            n: flow.digest(m["spec"]["files"])
            for n, m in lab_snapshot.catalog(flow, path).items()
        }
    )
    state = read(path / ".study-state.json", {})
    for actor in ["@astra", *rows]:
        lab = path if actor == "@astra" else member_lab.workspace(path, actor)
        prefix = "lab:" + actor + ":"
        folders = research.records(lab)
        recent = folders[-6:] if actor == "@astra" else folders[-2:]
        for folder in folders:
            key = prefix + folder.name
            if folder not in recent and key not in cited:
                continue
            file = folder / "receipt.json"
            if not re.fullmatch(r"[0-9]{8}", folder.name) or file.resolve() != file:
                continue
            raw = read(file, {})
            if (
                raw.get("status") != "ok"
                or raw.get("id") != folder.name
                or raw.get("run") != path.name
                or raw.get("actor") != actor
                or raw.get("snapshot_name") not in versions
                or versions[raw["snapshot_name"]] != raw.get("snapshot")
            ):
                continue
            metrics = member_lab.numeric_result(raw.get("output", ""))
            if not metrics and raw.get("artifact_bytes", 0) > 0:
                add(
                    key,
                    raw,
                    kind="implemented",
                    actor=actor,
                    source=raw["source_sha256"],
                    artifact=raw["artifact_sha256"],
                    version=raw["snapshot"],
                )
            if metrics:
                add(
                    key,
                    raw,
                    kind="measured",
                    actor=actor,
                    metrics=metrics,
                    version=raw["snapshot"],
                    snapshot=raw["snapshot_name"],
                    source=raw["source_sha256"],
                    artifact=raw.get("artifact_sha256")
                    if raw.get("artifact_bytes")
                    else None,
                    current=not state.get("snapshot")
                    or raw["snapshot"] == state["snapshot"],
                )
    return proofs


def check(goal, row, proofs):
    """Return a precise correction. Only the main agent may choose the policy."""
    policy = goal if isinstance(goal, dict) else {}
    kind = policy.get("kind", "measured")
    refs = row.get("receipts", [])
    if row["state"] == "open":
        return
    if row["state"] == "limited":
        if (
            not row.get("followup", "").strip()
            or row["followup"].strip() == row["evidence"]
        ):
            return "说明排查依据和补证条件，受限不等于已验证"
        return
    if kind == "analysis":
        if row["state"] != "review":
            return "理论推导请给出推导依据并提交 review，等待一休复核"
        return
    if row["state"] != "verified":
        return "此项需要实际回执"
    if not refs or any(k not in proofs for k in refs):
        return "缺少本运行的成功回执，请引用 study_state.receipts 中的键"
    records = [proofs[k] for k in refs]
    if kind == "implemented":
        if any(p["kind"] != "tested" and not p.get("artifact") for p in records):
            return "需要代码变更或沙箱产物回执"
        return
    if kind == "tested":
        if any(p["kind"] != "tested" for p in records):
            return "需要包含变更和复验通过记录的项目回执"
        return
    metrics = policy.get("metrics", [])
    for p in records:
        if p["kind"] != "measured" or any(k not in p["metrics"] for k in metrics):
            return "实测回执缺少要求的指标"
        if "snapshot" in policy:
            if p["snapshot"] != policy["snapshot"]:
                return "实测回执不属于指定快照"
        elif not p.get("current", True):
            return "实测回执与当前输入不匹配"
    if kind == "replay":
        if len({p["actor"] for p in records}) < 2:
            return "独立复验需要两个不同执行者"
        if len({p["version"] for p in records}) != 1 or any(
            len({p["metrics"][k] for p in records}) != 1 for k in metrics
        ):
            return "复验输入版本或指定指标不一致"


def verify_handoff(flow, path, plan, rows, decision):
    goals = plan["team"].get("study", {}).get("goal_mode")
    if not goals:
        return
    reviews = decision.get("goal_review", {})
    if reviews.keys() != goals.keys():
        raise ValueError("missing reviewed goals")
    proofs = catalog(flow, path, rows, reviews)
    for key, goal in goals.items():
        row = reviews[key]
        if row["state"] == "open" or check(goal, row, proofs):
            raise ValueError("unverified goal: " + key)
        if row["state"] == "verified" and row.get("proofs") != {
            k: proofs[k] for k in row["receipts"]
        }:
            raise ValueError("evidence changed since handoff: " + key)
