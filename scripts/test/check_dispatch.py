"""Read-only workload replay. No model calls, raw messages or checkpoint writes."""

import json
from pathlib import Path
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import flow


def simulate(*, ranked, barrier):
    lengths = {"Z": 2, "X": 5, "A": 1, "B": 5, "C": 2}
    tasks = [
        dict(id=n, task=n, work_units=v, needs={"B": ["A"], "C": ["B"]}.get(n, []))
        for n, v in lengths.items()
    ]
    plan = flow.parse(dict(tasks=tasks, parallel=2))
    done = set()
    busy = {}
    now = 0
    timeline = {}
    while len(done) < len(tasks):
        candidates = flow.ready(
            plan,
            done,
            done | busy.keys(),
            priority=None if ranked else dict.fromkeys(lengths, 1),
        )
        for t in candidates[: 2 - len(busy)]:
            name = t["id"]
            busy[name] = now + lengths[name]
            timeline[name] = (now, busy[name])
        now = (max if barrier else min)(busy.values())
        for name in list(busy):
            if busy[name] <= now:
                done.add(name)
                del busy[name]
    return dict(finish=now, slots=timeline)


def audit(run):
    path = flow.RUNS / run
    plan, rows = flow.load(path, check_cwd=False)
    # Compare the same JSON fields at each recorded action, holding the
    # remaining clock constant and excluding project diffs and tool payloads.
    # Reconnect after sleep/error. Events do not encode every transport break.
    before = after = turns = delta = 0
    for t in plan["tasks"]:
        seen = []
        mail = []
        live = False
        memory = ""
        for e in rows[t["id"]].get("events", []):
            if e["tool"] == "receive":
                mail.append(
                    {
                        k: e[k]
                        for k in ("sender", "to", "text", "at", "tests", "id")
                        if k in e
                    }
                )
                continue
            if e["tool"] == "auto_tests":
                seen.append(e)
                continue
            if e["tool"] == "recover":
                live = False
                seen.append(e)
                continue
            row = dict(events=seen, memory=memory)
            args = (plan, t, row, mail, None, 3600)
            full = flow.team.make_prompt(*args)
            actual = flow.team.make_prompt(*args, continuing=live)
            assert json.loads(actual)["inbox"] == mail
            before += len(full)
            after += len(actual)
            delta += live
            turns += 1
            live = e["tool"] not in ("wait", "finish") or not e.get("ok")
            if e.get("summary"):
                memory = e["summary"]
            seen.extend(dict(tool="receive", **m) for m in mail)
            seen.append(e)
            mail = []
    return dict(actions=turns, delta=delta, full_chars=before, optimized_chars=after)


if __name__ == "__main__":
    results = [
        simulate(ranked=r, barrier=b)
        for r, b in [(False, True), (False, False), (True, False)]
    ]
    assert [v["finish"] for v in results] == [13, 10, 8]
    assert results[-1]["slots"] == dict(
        A=(0, 1), B=(1, 6), C=(6, 8), X=(0, 5), Z=(5, 7)
    )
    output = dict(schedule=results)
    if sys.argv[1:]:
        with ThreadPoolExecutor(4) as pool:
            metrics = list(pool.map(audit, sys.argv[1:]))
        output["envelope"] = dict(
            runs=len(metrics), **{k: sum(v[k] for v in metrics) for k in metrics[0]}
        )
    print(json.dumps(output))
