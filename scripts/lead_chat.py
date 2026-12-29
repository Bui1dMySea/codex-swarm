"""Opt-in mailbox for two to five Astra leads within one collaboration."""

from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import portfolio
import inquiry
import time


class Round:
    def __init__(self, flow, run, payload):
        self.flow = flow
        self.run = run
        self.cwd = payload["cwd"]
        self.count = payload["plan"]["team"].get("lead_count",2)
        self.directory = (
            run.parent
            / ".lead-chat"
            / flow.digest([self.cwd, payload["plan"]["collaboration_id"]])
        )
        self.roster = self.directory / "members.json"

    @contextmanager
    def gate(self):
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (self.directory / "round.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def members(self):
        if self.roster.is_symlink():
            raise ValueError("invalid Astra roster path")
        ids = json.loads(self.roster.read_text()) if self.roster.exists() else []
        if (
            type(ids) is not list
            or len(ids) > 5
            or any(
                type(name) is not str or not re.fullmatch("[0-9a-f]{32}", name)
                for name in ids
            )
            or len(set(ids)) != len(ids)
        ):
            raise ValueError("invalid Astra roster")
        return [
            self.run.parent / name
            for name in ids
            if not (self.run.parent / name).is_symlink()
            and (self.run.parent / name / ".plan.json").is_file()
            and not (self.run.parent / name / ".plan.json").is_symlink()
        ]

    def peer(self):
        members = self.members()
        return (
            next((p for p in members if p != self.run), None)
            if self.run in members
            else None
        )

    def reserve(self):
        members = self.members()
        if any(self.flow.payload_for(p)["plan"]["team"].get("lead_count",2)!=self.count for p in members):
            raise ValueError("lead_count disagrees with the registered team")
        if len(members)>=self.count and self.count>2:
            raise ValueError("Astra roster full")
        if len(members) >= self.count:
            raise ValueError(
                "this Astra conversation already has two members; use a new collaboration_id"
            )
        # An interrupted creation has no published plan and releases its reservation.
        self.flow.save(self.roster, [p.name for p in members] + [self.run.name])

    def peers(self):
        return [p for p in self.members() if p != self.run]

    def can_share(self, peer):
        members = self.members()
        if self.run not in members or peer not in members:
            return False
        for member in {self.run, peer}:
            payload = self.flow.payload_for(member)
            if (not portfolio.sharing(payload["plan"]) or payload["cwd"] != self.cwd
                    or Round(self.flow, member, payload).directory != self.directory):
                return False
        return True

    def dialogue(self):
        return sorted((msg for p in self.peers() for msg in self.messages(p)),key=lambda m:(m["at"],m["id"]))

    def messages(self, peer):
        if peer is None:
            return []
        messages=list(
                dict(
                    id=f"{source.name}:{item['number']}",
                    sender=source.name,
                    to=target.name,
                    text=item["message"],
                    **({"discussion": item["discussion"]} if item.get("discussion") else {}),
                    **({"reply_to":item["reply_to"]} if item.get("reply_to") else {}),
                    at=item["ended"],
                )
                for source, target in ((self.run, peer), (peer, self.run))
                for item in self.flow.owner.history(source)
                if item["action"] == "message" and item.get("recipient",target.name if self.count==2 else None)==target.name
        )
        if self.can_share(peer):
            for source,target in ((self.run,peer),(peer,self.run)):
                for post in portfolio.outputs(source.name,self.flow.owner.history(source)):
                    label="撤回 "+post["retract"] if post.get("retract") else "共享成果 "+post["id"]
                    if post.get("diagnostic"):
                        label = "仅诊断 · 样本门槛未满足 · " + label
                    messages.append(dict(id=post["id"]+":share:"+target.name,sender=source.name,
                        to=target.name,text=label+" · "+post["summary"],at=post["at"]))
        return sorted(messages,key=lambda m:(m["at"],m["id"]))

    def opening_ready(self):
        # No synthetic chat events. The last initial judgment wakes the others.
        # Legacy peers do not participate in this barrier.
        for p in self.peers():
            spec = self.flow.payload_for(p)["plan"]["team"].get("study", {})
            if spec.get("inquiry") and not self.flow.owner.closure(p):
                if not inquiry.opening(self.flow.owner.history(p)):
                    return False
        return True

    def pending_opening(self, log):
        return bool(log and log[-1].get("independent") and log[-1]["action"] == "wait"
                    and self.opening_ready())

    def wake(self, peer):
        """Called with the round gate held after the sender's decision is saved."""
        if self.flow.paused(peer) or self.flow.owner.closure(peer):
            return
        target = Round(self.flow, peer, self.flow.payload_for(peer))
        latest = incoming(target.dialogue(), peer)
        log = self.flow.owner.history(peer)
        if latest == last_seen(log) and not target.pending_opening(log):
            return
        with (peer / ".lead-wake.lock").open("a") as guard:
            try:
                fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
            with (peer / ".dispatch.log").open("ab") as log:
                process = subprocess.Popen(
                    [
                        "nohup",
                        sys.executable,
                        "-B",
                        str(Path(self.flow.__file__).resolve()),
                        "--lead-wake",
                        peer.name,
                        str(guard.fileno()),
                    ],
                    cwd=self.cwd,
                    start_new_session=True,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=log,
                    pass_fds=(guard.fileno(),),
                )
            threading.Thread(target=process.wait, daemon=True).start()


def for_run(flow, path, plan):
    if plan.get("team", {}).get("lead_chat"):
        return Round(flow, path, flow.payload_for(path))
    return None


def incoming(messages, path):
    return next((m["id"] for m in reversed(messages) if m["to"] == path.name), "")


def last_seen(decisions):
    return next(
        (
            d.get("lead_seen", "")
            for d in reversed(decisions)
            if d["action"] not in ("reviewing", "superseded")
        ),
        "",
    )


def wake_dispatch(flow, path, fd):
    with os.fdopen(int(fd), "a") as guard:
        if not os.path.samestat(
            os.fstat(guard.fileno()), (path / ".lead-wake.lock").stat()
        ):
            raise ValueError("invalid Astra wake lock")
        plan, _ = flow.load(path)
        chat = for_run(flow, path, plan)
        if chat is None:
            raise ValueError("Astra conversation is disabled")
        peer = chat.peer()
        if peer is None:
            raise ValueError("missing Astra conversation partner")
        while True:
            with chat.gate():
                latest = incoming(chat.dialogue(), path)
                log = flow.owner.history(path)
                caught_up = latest == last_seen(log) and not chat.pending_opening(log)
                if caught_up or flow.paused(path) or flow.owner.closure(path):
                    # Release under the gate so a simultaneous sender can launch
                    # a new wake for a message written after this check.
                    fcntl.flock(guard, fcntl.LOCK_UN)
                    return
                _, rows = flow.load(path)
                info = flow.team.overview(path, plan, rows, lead_seen=latest)
                if not info["remaining_seconds"] or (
                    info["state"] == "blocked" and not info.get("host_deadline")
                ):
                    fcntl.flock(guard, fcntl.LOCK_UN)
                    return
            try:
                with flow.lock(path):
                    if not flow.paused(path) and not flow.run_locked(path):
                        time.sleep(0.25)
            except flow.owner.LeadSlotsBusy:
                time.sleep(0.5)
            except RuntimeError as exc:
                if not isinstance(exc.__cause__, BlockingIOError):
                    raise
                time.sleep(0.25)
