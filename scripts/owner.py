"""Event-driven handoff to Astra. Called only under this run's scheduler lock."""

from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import contextmanager, nullcontext
import fcntl
import hashlib
import json
import sys
import time

import astra
import lead
import lead_chat
import host_jobs
import lifetime
import roster
import project
import study

MAX_ACTIVE_LEADS = 5


class LeadSlotsBusy(RuntimeError):
    pass


@contextmanager
def lead_slot(state):
    """Hold one lead slot across both Astra decisions and member work."""
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    for index in range(MAX_ACTIVE_LEADS):
        with (state / f"astra-lead-{index}.lock").open("a") as slot:
            try:
                fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue  # Another scheduler owns this slot.
            yield
            return
    raise LeadSlotsBusy("all Astra lead slots are busy; resume when a slot is free")


def history(path):
    file = path / ".decisions.json"
    if file.is_symlink():
        raise ValueError("invalid decision journal")
    if not file.exists():
        return []
    obj = json.loads(file.read_text())
    if obj["run"] != path.name or not isinstance(obj["items"], list):
        raise ValueError("mismatched decision journal")
    return obj["items"]


def closure(path):
    """Only an explicit terminal owner decision seals a run, never chat text."""
    log = history(path)
    if log and log[-1].get("terminal") is True:
        if log[-1]["action"] not in ("complete", "terminate"):
            raise ValueError("invalid terminal decision")
        return log[-1]
    return None


def require_open(path):
    if closed := closure(path):
        state = "terminated" if closed["action"] == "terminate" else "completed"
        raise RuntimeError(f"batch {state} by owner, start a new batch")


def key(rows, mail, lead_seen=""):
    # Do not include elapsed time or clock checkpoints in a handoff identity.
    material = [
        (name, r["status"], r.get("calls", 0), r.get("checksum"), r.get("received", []))
        for name, r in sorted(rows.items())
    ]
    return hashlib.sha256(
        json.dumps(
            [material, mail, lead_seen] if lead_seen else [material, mail],
            sort_keys=True,
        ).encode()
    ).hexdigest()


def incident_id(row):
    return f"{row.get('calls', 0)}:{row.get('error', '')}:{row.get('finished', 0)}"


def release_complete(plan, item):
    # A standalone release leaves no future event to wake the research lead.
    return (bool(plan["team"].get("study")) and item["action"] == "wait"
            and not any(item.get(k) for k in ("notice","read_evidence","wait_for","assignments"))
            and bool(item.get("controls"))
            and all(c["action"] == "end" for c in item["controls"]))


def describe(path, plan, rows, mail, info, *, lead_seen=None):
    log = history(path)
    if log and log[-1].get("terminal") is True:
        info.update(
            state="terminated" if log[-1]["action"] == "terminate" else "completed",
            decision=log[-1],
            decision_count=len(log),
            ready=[],
            sleeping=[],
            can_decide=False,
        )
        # Terminal runs have no live roster. Keep historical deliveries and controls intact.
        if "roster" in info:
            info["roster"]["count"] = 0
            info["lead_lifetime"]["state"] = "end"
            for member in info["member_lifetimes"].values():
                member.update(state="end", auto_sleep=False)
        return
    if not info["auto_decide"]:
        return
    if lead_seen is None and info.get("lead_chat"):
        import flow

        chat = lead_chat.for_run(flow, path, plan)
        lead_seen = lead_chat.incoming(chat.dialogue(), path)
    if info.get("lead")=="astra":
        info["lead_effort"]=astra.LEAD_EFFORT
    if (path / host_jobs.PROFILE).exists():
        import flow

        profile = host_jobs.profile(flow, path)
        menu = host_jobs.menu(path, profile)
        info["host_receipts"] = menu["host_receipts"]
        if "research" in menu:
            info["research"] = menu["research"]
        info["lead_effort"] = profile["effort"]
        info["host_deadline"] = profile["deadline"]
        info["remaining_seconds"] = min(
            info["remaining_seconds"], max(0, int(profile["deadline"] - time.time()))
        )
        if not info["remaining_seconds"]:
            info.update(state="budget", ready=[])
    if plan["team"].get("lead_model") == "sol":
        info.update(lead_model="gpt-6.2-sol",lead_effort="max",lead_provider="tal")
    current = log[-1] if log and log[-1]["key"] == key(rows, mail, lead_seen) else None
    if current and current["action"]=="wait" and "study" in plan["team"]:
        if current.get("independent"):
            import flow
            if lead_chat.for_run(flow, path, plan).opening_ready():
                current = None
        state = study.read(path/".study-state.json", {})
        if current and (current.get("replan") or release_complete(plan, current) or (
                state.get("number") == current["number"] and state.get("state") in
                ("available", "elapsed", "timeout", "recheck"))):
            current=None
    info.update(
        decision=current,
        decision_count=len(log),
        can_decide=(
            info["state"] in ("submitted", "sleeping")
            or (info.get("lead") == "astra" and info["state"] == "blocked")
        )
        and info["remaining_seconds"] > 0
        and (
            not current
            or current["action"]
            in (
                "continue",
                "owner_reply",
                "dispatch",
                "error",
                "reviewing",
                "superseded",
                "message",
                "experiment",
            )
        ),
    )


