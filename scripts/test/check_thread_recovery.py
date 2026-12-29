"""Opt-in, synthetic two-turn test. Each invocation is a separate process."""

import json
from pathlib import Path
import sys
import argparse
import os

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import flow, astra, lead, swarm_sessions


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("actor", choices=["astra", "flash"])
    parser.add_argument("turn", type=int, choices=[1, 2])
    args = parser.parse_args()
    path = args.path.resolve()
    if not path.is_relative_to(flow.BASE / "tmp"):
        raise ValueError("use an isolated test directory")
    path.mkdir(exist_ok=True)
    first = args.turn == 1
    is_astra = args.actor == "astra"
    cwd = path / (".owner" if is_astra else ".team/check")
    before = swarm_sessions.stats(cwd)
    if (before or {}).get("turns", 0) != args.turn - 1:
        raise ValueError("unexpected previous turn, no automatic retry")
    if is_astra:
        packet = dict(
            goal="验证会话。记住基数 317。成员没有给增量时只 wait 并在 reason 写基数。收到增量后 handoff，reason 只写基数与增量之和的阿拉伯数字。",
            acceptance="依据登记的增量正确相加。",
            members={
                "check": dict(
                    role="derive",
                    task="提供增量",
                    status="done" if not first else "pending",
                    result="" if first else "增量为26。",
                )
            },
            remaining_seconds=300,
            previous=[] if first else [dict(action="wait", reason="317")],
            exchanges=[],
            combined_tests=None,
        )
        out = astra.lead(packet, cwd, 160)
        answer = lead.validate(out, packet["members"], [])["reason"]
    else:
        job = dict(model="flash", _session=cwd)
        with flow.swarm.reserve([job]), flow.swarm.conversation(job, cwd, 130) as ask:
            ask.prepare()
            ask.delta = ask.session.incremental
            answer = ask(
                "记住基数 731，仅回复此数字。"
                if first
                else "上一轮的基数加 15 等于多少？仅回复结果数字。"
            )["answer"]
    expected = (("317", "343") if is_astra else ("731", "746"))[args.turn - 1]
    stats = swarm_sessions.stats(cwd)
    print(
        json.dumps(
            dict(actor=args.actor, turn=args.turn, ok=expected in answer, **stats)
        ),
        flush=True,
    )
    assert expected in answer
    if not first:
        assert stats["incremental"] == 1 and stats["resumes"] >= 1


if __name__ == "__main__":
    main()
