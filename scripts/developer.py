"""Round-level project checkpoints for TAL, shared by CLI and board dispatch."""

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, wait

import native
import project

MAX_DIFF = 128 * 1024
STABLE_SECONDS = 25


def split_counts(baseline, result, created):
    # Use file identities, never pytest order or the number of cases collected.
    # Missing required node IDs remain in the denominator.
    cases = result["cases"]
    added = {n for n in cases if n.partition("::")[0] in created}
    required = set(baseline["cases"]) | (cases.keys() - added)

    def counts(names):
        return dict(
            passed=sum(cases.get(n) == "passed" for n in names),
            total=len(names),
            missing=sum(cases.get(n, "missing") == "missing" for n in names),
        )

    return counts(required), counts(added)


def evidence(
    original, files, baseline, result, *, replayed=False, stale=False, created=()
):
    changes = project.diff(original, files)
    fixed, added = split_counts(baseline, result, created)
    tests = [
        dict(
            name=n,
            ok=s == "passed",
            before=baseline["cases"].get(n),
            actual=s,
            suite="added" if n.partition("::")[0] in created else "fixed",
        )
        for n, s in result["cases"].items()
    ]
    return dict(
        file="project",
        fixed=fixed,
        added=added,
        diff=changes,
        passed=result["passed"],
        total=result["total"],
        baseline=baseline["passed"],
        baseline_total=baseline["total"],
        tests=tests,
        files=[n for n in sorted(files) if original.get(n) != files[n]],
        output=result["output"],
        replayed=replayed,
        stale=stale,
        runtime="Linux · pytest",
        error=None if result["ok"] else "pytest 未全部通过",
    )


