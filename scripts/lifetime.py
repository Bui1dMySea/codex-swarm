"""Parent-managed active-time ceilings. No polling or timer can start a run."""

import json
import time


def _read(path):
    file = path / ".lead-control.json"
    if file.is_symlink():
        raise ValueError("invalid lead control")
    if not file.exists():
        return {}
    data = json.loads(file.read_text())
    if data["run"] != path.name or data["state"] not in ("active", "sleep", "end"):
        raise ValueError("invalid lead state")
    return data


def ended(path):
    return _read(path).get("state") == "end"


def held(path):
    return _read(path).get("state") in ("sleep", "end")


def lead_state(path, team, elapsed):
    control = _read(path)
    limit = control.get("seconds", team.get("lead_seconds", team["seconds"]))
    if type(limit) is not int or not 1 <= limit <= team["seconds"]:
        raise ValueError("invalid lead ceiling")
    state = control.get("state", "active")
    if state == "active" and elapsed >= limit:
        state = "expired"
    return dict(
        state=state,
        seconds=limit,
        remaining=max(0, limit - elapsed),
        reason=control.get("reason", ""),
    )


def manage(flow, path, request):
    """Only invoked by the local CLI, never by a model reply or board request."""
    if not isinstance(request, dict) or request.keys() - {
        "action",
        "seconds",
        "reason",
    }:
        raise ValueError("expected action, optional seconds and reason")
    action = request.get("action")
    if action not in ("limit", "sleep", "wake", "end"):
        raise ValueError("unknown lead action")
    reason = flow.team.clean(request.get("reason"), 1000)
    with flow.gate(path):
        plan, rows = flow.load(path)
        flow.owner.require_open(path)
        team = plan.get("team", {})
        if not team.get("lead"):
            raise ValueError("not an Astra-led team")
        old = _read(path)
        if old.get("state") == "end":
            raise ValueError("lead already ended")
        spent = flow.team.elapsed(path, rows)
        current = lead_state(path, team, spent)
        limit = request.get("seconds", current["seconds"])
        if (
            action == "limit"
            and "seconds" not in request
            or type(limit) is not int
            or not 1 <= limit <= team["seconds"]
            or action == "wake"
            and limit <= spent
            or action in ("sleep", "end")
            and "seconds" in request
        ):
            raise ValueError("invalid cumulative lead limit")
        state = {"sleep": "sleep", "end": "end", "wake": "active"}.get(
            action, old.get("state", "active")
        )
        event = dict(action=action, seconds=limit, reason=reason, at=time.time())
        flow.save(
            path / ".lead-control.json",
            dict(
                run=path.name,
                state=state,
                seconds=limit,
                reason=reason,
                events=old.get("events", []) + [event],
            ),
        )
        return lead_state(path, team, spent)


def policies(log):
    # Accepted controls are journalled with the decision. Sleeping leaves mail unread.
    controls = {}
    for item in log:
        if item["action"] not in ("dispatch", "wait", "handoff"):
            continue
        for change in item.get("controls", []):
            who = change["to"]
            rule = controls.setdefault(who, dict(state="active"))
            if change["seconds"]:
                rule["seconds"] = change["seconds"]
            if change["action"] != "limit":
                rule["state"] = (
                    "active" if change["action"] == "wake" else change["action"]
                )
    return controls


def member(row, policy):
    state = policy.get("state", "active")
    used = row.get("elapsed", 0)
    limit = policy.get("seconds")
    if state == "active" and limit is not None and used >= limit:
        state = "expired"
    return dict(state=state, used=round(used, 2), seconds=limit)


def snapshot(row, policy, unread):
    """An automatic rest keeps the normal mail route. Explicit sleep holds mail."""
    info = member(row, policy)
    info["auto_sleep"] = info["state"] == "active" and not unread and (
        row["status"] == "done"
        or (row["status"] == "pending" and row.get("phase") == "sleeping")
    )
    return info


def validate(changes, orders, rows, log, budget, *, removable=()):
    if not isinstance(changes, list) or len(changes) > len(rows):
        raise ValueError("invalid member controls")
    rules = policies(log)
    assigned = {o["to"] for o in orders}
    seen = set()
    for change in changes:
        if not isinstance(change, dict) or change.keys() != {"to", "action", "seconds"}:
            raise ValueError("invalid member control")
        name, op, seconds = change["to"], change["action"], change["seconds"]
        if (
            not isinstance(name, str)
            or name not in rows
            or name in seen
            or op not in ("sleep", "wake", "limit", "end")
            or type(seconds) is not int
            or seconds < 0
            or seconds > budget[name]
            or op == "limit"
            and not seconds
            or op in ("sleep", "end")
            and (seconds or name in assigned)
            or op == "wake"
            and name not in assigned
            or op == "end"
            and rows[name]["status"] != "done"
            and not (name in removable and rows[name]["status"] in ("pending","failed"))
            or rules.get(name, {}).get("state") == "end"
        ):
            raise ValueError("unauthorized member control")
        seen.add(name)
    updated = policies([*log, dict(action="dispatch", controls=changes)])
    for name in assigned:
        if member(rows[name], updated.get(name, {}))["state"] != "active":
            raise ValueError("wake or extend member before dispatch")
    return changes
