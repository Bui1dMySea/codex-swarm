"""Peer agreements and repeated-work detection for persistent team members."""

import re
from time import time

import project

TOOLS = {"propose", "accept", "decline"}
KINDS = {"interface": "接口", "experiment": "实验分工", "review": "交叉复验"}
OBSERVATIONS = {"list_files", "read_file", "search_code", "view_diff", "run_tests"}
WARN_AFTER = 2
STOP_AFTER = 4
SLOW_SECONDS = 120
UNVERIFIED_EDITS = 8
SAME_FAILURE = "多次改动后同一测试仍以相同原因失败。请先验证不同假设、补充能区分原因的反例或请同事复核。"
UNTESTED = "多次修改尚未验证。请用针对性测试或同伴复验检查当前假设。"
WARNING = "近期操作重复，未发现新的结果。改查另一段、换实验方法、调整副本，或带证据请同事复核。缺外部证据时用 wait。"
STOPPED = "提示后仍重复近期操作且没有新结果。保留当前进度，待复核后按新方案恢复。"


def agreements(mail):
    """Project agreement status from the controller's recorded messages."""
    items = {}
    replies = []
    for message in mail:
        if "agreement_kind" in message:
            items[message["id"]] = {
                **{k: message[k] for k in ("id", "sender", "to", "text")},
                "kind": message["agreement_kind"],
                "status": "pending",
            }
        elif "agreement_reply" in message:
            replies.append(message)
    for message in replies:
        if message["proposal"] in items:
            items[message["proposal"]].update(
                status=message["agreement_reply"], response=message["text"]
            )
    return items


def member_mail(row, inbox):
    for event in row["events"]:
        if event["tool"] == "receive":
            yield event
        elif "message" in event:
            yield event["message"]
    yield from inbox


def message(member, row, action, inbox, event, clean):
    tool = action["tool"]
    proposals = agreements(member_mail(row, inbox))
    fields = {"tool", "to", "summary"} | (
        {"kind", "text"} if tool == "propose" else {"proposal"}
    )
    if action.keys() != fields:
        raise project.ActionFormatError(
            f"{tool} 仅接受字段 {', '.join(sorted(fields))}。"
        )
    summary = clean(action["summary"], 1200)
    recipient = action["to"]
    msg = dict(id=f"{member}:{row['calls']}", sender=member, to=recipient, at=time())
    if tool == "propose":
        kind = action["kind"]
        if not isinstance(kind, str) or kind not in KINDS:
            raise project.ActionFormatError(
                "kind 必须是 interface、experiment 或 review。"
            )
        description = clean(action["text"], 1200)
        msg.update(text=f"提议{KINDS[kind]} · {description}", agreement_kind=kind)
        if any(
            p["sender"] == member and p["to"] == recipient and p["text"] == msg["text"]
            for p in proposals.values()
        ):
            return dict(
                recorded=False, duplicate=True, hint="已有相同提议，查看原提议状态。"
            )
    else:
        reference = action["proposal"]
        proposal = proposals.get(reference) if isinstance(reference, str) else None
        if not proposal or proposal["to"] != member or proposal["sender"] != recipient:
            raise ValueError(
                "only the addressed member can respond to a received proposal"
            )
        if proposal["status"] != "pending":
            raise project.ActionFormatError("这条提议已答复，请使用原记录。")
        status = "accepted" if tool == "accept" else "declined"
        label = "同意" if tool == "accept" else "有分歧"
        msg.update(
            proposal=reference,
            agreement_reply=status,
            text=f"{label} {reference} · {summary}",
        )
    event.update(message=msg, summary=summary)
    row["memory"] = summary
    return dict(recorded=True, message=msg["id"])


def test_evidence(result, digest):
    # Ignore pytest's runtime and traceback line offsets, keep assertion values.
    output = re.sub(r"\bin \d+(?:\.\d+)?s(?=\s*=*\s*$)", "", result["output"])
    output = re.sub(r"(?m)^(\S+\.py):\d+:", r"\1:", output)
    return digest([result["code"], result["cases"], output])


def check_revision(row, dev, digest):
    """Compare verified outcomes across edits, independently of exact-action retries."""
    state = row.setdefault("verification", {})
    state.pop("edits", None)
    if dev.last["ok"]:
        row.pop("verification", None)
        return
    revision = digest(dev.files)
    evidence = test_evidence(dev.last, digest)
    if state.get("evidence") != evidence:
        state.update(evidence=evidence, revision=revision, repeats=0, warned=False)
        return
    if state["revision"] == revision:
        return  # A second check of the same files is handled by observe().
    state.update(revision=revision, repeats=state["repeats"] + 1)
    if state["repeats"] >= STOP_AFTER and state.get("warned"):
        return "stopped"
    if state["repeats"] >= WARN_AFTER and not state.get("warned"):
        return "warned"


def observe(row, action, event, result, dev, digest):
    """Count consecutive revisits to an operation and result within recent work."""
    tool = action["tool"]
    if tool in OBSERVATIONS and dev:
        if tool == "read_file":
            action = dict(action, start=action.get("start", 1))
        if tool == "run_tests":
            # Keep failure details as evidence, ignoring pytest's elapsed seconds.
            output = re.sub(r"\bin \d+(?:\.\d+)?s(?=\s*=*\s*$)", "", result["output"])
            result = [dev.last["code"], dev.last["cases"], output]
        key = digest([action, result, digest(dev.files)])
    elif "delta" in event and dev:
        key = digest(["revision", digest(dev.files)])
    elif tool=="experiment" and isinstance(result,dict) and result.get("status")=="duplicate":
        key=digest([tool,result["duplicate_of"]])
    elif tool in {"send", "propose", "discuss"}:
        key = digest([tool, action.get("to"), action.get("kind"), action["text"].strip()])
    else:
        row.pop("repetition", None)
        return None

    state = row.get("repetition", {})
    recent = state.get("recent", [])
    repeats = state.get("repeats", 0) + 1 if key in recent else 0
    row["repetition"] = dict(recent=(recent + [key])[-12:], repeats=repeats)
    if repeats >= STOP_AFTER:
        return "stopped"
    if repeats >= WARN_AFTER:
        return "warned"
    return None


def feedback(row, action, event, result, dev, digest, check=None):
    """One response and at most one escalation per completed action."""
    repeat = observe(row, action, event, result, dev, digest)
    if action["tool"] in {"finish", "wait"}:
        return result
    if dev and action["tool"] == "run_tests":
        check = check_revision(row, dev, digest) or check
    if "delta" in event:
        state = row.setdefault("verification", {})
        state["edits"] = state.get("edits", 0) + 1
        if state["edits"] == UNVERIFIED_EDITS and not (repeat or check):
            event.update(progress="warned", cause="unverified_edits")
            return dict(no_progress=UNTESTED, result=result)
    if check and repeat != "stopped":
        event.update(progress=check, cause="same_failure")
        row["verification"]["warned"] = True
        reason = SAME_FAILURE
    elif repeat:
        if row["repetition"]["repeats"] == WARN_AFTER or repeat == "stopped":
            event["progress"] = repeat
        reason = STOPPED if repeat == "stopped" else WARNING
    else:
        return result
    if event.get("progress") == "stopped":
        event["error"] = reason
        row.update(status="failed", phase="stopped", error="NoProgress")
    return dict(no_progress=reason, result=result)