class Session:
    def __init__(self, flow, path, t, job, row, plan):
        self.flow = flow
        self.path = path
        self.name = t["id"]
        self.spec = t["project"]
        self.job = job
        self.timeout = min(plan["timeout"], self.spec["seconds"])
        self.file = path / (self.name + ".json")
        self.row = row
        self.root = path / ".project" / self.name
        self.folder = self.root / str(row["attempts"])
        self.start = time.monotonic()
        self.elapsed = row.get("elapsed", 0)
        self.inflight = False
        self.pending_since = None
        self.auto_results = {}

    def save(self):
        self.row.update(elapsed=self.elapsed + time.monotonic() - self.start)
        self.flow.save(self.file, self.row)

    def remaining(self):
        return self.spec["seconds"] - self.elapsed - (time.monotonic() - self.start)

    def verify(self, tag, files):
        if self.remaining() < 1:
            raise RuntimeError("TimeLimit")
        result = native.run(
            files,
            self.spec["tests"]
            + list(self.spec["acceptance"])
            + project.new_tests(self.spec, files),
            self.folder / tag,
            min(35, self.remaining()),
        )
        result["output"] = result["output"].replace(str(self.flow.ROOT), "<workspace>")
        if project.SECRET.search(result["output"]):
            result["output"] = "已隐藏包含疑似凭据的测试输出。"
        return result

    def load(self):
        payload = self.flow.payload_for(self.path)
        self.autocheck = payload.get("project_autocheck") is True
        self.original = json.loads((self.root / "snapshot.json").read_text())
        if self.flow.digest(self.original) != payload["snapshots"][self.name]:
            raise ValueError("snapshot checksum mismatch")
        row = self.row
        if "checkpoint" in row:
            checkpoint = json.loads((self.folder / "checkpoint.json").read_text())
            if self.flow.digest(checkpoint) != row["checkpoint"]:
                raise ValueError("project checkpoint mismatch")
            self.files = checkpoint["files"]
            self.baseline = checkpoint["baseline"]
            self.last = checkpoint["last"]
            self.verified = checkpoint["verified"]
            self.seen = set(checkpoint["seen"])
            self.auto_results = checkpoint.get("auto_results", {})
            if self.autocheck and checkpoint.get("autocheck_pending"):
                self.pending_since = time.monotonic()
            return
        self.folder.mkdir(mode=0o700)
        (self.folder / "session").mkdir(mode=0o700)
        self.files = self.original.copy()
        self.verified = ""
        self.seen = set()
        row.update(rounds=0, repairs=0, events=[], stalled=0, phase="baseline")
        self.save()
        self.baseline = self.last = self.verify("baseline", self.original)
        if (
            not self.baseline["reported"]
            or not self.baseline["total"]
            or self.baseline["code"] not in (0, 1)
        ):
            raise RuntimeError("BaselineUnavailable")
        row["validation"] = evidence(
            self.original, self.files, self.baseline, self.last
        )
        self.checkpoint()

    def checkpoint(self):
        data = dict(
            files=self.files,
            baseline=self.baseline,
            last=self.last,
            verified=self.verified,
            seen=sorted(self.seen),
            auto_results=self.auto_results,
            autocheck_pending=self.pending_since is not None,
        )
        self.flow.save(self.folder / "checkpoint.json", data)
        self.row["checkpoint"] = self.flow.digest(data)
        self.save()

    def record_tests(self, result, *, replayed=False):
        created = project.new_tests(self.spec, self.files)
        valid = (
            result["ok"]
            and result["cases"].keys() >= self.baseline["cases"].keys()
            and all(
                any(c.startswith(n + "::") for c in result["cases"]) for n in created
            )
        )
        validation = evidence(
            self.original,
            self.files,
            self.baseline,
            result,
            created=created,
            replayed=replayed,
        )
        if result["ok"] and not valid:
            validation["error"] = "未收集到全部指定用例"
        self.row["validation"] = validation
        self.last = result
        self.pending_since = None
        return valid

    def auto_check(self, reason):
        """Only observe a saved revision. Never finish, dispatch or spend a repair."""
        if self.pending_since is None:
            return
        row = self.row
        phase = row["phase"]
        event = dict(
            tool="auto_tests",
            at=time.time(),
            round=row["rounds"],
            reason=reason,
            ok=False,
        )
        try:
            with self.flow.gate(self.path):
                if self.flow.paused(self.path):
                    return
                row["phase"] = "checking"
                self.save()
            key = self.flow.digest(self.files)
            cached = self.folder / ("check-" + key + ".json")
            if key in self.auto_results:
                result = json.loads(cached.read_text())
                if self.flow.digest(result) != self.auto_results[key]:
                    raise ValueError("autocheck checksum mismatch")
                event["reused"] = True
            else:
                result = self.verify("auto-" + str(row["rounds"]), self.files)
                self.flow.save(cached, result)
                self.auto_results[key] = self.flow.digest(result)
            valid = self.record_tests(result)
            row["validation"]["auto"] = reason
            event.update(
                ok=valid,
                passed=result["passed"],
                total=result["total"],
                output=result["output"][:3500],
            )
        except Exception as err:
            # A local runtime error must not replace the original model failure.
            print(
                f"{self.name} autocheck {reason}: {type(err).__name__}: {str(err)[:180]}",
                file=sys.stderr,
                flush=True,
            )
            self.pending_since = None
            event["error"] = type(err).__name__
            row["validation"]["check_error"] = type(err).__name__
        finally:
            row["phase"] = phase
        row["events"].append(event)
        self.checkpoint()

    def ask_with_checks(self, ask, text):
        if self.pending_since is None:
            return ask(text)
        # Only the controller thread writes the row, files and checkpoint. The
        # transport has one outstanding request and no retry path here.
        delay = max(0, STABLE_SECONDS - (time.monotonic() - self.pending_since))
        with ThreadPoolExecutor(max_workers=1) as pool:
            reply = pool.submit(ask, text)
            if not wait([reply], timeout=delay).done:
                self.auto_check("stable")
            return reply.result()

    def action(self, a, event):
        tool = a["tool"]
        row = self.row
        spec = self.spec
        if a == {"tool": "view_diff"}:
            return project.diff(self.original, self.files)[:14000]
        if a == {"tool": "run_tests"}:
            row["phase"] = "testing"
            self.save()
            key = self.flow.digest(self.files)
            v = row["validation"]
            if (
                v.get("auto")
                and not v["stale"]
                and self.auto_results.get(key) == self.flow.digest(self.last)
            ):
                result = self.last
                event["reused"] = True
            else:
                result = self.verify("test-" + str(row["rounds"]), self.files)
            valid = self.record_tests(result)
            self.verified = key if valid else ""
            event.update(
                passed=self.last["passed"],
                total=self.last["total"],
                ok=valid,
                output=self.last["output"][:3500],
            )
            if not valid and self.files != self.original:
                row["repairs"] += 1
            return dict(
                passed=self.last["passed"],
                total=self.last["total"],
                ok=valid,
                output=self.last["output"],
                missing_tests=sorted(
                    self.baseline["cases"].keys() - self.last["cases"].keys()
                )[:15],
            )
        if tool == "finish" and set(a) == {"tool", "summary"}:
            if (
                not isinstance(a["summary"], str)
                or not a["summary"].strip()
                or self.files == self.original
                or self.verified != self.flow.digest(self.files)
            ):
                raise ValueError(
                    "finish needs actual changes and a current passing run_tests"
                )
            project.safe_text(a["summary"])
            row.update(phase="replay")
            self.save()
            replay = self.verify("replay-" + str(row["rounds"]), self.files)
            if not replay["ok"] or replay["cases"] != self.last["cases"]:
                self.verified = ""
                self.record_tests(replay)
                raise ValueError("clean pytest replay failed, run tests again")
            self.record_tests(replay, replayed=True)
            row["answer"] = a["summary"][:6000]
            row["validation_checksum"] = self.flow.digest(row["validation"])
            row["checksum"] = self.flow.digest(row["answer"])
            return "verified"
        proposed = self.files.copy()
        result = project.edit(a, proposed, spec)
        if proposed != self.files:
            delta = project.diff(self.files, proposed)
            full = project.diff(self.original, proposed)
            if len(full.encode()) > MAX_DIFF or len(delta.encode()) > MAX_DIFF:
                raise ValueError("diff too large")
            self.files = proposed
            if self.autocheck:
                self.pending_since = (
                    time.monotonic() if self.files != self.original else None
                )
            self.verified = ""
            event["delta"] = delta[:8192]
            (self.folder / f"round-{row['rounds']}.diff").write_text(full)
            row["validation"] = evidence(
                self.original,
                self.files,
                self.baseline,
                self.last,
                stale=True,
                created=project.new_tests(spec, self.files),
            )
        return result

    def resume_prompt(self):
        row, spec = self.row, self.spec
        return (
            self.job["task"]
            + "\n"
            + json.dumps(
                dict(
                    writable=spec["write"],
                    creatable=spec["create"],
                    tests=spec["tests"] + list(spec["acceptance"]),
                    baseline=self.baseline["output"][-2200:],
                    remaining_seconds=int(self.remaining()),
                    resume_diff=project.diff(self.original, self.files)[:14000],
                    last=self.last["output"][-1500:] if row["rounds"] else None,
                ),
                ensure_ascii=False,
            )
        )

    def loop(self):
        if self.remaining() < 1:
            raise RuntimeError("TimeLimit")
        self.load()
        row = self.row
        spec = self.spec
        rounds = spec.get("max_rounds")
        repairs = spec.get("max_repairs")
        text = self.resume_prompt()
        if self.remaining() < 1:
            raise RuntimeError("TimeLimit")
        with self.flow.swarm.conversation(
            self.job,
            self.folder / "session",
            self.remaining(),
            project.INSTRUCTIONS,
            self.timeout,
        ) as ask:
            session = getattr(ask, "session", None)
            if session and row.get("last_feedback"):
                text = row["last_feedback"]
            while rounds is None or row["rounds"] < rounds:
                if self.remaining() < 1:
                    raise RuntimeError("TimeLimit")
                with self.flow.gate(self.path):
                    if self.flow.paused(self.path):
                        row.update(phase="paused", status="pending")
                        self.checkpoint()
                        return
                    row.update(phase="thinking", rounds=row["rounds"] + 1)
                    self.save()
                if session:
                    ask.prepare()
                    ask.delta = session.incremental and bool(row.get("last_feedback"))
                    if not ask.delta:
                        text = self.resume_prompt()
                self.inflight = True
                result = self.ask_with_checks(ask, text)
                self.inflight = False
                if (
                    result["provider"] != "tal"
                    or result["model"] != row["model"]
                    or result["reasoning_effort"] != "max"
                ):
                    raise RuntimeError("RouteMismatch")
                row.update(
                    provider="tal", thread=result["thread"], reasoning_effort="max"
                )
                event = dict(
                    tool="invalid", at=time.time(), round=row["rounds"], ok=True
                )
                if type(result.get("tokens")) is int:
                    event["tokens"] = result["tokens"]
                    row["tokens"] = row.get("tokens", 0) + result["tokens"]
                try:
                    a = project.decode(result["answer"])
                    event["tool"] = a["tool"][:40]
                    subject = a.get("path", a.get("query", ""))
                    if isinstance(subject, str) and not project.SECRET.search(subject):
                        event["subject"] = subject[:220]
                    outcome = self.action(a, event)
                except (ValueError, TypeError, KeyError) as err:
                    msg = (
                        str(err)[:250]
                        if isinstance(err, ValueError)
                        else "invalid operation format"
                    )
                    print(
                        f"{self.name} round {row['rounds']} {type(err).__name__}: {msg}",
                        file=sys.stderr,
                    )
                    event.update(ok=False, error=msg)
                    outcome = {"error": msg}
                row["events"].append(event)
                key = self.flow.digest(
                    [
                        event["tool"],
                        self.last["cases"] if event["tool"] == "run_tests" else outcome,
                        self.flow.digest(self.files),
                    ]
                )
                repeated = key in self.seen
                self.seen.add(key)
                row["stalled"] = (
                    row["stalled"] + 1 if repeated or event.get("error") else 0
                )
                if row.get("answer"):
                    native.write_files(self.files, self.folder / "work")
                    (self.folder / "candidate.diff").write_text(
                        row["validation"]["diff"]
                    )
                    row.update(status="done", phase="verified")
                    return
                row.update(phase="ready")
                feedback = dict(tool=event["tool"], result=outcome)
                if rounds is not None:
                    feedback["remaining"] = rounds - row["rounds"]
                if row["stalled"] >= 3:
                    feedback["warning"] = "操作重复或未成功，请检查失败原因并改换方法。"
                feedback["remaining_seconds"] = max(0, int(self.remaining()))
                row["last_feedback"] = text = json.dumps(feedback, ensure_ascii=False)
                self.checkpoint()
                if repairs is not None and row["repairs"] > repairs:
                    raise RuntimeError("RepairLimit")
        raise RuntimeError("RoundLimit")

    def run(self):
        try:
            self.loop()
        except Exception as err:
            print(
                f"{self.name} project {type(err).__name__}: {str(err)[:220]}",
                file=sys.stderr,
                flush=True,
            )
            reason = (
                str(err)
                if str(err)
                in {
                    "TimeLimit",
                    "BaselineUnavailable",
                    "RoundLimit",
                    "RepairLimit",
                    "RouteMismatch",
                }
                else type(err).__name__
            )
            # The transport reports an empty completed turn as RuntimeError.
            # Other timeouts and runtime failures have different semantics.
            if (
                self.inflight
                and isinstance(err, RuntimeError)
                and str(err) == "turn completed, error=None, empty=True"
            ):
                reason = "EmptyModelReply"
            if self.inflight and self.pending_since is not None:
                try:
                    self.auto_check("interrupt")
                except Exception as check_err:
                    print(
                        f"{self.name} could not save autocheck: {type(check_err).__name__}: {str(check_err)[:160]}",
                        file=sys.stderr,
                        flush=True,
                    )
            self.row.update(
                status="uncertain" if self.inflight else "failed",
                error=reason,
                phase="stopped",
            )
        if self.row["status"] != "pending":
            self.row["finished"] = time.time()
        self.save()
        return self.row
