"""Deterministic planning. Advice never grants a capability or upgrades a model."""

from collections import defaultdict

DEEP = {"derive", "diagnose", "experiment", "propose", "revise"}
REVIEW = {"spec", "quality", "critique"}


def bottom_ranks(needs, weights):
    """Longest downstream work including the node. Count shared suffixes once."""
    remaining = dict.fromkeys(needs, 0)
    for parents in needs.values():
        if len(set(parents)) != len(parents):
            return None
        for parent in parents:
            if parent not in needs:
                return None
            remaining[parent] += 1
    if any(k not in needs or type(v) is not int or v <= 0 for k, v in weights.items()):
        return None
    stack = [name for name, count in remaining.items() if not count]
    rank = dict.fromkeys(needs, 0)
    visited = 0
    while stack:
        name = stack.pop()
        visited += 1
        # All successors now have final ranks. Only the longest branch matters.
        rank[name] += weights.get(name, 1)
        for parent in needs[name]:
            rank[parent] = max(rank[parent], rank[name])
            remaining[parent] -= 1
            if not remaining[parent]:
                stack.append(parent)
    return rank if visited == len(needs) else None


def weight(t):
    if "work_units" in t:
        return t["work_units"]
    # Only a relative ordering proxy. Effort is independent of model price.
    if "project" in t:
        return 4
    if "sandbox" in t or t.get("difficulty") in ("deep", "hard") or t["role"] in DEEP:
        return 2
    return 1


def ranks(plan):
    deps = {t["id"]: t["needs"] for t in plan["tasks"]}
    result = bottom_ranks(deps, {t["id"]: weight(t) for t in plan["tasks"]})
    if result is None:
        raise ValueError("cycle or unknown dependency")
    return result


def profile(t):
    reasons = []
    if "project" in t:
        reasons.append("项目副本实现与固定测试")
    elif "sandbox" in t:
        reasons.append("单文件算法与隔离复验")
    if len(t["needs"]) > 1:
        reasons.append("多路证据汇合")
    if t["role"] in DEEP:
        reasons.append("独立推导、定位或实验")
    if t["hard_reason"].strip():
        reasons.append("一休提供了专项难点")
    proposed = "deep" if reasons else "standard"
    # A structural signal alone never qualifies a task for a premium model.
    confirmed = t.get("difficulty") or ("hard" if t["model"] != "flash" else None)
    suggested = "flash"
    if confirmed == "hard":
        suggested = "terra" if t["role"] in {"derive", "critique"} else "sol"
    return {
        "suggested_difficulty": proposed,
        "confirmed_difficulty": confirmed,
        "basis": reasons or ["单项材料处理"],
        "suggested_model": suggested,
    }


def owners(plan):
    writers = defaultdict(list)
    for t in plan["tasks"]:
        scope = t.get("project", {})
        for filename in scope.get("write", []) + scope.get("create", []):
            writers[filename].append(t["id"])
    return {n: ids for n, ids in writers.items() if len(ids) > 1}


def advice(plan):
    tasks = plan["tasks"]
    rank = ranks(plan)
    warnings = []
    if all(t["role"] in REVIEW for t in tasks):
        warnings.append(
            "全为评审角色。若目标是研发，先指定负责推导、实验或实现并交付成果的成员。明确的盲审可保留。"
        )
    if len(tasks) == 1 and tasks[0]["role"] == "analyze" and weight(tasks[0]) == 1:
        warnings.append("单项常规分析，优先考虑由一休直接完成。")
    seen = {}
    details = {}
    for t in tasks:
        name = t["id"]
        signature = (t["task"].strip(), t["role"], tuple(sorted(t["needs"])))
        if signature in seen and not ("project" in t or "sandbox" in t):
            warnings.append(
                f"{name} 与 {seen[signature]} 职责和输入相同，核对是否确需独立复算。"
            )
        seen[signature] = name
        details[name] = dict(
            **profile(t), work_units=weight(t), critical_work=rank[name]
        )
    return dict(
        strategy="astra-lead"
        if plan.get("team", {}).get("lead")
        else "mail"
        if "team" in plan
        else "critical-path",
        tasks=details,
        warnings=warnings,
        overlapping_writes=owners(plan),
    )
