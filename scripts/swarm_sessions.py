"""Private run-scoped Codex threads. One writer per actor under the run lock."""

import hashlib
import json
import os
import pool_events
from pathlib import Path
from uuid import uuid4

FIELDS = ("inputTokens", "cachedInputTokens", "outputTokens", "totalTokens")
FILE = ".swarm-session.json"


def digest(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def usage_sample(event):
    last = event.get("last") or {}
    if not all(type(last.get(k)) is int and last[k] >= 0 for k in FIELDS):
        return None
    if last["cachedInputTokens"] > last["inputTokens"]:
        return None
    return {k: last[k] for k in FIELDS}


class Thread:
    def __init__(self, cwd, provider, model, effort):
        self.cwd = Path(cwd)
        if self.cwd.resolve() != self.cwd:
            raise ValueError("non-canonical agent directory")
        self.cwd.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.file = self.cwd / FILE
        if self.file.is_symlink():
            raise ValueError("invalid agent checkpoint")
        scope = dict(
            cwd=str(cwd), model=model, modelProvider=provider, reasoningEffort=effort
        )
        self.data = dict(
            scope=scope,
            turns=0,
            metered=0,
            compactions=0,
            resumes=0,
            incremental=0,
            usage=dict.fromkeys(FIELDS, 0),
        )
        if self.file.exists():
            self.data = json.loads(self.file.read_text())
            if self.data["scope"] != scope or not self.data["thread_id"]:
                raise ValueError("agent scope mismatch")
        self.tid = self.data.get("thread_id")
        self.resuming = bool(self.tid)
        self.compacted = set()
        self.samples = {}
        self.baselines = {}
        self.link = pool_events.current.get()

    def save(self):
        temp = self.cwd / ("." + uuid4().hex)
        with temp.open("x") as f:
            json.dump(self.data, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, self.file)

    def verify_identity(self, meta):
        if (
            meta["id"] != self.tid
            or meta["ephemeral"] is not False
            or meta["cwd"] != str(self.cwd)
            or meta["modelProvider"] != self.data["scope"]["modelProvider"]
            or meta.get("model") not in (None, self.data["scope"]["model"])
        ):
            raise RuntimeError("thread identity or state mismatch")

    def verify(self, meta):
        self.verify_identity(meta)
        if (meta.get("status") or {}).get("type") == "active":
            raise RuntimeError("thread identity or state mismatch")

    def request(self, params):
        if not self.tid:
            if self.link:
                params = dict(params, dynamicTools=[pool_events.TOOL])
            return "thread/start", dict(
                params, ephemeral=False, allowProviderModelFallback=False
            )
        return "thread/resume", dict(params, threadId=self.tid, excludeTurns=True)

    def bind(self, out):
        if (
            any(out[k] != v for k, v in self.data["scope"].items())
            or out["approvalPolicy"] != "never"
            or out["sandbox"]["type"] != "readOnly"
        ):
            raise RuntimeError("thread route or permissions mismatch")
        if not self.tid:
            self.tid = out["thread"]["id"]
            if not self.tid:
                raise RuntimeError("empty thread id")
        self.verify(out["thread"])
        self.trace = out["thread"].get("path")
        self.data.update(
            thread_id=self.tid, resumes=self.data["resumes"] + int(self.resuming)
        )
        self.save()

    def observe(self, msg):
        p = msg.get("params") or {}
        if not self.tid or p.get("threadId") != self.tid:
            return
        if self.link and self.link.awaiting and msg.get("method") == "turn/started":
            self.link.started(self, p["turn"]["id"])
        if not p.get("turnId"):
            return
        turn = p["turnId"]
        if self.link:
            self.link.observe(msg)
        if msg.get("method") == "thread/tokenUsage/updated":
            usage = p.get("tokenUsage") or {}
            last = usage_sample(usage)
            total = usage_sample({"last": usage.get("total")})
            if last and total and turn not in self.baselines:
                # A single turn can contain several model calls. Anchor to the
                # first call, not to zero or a previous (possibly lost) turn.
                self.baselines[turn] = {k: total[k] - last[k] for k in FIELDS}
            self.samples[turn] = usage
        if (
            msg.get("method") == "item/completed"
            and (p.get("item") or {}).get("type") == "contextCompaction"
        ):
            self.compacted.add(turn)

    @property
    def needs_compact(self):
        window = self.data.get("window")
        return bool(window and self.data.get("context", 0) >= window * 0.72)

    @property
    def incremental(self):
        return bool(self.data.get("valid") and not self.data.get("refresh"))

    def begin(self):
        # A lost reply cannot advance the cursor or authorize replaying any action.
        self.data.update(valid=False, turns=self.data["turns"] + 1)
        self.save()

    def finish(self, turn, *, success, delta=False, compact=False, cursor=None):
        event = self.samples.pop(turn, {})
        sample = usage_sample(event)
        context = sample and sample["totalTokens"]
        base = self.baselines.pop(turn, None)
        if base is not None:
            total = usage_sample({"last": event.get("total")})
            sample = (usage_sample({"last": {k: total[k] - base[k] for k in FIELDS}})
                      if total and sample and min(base.values()) >= 0 else None)
        if sample:
            for k in FIELDS:
                self.data["usage"][k] += sample[k]
            self.data["metered"] += 1
            if self.data["turns"] == 1:
                self.data["first_usage"] = sample
            self.data["last_usage"] = sample
            if self.data.get("runtime"):
                # Only counters, no prompts, messages, or resumable credentials.
                with (self.cwd / ".usage.jsonl").open("a") as log:
                    print(json.dumps(dict(turn=self.data["turns"], **sample)), file=log)
            self.data.update(
                context=context, window=event.get("modelContextWindow")
            )
        if turn in self.compacted or compact and success:
            self.data["compactions"] += 1
            self.data.update(refresh=True, context=0)
        elif success:
            self.data["refresh"] = False
        if success and not compact:
            self.data.update(
                valid=True, incremental=self.data["incremental"] + int(delta)
            )
            if cursor is not None:
                self.data["cursor"] = cursor
        self.save()
        if self.link and sample and (compact or sample["totalTokens"] > self.link.tokens):
            self.link.finished(sample, compact=compact)
        return sample

    def evidence(self, packet):
        """Compare by field and message identity, independent of arrival order."""
        p = dict(packet)
        research_state = p.pop("study_state",None)
        members = p.pop("members")
        previous = p.pop("previous")
        mail = {k: p.pop(k) for k in ("exchanges", "lead_messages") if k in p}
        remaining = p.pop("remaining_seconds")
        combined = p.pop("combined_tests", None)
        cursor = dict(
            scope=digest(p),
            members={
                n: {k: digest(v) for k, v in m.items()} for n, m in members.items()
            },
            mail={k: [digest(m) for m in items] for k, items in mail.items()},
        )
        old = self.data.get("cursor") or {}
        if research_state:
            cursor["study"] = {k:digest(v) for k,v in research_state.items()}
        # Rehydration after compaction must not re-inflate the entire transcript.
        # Preserve current results and checks in full, plus new mail and recent
        # evidence. Historical material remains in native history and the journal.
        snapshot = not self.incremental or old.get("scope") != cursor["scope"]
        for k, items in mail.items():
            known = set(old.get("mail", {}).get(k, ()))
            mail[k] = [
                m
                for i, (m, h) in enumerate(zip(items, cursor["mail"][k]))
                if h not in known or snapshot and i >= len(items) - 12
            ]
        if snapshot:
            fresh = dict(packet, mode="snapshot", previous=previous[-5:])
            fresh.update(mail)
            return fresh, cursor
        changes = {}
        for n, m in members.items():
            before = old["members"].get(n, {})
            changed = {
                k: m.get(k)
                for k in before.keys() | m.keys()
                if before.get(k) != cursor["members"][n].get(k)
            }
            if changed:
                changes[n] = changed
        # Confirm only what the controller actually accepted, not a second copy of our orders.
        if research_state:
            research_state = {k:v for k,v in research_state.items()
                              if old.get("study",{}).get(k)!=cursor["study"][k]}
            # The lead authored previous reports. On incremental turns only
            # confirm the newest record, never replay its own entire history.
            research_state.pop("failures", None)
            if "recent" in research_state:
                research_state["recent"] = research_state["recent"][-1:]
        accepted = previous[-1]["action"] if previous else None
        return dict(
            mode="delta",
            members=changes,
            previous_action=accepted,
            **({"study_state":research_state} if research_state else {}),
            combined_tests=combined,
            remaining_seconds=remaining,
            **mail,
        ), cursor


def cache_audit(data):
    """Token-weighted pairs. Missing measurements are never treated as zero hits."""
    turns = data["turns"]
    total = data["usage"]["inputTokens"]
    if not turns or turns != data["metered"] or not total:
        return {"target_met": None}
    hit = data["usage"]["cachedInputTokens"]
    result = dict(target_met=10 * hit >= 9 * total, uncached=total - hit)
    first = data.get("first_usage")
    if first and total > first["inputTokens"]:
        result.update(warm_input=total - first["inputTokens"],
                      warm_cached=hit - first["cachedInputTokens"])
    return result


def stats(path):
    file = path / FILE
    if not file.exists():
        return None
    if path.resolve() != path or file.is_symlink():
        raise ValueError("invalid session directory")
    data = json.loads(file.read_text())
    if data["scope"]["cwd"] != str(path):
        raise ValueError("agent scope mismatch")
    return dict(
        model=data["scope"]["model"],
        provider=data["scope"]["modelProvider"],
        cache=cache_audit(data),
        **{k: data[k] for k in ("first_usage","last_usage","runtime") if k in data},
        **{
            k: data[k]
            for k in (
                "turns",
                "metered",
                "usage",
                "resumes",
                "incremental",
                "compactions",
            )
        },
    )