def validate(reply, rows, prior):
    if (
        not isinstance(reply, dict)
        or set(reply) != {"action", "reason", "to", "text"}
        or not all(type(v) is str for v in reply.values())
    ):
        raise ValueError("invalid decision fields")
    action = reply["action"]
    if action not in ("continue", "complete", "wait"):
        raise ValueError("unknown decision")
    if not reply["reason"].strip() or len(reply["reason"]) > 1000:
        raise ValueError("missing or overlong decision reason")
    project.safe_text(reply["reason"])
    if action == "continue":
        if (
            reply["to"] not in rows
            or not reply["text"].strip()
            or len(reply["text"]) > 2000
        ):
            raise ValueError("invalid follow-up")
        project.safe_text(reply["text"])
        if any(
            d.get("action") == "continue"
            and d.get("to") == reply["to"]
            and d.get("text", "").strip() == reply["text"].strip()
            for d in prior[-8:]
        ):
            raise ValueError("duplicate follow-up")
    elif reply["text"] or reply["to"]:
        raise ValueError("non-dispatch decision has a recipient")
    return reply


def evidence(flow, plan, rows, external, log, integration, remaining):
    members = {}
    delegated = plan["team"].get("lead") == "astra"
    policies = lifetime.policies(log) if delegated else {}
    # Lead orders already appear in previous; reserve the exchange window
    # for peer findings and external evidence, even after a large fan-out.
    exchanges = [m for m in flow.team.messages(rows, external) if not m.get("decision")]
    unread = flow.team.inboxes(rows, external)
    for t in plan["tasks"]:
        name = t["id"]
        r = rows[name]
        v = r.get("validation") or {}
        members[name] = dict(
            **({"current_profile":r["display_profile"]} if r.get("display_profile") else {}),
            role=t["role"],
            task=t["task"][:1200],
            status=r["status"],
            result=r.get("answer") or r.get("memory", ""),
            tests={
                k: v.get(k) for k in ("passed", "total", "replayed", "stale") if k in v
            },
            diff=v.get("diff", "")[: min(8000, 28000 // len(rows))],
        )
        if delegated:
            if r["status"] in ("failed", "uncertain"):
                last = next(
                    (
                        e
                        for e in reversed(r.get("events", []))
                        if e.get("round") == r.get("calls") and e.get("error")
                    ),
                    {},
                )
                reason = str(last.get("error", ""))[:240]
                if reason.startswith("Extra data"):
                    reason = "JSON 后有多余内容，每轮只允许一个操作对象"
                elif reason == "operation or path not authorized":
                    reason = "操作或路径未授权，核对允许的操作、路径和文件是否已创建"
                project.safe_text(reason)
                members[name]["incident"] = dict(
                    error=r.get("error", "unknown"),
                    reason=reason,
                    calls=r.get("calls", 0),
                    checkpoint=bool(r.get("checkpoint")),
                    previous_checks=r.get("prevention", []),
                    prior_repairs=sum(
                        bool(e.get("decision"))
                        for e in r.get("events", [])
                        if e.get("tool") == "recover"
                    ),
                )
                if last.get("self_correction") == "escalated":
                    previous = next(
                        (
                            e
                            for e in reversed(r["events"])
                            if e.get("self_correction") == "offered"
                            and e.get("round") == r["calls"] - 1
                        ),
                        None,
                    )
                    if previous:
                        members[name]["incident"]["previous_hint"] = project.safe_text(
                            previous["error"][:220]
                        )
            scope = t.get("project", {})
            members[name]["lifetime"] = dict(
                lifetime.snapshot(r, policies.get(name, {}), unread[name]),
                ceiling=min(
                    plan["team"]["seconds"],
                    scope.get("seconds", plan["team"]["seconds"]),
                ),
                unread=len(unread[name]),
            )
            members[name].update(
                optional=name in plan["team"].get("reserve",[]),
                task=t["task"],
                difficulty=t.get(
                    "difficulty", "hard" if t["model"] != "flash" else "unspecified"
                ),
                model=t["model"],
                writable=scope.get("write", []) + scope.get("create", []),
                tests_authorized=scope.get("tests", [])
                + list(scope.get("acceptance", {})),
            )
    return dict(
        goal=plan["team"]["goal"],
        acceptance=plan["team"]["acceptance"],
        members=members,
        exchanges=[
            {
                k: m[k]
                for k in (
                    "id",
                    "sender",
                    "to",
                    "text",
                    "tests",
                    "discussion",
                    "agreement_kind",
                    "proposal",
                    "agreement_reply",
                )
                if k in m
            }
            for m in exchanges
        ],
        previous=[
            {
                k: m[k]
                for k in (
                    "action",
                    "reason",
                    "to",
                    "text",
                    "assignments",
                    "host_job",
                    "host_choices",
                )
                if k in m
            }
            for m in log[-5:]
        ],
        combined_tests=integration,
        remaining_seconds=int(remaining),
    )


def review(
    flow,
    path,
    plan,
    rows,
    external,
    log,
    clock,
    *,
    peer=None,
    messages=(),
    allow_host=True,
):
    combined = None
    unread = flow.team.inboxes(rows, external)
    policies=lifetime.policies(log)
    submitted = all(flow.team.settled(plan,n,r,policies) and not unread[n] for n, r in rows.items())
    if submitted and any("project" in t for t in plan["tasks"]):
        checks = flow.integrate_locked(path, timeout=min(35, clock.remaining()))
        combined = {k: checks[k] for k in ("ok", "passed", "total", "files")}
    packet = evidence(flow, plan, rows, external, log, combined, clock.remaining())
    if peer is not None:
        packet["peer"] = {"id": peer.name, "role": "同轮 Astra"}
        packet["lead_messages"] = list(messages)
        if plan["team"].get("lead_count",2)>2:
            group=lead_chat.for_run(flow,path,plan)
            packet["peers"]={p.name:flow.payload_for(p)["plan"]["title"] for p in group.peers()}
    # Filter evidence again on the boundary from TAL to the owner.
    for m in packet["exchanges"]:
        project.safe_text(m["text"])
    for m in packet["members"].values():
        for field in ("task", "result", "diff"):
            if m[field]:
                project.safe_text(m[field])
    with flow.gate(path):
        if (
            flow.paused(path)
            or external != flow.team.owner_mail(path)
            or clock.remaining() <= 0
        ):
            return None
    delegated = plan["team"].get("lead") == "astra"
    if delegated:
        packet["roster"] = roster.describe(plan, rows, log, allow_host)
        if identity := plan["team"].get("lead_identity"):
            packet["lead_identity"] = identity
            if identity["mode"] == "research":
                packet["prior_lessons"] = flow.payload_for(path)["prior_lessons"]
    ask = astra.lead if delegated else astra.decide
    if plan["team"].get("lead_model") == "sol":
        from functools import partial
        ask = partial(ask,lead_model="sol")
    profile = host_jobs.profile(flow, path) if delegated else None
    if profile and allow_host:
        packet.update(host_jobs.menu(path, profile))
        import member_lab
        if (path / member_lab.GRANT).is_file():
            import lab_snapshot
            packet["snapshots"]=lab_snapshot.menu(flow,path)
            packet["results"]=member_lab.shared(path)
            packet["division"] = member_lab.division(rows, log, policies)
            packet["member_lab"] = member_lab.REPORT + "全体助手已获同等研发环境，可独立执行experiment和host_job。按需并行分派真实研发和复验，主机任务共用一次性名额，避免争用。明确分配并要求及时finish，避免空转。"

    config=plan["team"].get("study")
    if config:
        study.augment(packet,path,config,log)
        state=packet["study_state"]
        if config.get("inquiry") and peer is not None and not study.inquiry.opening(log):
            # Neither messages, shared results nor peer roles enter the first turn.
            for k in ("peer", "peers", "lead_messages"):
                packet.pop(k, None)
            state["independent"] = True
            answer = ask(packet, path / ".owner", min(plan["timeout"], clock.remaining()),
                         **({"effort": profile["effort"]} if profile else {}))
            return study.inquiry.initial(answer, study.text)
        if config.get("agenda"):
            state["agenda"] = study.agenda.context(log, rows)
            if config.get("share_results"):
                state["peer_topics"] = study.agenda.peers(lead_chat.for_run(flow, path, plan))
        if config.get("inquiry"):
            state["inquiry"] = study.inquiry.context(log, messages, path.name, study.agenda.notes(rows))
            peers = list(packet.get("peers") or ([peer.name] if peer else []))
            routes = study.inquiry.addresses(peers, messages, path.name)
            # Do not activate reserves or bypass an explicit sleep via conversation.
            for name, row in rows.items():
                if (row["status"] == "done" and not unread[name]
                        and lifetime.member(row, policies.get(name, {}))["state"] == "active"):
                    routes["member:"+name] = "member:"+name
            answered={d.get("reply_to") for d in log if d.get("action")=="owner_reply"}
            for m in external:
                if m["to"]=="@lead" and m["sender"]=="@owner" and m["id"] not in answered:
                    routes[m["id"]]="@owner"
            state["addresses"] = routes
        if config.get("planning"):
            group=lead_chat.for_run(flow,path,plan) if config.get("share_results") else None
            findings=study.portfolio.inventory(group)
            state["branches"]=study.portfolio.branches(log, findings)
            state["trial_stats"]=study.portfolio.statistics(path)
            if packet.get("prior_lessons"):
                import lead_memory
                state["memory_alerts"] = lead_memory.alerts(flow, flow.payload_for(path))
            if group:
                state["findings"]=findings
        if config.get("goal_mode") or config.get("planning"):
            import goal_evidence
            state=packet["study_state"]
            state["receipts"]=goal_evidence.catalog(flow,path,rows,state.get("goal_review",{}))
    raw = ask(
        packet,
        path / ".owner",
        min(plan["timeout"], clock.remaining()),
        **({"effort": profile["effort"]} if profile else {}),
    )
    extra={}
    if not isinstance(raw,dict):
        raise ValueError("expected a structured decision")
    raw = dict(raw)
    if config and config.get("inquiry") and raw.get("read_evidence") and "action" not in raw:
        return study.inquiry.read_request(raw, config, log, study.text)
    if config and config.get("inquiry") and "say" in raw:
        return study.inquiry.converse(raw, state, log, study.text)
    hires = raw.pop("hires", []) if delegated else []
    if config:
        try:
            raw,extra=study.extract(raw,config,log,state.get("receipts"),peer=peer is not None)
            if extra.get("goal_review"):
                extra["core_metrics"] = study.core_metrics(extra["goal_review"], config["goal_mode"])
                extra["owner_request"] = flow.digest([m for m in external if m.get("sender") != "astra"])
        except study.MixedStudyWait:
            # Reject all side effects, and let the existing bounded recheck handle it.
            hint = "本次未执行。read_evidence、wait_for 或 decision/blocked 通知须独立 wait，清空 controls、hires、assignments、消息与实验。先读资料，另轮处理成员。"
            if config.get("inquiry"):
                return study.inquiry.invalid(log, hint)
            return dict(action="wait", reason=hint, validation_feedback=hint,
                        notice="blocked", wait_for="", read_evidence="", assignments=[],
                        combined_tests=None)
        if study.agenda.needs_redirect(raw, extra):
            # No queued work, releases, publication or snapshot changes on rejection.
            retry = not (log and log[-1].get("replan"))
            hint = "有效单位未达门槛，未启动比较。先查覆盖与可比性，提出能推翻原假设的诊断，或说明瓶颈并停止本方向。"
            return dict(action="wait", reason=hint, validation_feedback=hint, replan=retry,
                        report=dict(extra["report"], finding=hint), support=extra["support"],
                        notice="" if retry else "decision", wait_for="", read_evidence="",
                        assignments=[], combined_tests=None)
        if config.get("inquiry"):
            b = raw["branch"]
            previous = state["branches"].get(b["id"])
            if previous and any(previous[k] != b[k] for k in ("parent", "hypothesis", "stop_when")):
                return study.inquiry.invalid(log, "本次未执行。继续或关闭已有分支用 branch.existing 选择原 ID；新假设请另取 ID。")
            hint = study.inquiry.redirect(raw, extra, state, log, peer is not None)
            if hint:
                return study.inquiry.reject(hint, log, extra, raw["branch"])
        if config.get("planning"):
            try:
                extra.update(study.portfolio.extract(raw,state,path.name,config.get("share_results"),study.text))
                if extra.get("support", {}).get("sufficient") is False and extra.get("publication", {}).get("receipt"):
                    extra["publication"]["diagnostic"] = True
            except study.portfolio.UnmeasuredPublication:
                hint = "本次未执行。publication 只能引用当前有效的 measured 回执。仅实现、过期或缺失时清空发布字段，独立继续研究。"
                if config.get("inquiry"):
                    return study.inquiry.invalid(log, hint)
                return dict(action="wait", reason=hint, validation_feedback=hint,
                            notice="blocked", wait_for="", read_evidence="", assignments=[],
                            combined_tests=None)
            except study.portfolio.InactiveBranchWork:
                # Reject the entire proposal. Only a fresh decision may authorize work.
                hint = "本次未执行。done、stopped、paused 不能同时提交实验或派工。请另用 explore、verify、scale 活跃分支，完成后再独立结案。"
                if config.get("inquiry"):
                    return study.inquiry.invalid(log, hint)
                return dict(action="wait", reason=hint, validation_feedback=hint,
                            notice="blocked", wait_for="", read_evidence="", assignments=[],
                            combined_tests=None)
    parallel = bool(packet.get("member_lab") and raw.get("action")=="dispatch"
                    and raw.get("assignments") and not raw.get("controls") and not raw.get("message")
                    and (raw.get("python") or raw.get("host_job")))
    if parallel:
        assignments = raw["assignments"]
        raw = dict(raw,action="wait",assignments=[])
    raw, choice, choices = host_jobs.select(raw, packet)
    recipient = raw.pop("recipient","") if "peers" in packet else ""
    if "peers" in packet and (recipient not in packet["peers"] if raw.get("action")=="message" else recipient!=""):
        raise ValueError("invalid collaboration recipient")
    source = raw.pop("python","") if "research" in packet else ""
    if not isinstance(source,str) or source and (choice or raw.get("action")!="wait" or any(raw.get(k) for k in ("assignments","controls","message"))):
        raise ValueError("invalid research action")
    if parallel:
        raw.update(action="dispatch",assignments=assignments)
    budget = {n: m["lifetime"]["ceiling"] for n,m in packet["members"].items()} if delegated else {}
    if hires != []:
        if not allow_host or parallel or source or choice:
            raise ValueError("hire at a safe dispatch boundary")
        if not isinstance(raw.get("controls", []),list):
            raise ValueError("invalid member controls")
        releases = {c["to"] for c in raw.get("controls", [])
                    if isinstance(c,dict) and c.get("action")=="end" and isinstance(c.get("to"),str)}
        roster.validate(hires,plan,rows,log,raw.get("action"),releases)
        rows = dict(rows)
        for h in hires:
            rows[h["id"]] = roster.seed(path,h["id"])
            budget[h["id"]] = plan["team"]["seconds"]
    reply = (
        lead.validate(
            raw,
            rows,
            [x for x in log if x.get("action")!="message" or x.get("recipient","")==recipient],
            chat=peer is not None, removable=plan["team"].get("reserve",()),
            budget=budget,
        )
        if delegated
        else validate(raw, rows, log)
    )
    releases = roster.ended([reply])
    if releases and (not allow_host or source or choice):
        raise ValueError("release at a safe decision boundary")
    roster.guard_release(flow,path,rows,external,releases,packet.get("host_receipts", {}))
    if releases and reply["action"]=="handoff" and not any("project" in t for t in plan["tasks"]):
        updated = lifetime.policies([*log,reply])
        submitted = all(flow.team.settled(plan,n,r,updated) and not unread[n] for n,r in rows.items())
    if hires:
        ordered = {a["to"] for a in reply["assignments"]}
        if any(h["id"] not in ordered for h in hires):
            raise ValueError("new assistant requires initial assignment")
        reply["hires"] = hires
        reply["handover"] = roster.handover(hires,rows,packet.get("results", []))
    if reply["action"] in ("complete", "handoff") and (
        not submitted or combined is not None and not combined["ok"]
    ):
        raise ValueError("unverified completion")
    if recipient and reply["action"]=="message":
        reply["recipient"]=recipient
    if source:
        last = (packet.get("research") or {}).get("last") or {}
        previous = next((x for x in reversed(log) if x["action"] == "experiment"), {})
        if (not parallel and extra.get("branch") and last.get("status") == "duplicate"
                and previous.get("python", "").strip() == source.strip()
                and previous.get("branch", {}).get("repeat_reason") == extra["branch"]["repeat_reason"]):
            reply.update(action="wait", reason="重复请求未执行，先核对原回执，调整方法或补充独立复验依据")
            extra["notice"] = "blocked"
        else:
            reply.update(action="experiment",python=project.safe_text(source))
    if choice:
        reply.update(action="experiment", host_job=choice, host_choices=choices)
    return dict(reply, combined_tests=combined,**extra)


def decide_once(flow, path, plan, rows, *, incident_clock=None):
    # The CLI, --tell and the board all hold the same flock. The short gate
    # serializes pause, external evidence and dispatch, never model inference.
    file = path / ".decisions.json"
    chat = lead_chat.for_run(flow, path, plan)
    with flow.gate(path), chat.gate() if chat else nullcontext():
        peer = chat.peer() if chat else None
        messages = chat.dialogue() if chat else ()
        seen = lead_chat.incoming(messages, path)
        external = flow.team.owner_mail(path)
        info = flow.team.overview(path, plan, rows, external, lead_seen=seen)
        if flow.paused(path):
            return "stop"
        if info["state"] == "ready":
            return "again"
        if not info["can_decide"]:
            return (
                "done"
                if (info["decision"] or {}).get("action")
                in ("wait", "complete", "handoff")
                else "stop"
            )
        log = history(path)
        token = key(rows, external, seen)
        item = info["decision"]
        reuse = item is not None and item["action"] in ("continue", "dispatch")
        if not reuse:
            item = dict(
                key=token,
                action="reviewing",
                at=time.time(),
                model=astra.source_model(path),
                provider="openai",
                effort=(host_jobs.profile(flow, path) or {}).get(
                    "effort", astra.LEAD_EFFORT
                )
                if plan["team"].get("lead")
                else astra.EFFORT,
                number=len(log) + 1,
                **({"source": "lead"} if plan["team"].get("lead") else {}),
                **({"lead_seen": seen} if chat else {}),
            )
            if plan["team"].get("lead_model") == "sol":
                item.update(provider="tal",model=flow.swarm.MODELS["sol"],effort=flow.swarm.DEFAULT_EFFORT)
            log.append(item)
            flow.save(file, dict(run=path.name, items=log))
        else:
            item = log[-1]
    if not reuse:
        clock = incident_clock or flow.team.ActiveClock(flow, path, plan, rows)
        if incident_clock is None:
            clock.start()
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                job = pool.submit(
                    review,
                    flow,
                    path,
                    plan,
                    rows,
                    external,
                    log[:-1],
                    clock,
                    **({"allow_host": False} if incident_clock is not None else {}),
                    **({"peer": peer, "messages": messages} if chat else {}),
                )
                while not wait([job], timeout=1).done:
                    if incident_clock is None:
                        clock.checkpoint()
                result = job.result()
            if result is None:
                item.update(action="superseded", reason="决策前已暂停或收到新证据")
            else:
                item.update(result)
        except (
            OSError,
            RuntimeError,
            ValueError,
            KeyError,
            TypeError,
        ) as exc:
            print(
                f"{path.name} owner review failed: {type(exc).__name__}",
                file=sys.stderr,
            )
            item.update(
                action="error",
                error=type(exc).__name__,
                reason="决策未完成，保留原交付，核对后可重试。",
            )
        finally:
            if incident_clock is None:
                clock.stop()
        item.update(ended=time.time())
    with flow.gate(path), chat.gate() if chat else nullcontext():
        latest = flow.team.owner_mail(path)
        new_peer_evidence = (
            chat and lead_chat.incoming(chat.dialogue(), path) != seen
        )
        if item.get("hires") and item["action"]=="dispatch" and not reuse:
            if (flow.paused(path) or lifetime.held(path) or external != latest
                    or new_peer_evidence or clock.remaining() <= 0):
                item.update(action="superseded", reason="名册变更前状态已更新，重新检查")
            else:
                roster.prepare(flow,path,item,rows)
                # Crash recovery matches the decision against the expanded set of rows.
                token = item["key"] = key(rows,latest,seen)
        if item["action"] == "message":
            if item.get("recipient"):
                peer=next(p for p in chat.peers() if p.name==item["recipient"])
            if flow.paused(path):
                item.update(action="superseded", reason="本批次已暂停，消息未投递。")
            elif closure(peer) or lifetime.ended(peer):
                item.update(action="wait", reason="对方已结束，消息未投递。")
        if item.get("discussion") and item["action"] in ("owner_reply","continue") and (
            flow.paused(path) or lifetime.held(path) or not reuse and clock.remaining()<=0):
            item.update(action="superseded",reason="对话在暂停或预算到期后未投递")
        if latest != external or (new_peer_evidence and item["action"] != "message"
                                  and not item.get("independent")):
            item.update(action="superseded", reason="收到更新的证据，原决策未执行")
        elif roster.ended([item]) and (flow.paused(path) or lifetime.held(path)):
            item.update(action="superseded", reason="已暂停，保留当前成员")
        elif item["action"] == "complete":
            item.update(terminal=True, reply="已完成")
        if item.get("publication") and (new_peer_evidence or flow.paused(path) or lifetime.held(path)):
            item.update(action="superseded",reason="暂停或收到新证据，重新检查发布条件")
        if item.get("report"):
            study.prepare(flow,path,item,log)
        flow.save(file, dict(run=path.name, items=log))
        if item.get("report"):
            study.commit(flow,path,item)
        if item.get("independent") and item["action"] == "wait" and chat.opening_ready():
            for target in chat.peers():
                if not study.inquiry.opening(history(target)):
                    continue
                try:
                    chat.wake(target)
                except OSError as exc:
                    print(f"{target.name} inquiry wake failed: {type(exc).__name__}: {exc}", file=sys.stderr)
            return "stop" if flow.paused(path) else "again"
        if item.get("publication") and item["action"]!="superseded":
            for target in chat.peers():
                if chat.can_share(target):
                    try:
                        chat.wake(target)
                    except OSError as exc:
                        print(f"{target.name} shared result wake failed: {type(exc).__name__}: {exc}",file=sys.stderr)
        if item["action"] == "message":
            try:
                chat.wake(peer)
            except OSError as exc:
                print(
                    f"{peer.name} Astra wake failed: {type(exc).__name__}: {exc}",
                    file=sys.stderr,
                )
            return "again"
        if item["action"] == "owner_reply":
            return "again"
        if item.get("terminal"):
            return "done"
        if flow.paused(path):
            return "stop"
        if latest != external or new_peer_evidence:
            return "again"
        if item["action"] == "experiment" and not item.get("assignments"):
            return "experiment"
        if item["action"] in ("wait", "handoff"):
            if item.get("replan") or release_complete(plan, item):
                return "again"
            if (
                item.get("controls")
                and flow.team.overview(path, plan, rows, latest, lead_seen=seen)[
                    "ready"
                ]
            ):
                return "again"
            return "done"
        if (
            item["action"] not in ("continue", "dispatch", "experiment")
            or lifetime.lead_state(path, plan["team"], flow.team.elapsed(path, rows))[
                "remaining"
            ]
            <= 0
        ):
            return "stop"
        # If interrupted after saving the answer, replay only this local append.
        # Once saved, the mailbox changes the key and the member owns the next turn.
        now = time.time()
        if item["action"] in ("dispatch","experiment"):
            # Commit the entire fan-out as one mailbox replacement, also on resume.
            outbox = [
                dict(
                    id=f"astra:lead_{token}_{i}",
                    sender="astra",
                    to=a["to"],
                    text=a["text"] + "\n验收要求：" + a["acceptance"]
                         + item.get("handover",{}).get(a["to"],""),
                    at=now,
                    decision=token,
                    **(
                        {"repair_for": incident_id(rows[a["to"]])}
                        if rows[a["to"]]["status"] == "failed"
                        else {}
                    ),
                )
                for i, a in enumerate(item["assignments"])
            ]
        else:
            outbox = [
                dict(
                    id="astra:auto_" + token,
                    sender="astra",
                    to=item["to"],
                    text=item["text"],
                    **({"discussion":item["discussion"]} if item.get("discussion") else {}),
                    at=now,
                )
            ]
        flow.save(path / ".mail.json", latest + outbox)
        return "experiment" if item["action"] == "experiment" else "again"


def run(flow, path, plan, rows, retry_uncertain, only):
    while True:
        ok = flow.team.run(flow, path, plan, rows, retry_uncertain, only)
        if not plan["team"]["auto_decide"]:
            return ok
        study_team="study" in plan["team"]
        if not ok and (flow.paused(path) or not study_team and not (path / host_jobs.PROFILE).is_file()):
            return False
        plan, rows = flow.load(path)
        if not ok:
            info = flow.team.overview(path, plan, rows)
            if info["state"] != "blocked" or not info["can_decide"]:
                if study_team and info["state"]=="blocked":
                    study.rearm(flow,path,plan)
                return False
        outcome = decide_once(flow, path, plan, rows)
        if outcome == "experiment":
            decision = history(path)[-1]
            def execute(timer):
                if "python" in decision:
                    import research
                    research.run(flow,path,decision,timer)
                else:
                    host_jobs.run(flow,path,plan,rows,decision["host_job"],
                                  decision["host_choices"],shared_clock=timer)
            if (path/".member-lab.json").is_file():
                flow.team.run(flow,path,plan,rows,background=execute)
            else:
                timer=flow.team.ActiveClock(flow,path,plan,rows)
                timer.start()
                try:
                    execute(timer)
                finally:
                    timer.stop()
            outcome = "again"
            if "study" in plan["team"]:
                study.record_work(flow,path,decision)
        if outcome == "done" and study_team:
            study.rearm(flow,path,plan)
        if outcome != "again":
            return outcome == "done"
        plan, rows = flow.load(path)
        retry_uncertain, only = False, None
