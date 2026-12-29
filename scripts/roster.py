"""Project the live roster from accepted lead decisions and an immutable grant."""

import json
import re
import coordination
import lifetime
import project

LIMIT = 10
RULES = """
roster 给出可用模板、在册名单和可否变更。只有 can_change 为真时可变更，事故并行处理期间先完成在途工作。
优先复用在册成员，改方向先改派，交付后默认自动休眠，无需发 controls 或保活消息。成员只在等验收时仍为 wait，直接要求其 finish 已有成果。仅确认长期不再需要、确需替换或名额不足且无法复用时才用 controls.end，reason 说明必要性和交接依据。未读信、未答复提议、在途工作、未知结果先处理。
确有新研究需求时在 hires 中填 id（新英文标识，字母开头，可含数字和下划线，最长32位）、template（本队原模板ID）、replaces（换人填被移除ID，否则空串）。仅 dispatch，可一次增补多人，每人同时填一条 assignments，首行【短名】研究目标。新助手沿用模板角色、模型和授权，独立会话和目录。换人同时对旧人 end，在 reason 和给新人的派工里交代已知结论、证据与待验证项。原ID永久保留。无新增填 []。实验与新增分开决策。在册最多10人，休眠仍占名额。交回不清退成员。
"""


def schema(spec):
    spec["properties"]["hires"] = dict(
        type="array",
        items=dict(
            type="object",
            additionalProperties=False,
            required=["id", "template", "replaces"],
            properties={k: dict(type="string") for k in ("id", "template", "replaces")},
        ),
    )
    spec["required"].append("hires")


def templates(plan):
    return {
        t["id"]: t for t in plan["tasks"] if "project" not in t and "template" not in t
    }


def ended(log):
    return {n for n, rule in lifetime.policies(log).items() if rule["state"] == "end"}


def describe(plan, rows, log, can_change):
    active = sorted(rows.keys() - ended(log))
    return dict(
        limit=LIMIT,
        active=active,
        vacancies=max(0, LIMIT - len(active)),
        can_change=can_change,
        templates={
            n: dict(role=t["role"], model=t["model"])
            for n, t in templates(plan).items()
        },
    )


def seed(path, name):
    return dict(id=name, run=path.name, status="pending", attempts=0, phase="sleeping")


def validate(hires, plan, rows, log, action, releases):
    if type(hires) is not list or len(hires) > LIMIT or hires and action != "dispatch":
        raise ValueError("invalid hiring action")
    allowed = templates(plan)
    taken = {n.lower() for n in rows} | {"astra", "lead", "main", "root"}
    replaced = set()
    for h in hires:
        if (
            type(h) is not dict
            or set(h) != {"id", "template", "replaces"}
            or not all(type(v) is str for v in h.values())
        ):
            raise ValueError("invalid helper fields")
        name, old = h["id"], h["replaces"]
        if (
            not re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,31}", name)
            or name.lower() in taken
            or h["template"] not in allowed
        ):
            raise ValueError("invalid new identity or unauthorized template")
        if old and (old not in releases or old in replaced):
            raise ValueError("replacement requires a distinct released member")
        taken.add(name.lower())
        replaced.add(old)
    if not releases <= rows.keys() - ended(log):
        raise ValueError("cannot release a missing or retired identity")
    if hires and len(rows.keys() - ended(log) - releases) + len(hires) > LIMIT:
        raise ValueError("Astra roster exceeds 10 active members")


def handover(hires, rows, results):
    # Never copy a private workspace, thread, unfiltered transcript or raw lab inputs.
    notes = {}
    for h in hires:
        old = h["replaces"]
        if old:
            row = rows[old]
            refs = [r["number"] for r in results if r["actor"] == old]
            record = dict(
                previous=old,
                status=row["status"],
                calls=row.get("calls", 0),
                shared_receipts=refs,
            )
            notes[h["id"]] = "\n交接记录（仅供核验）：" + json.dumps(
                record, ensure_ascii=False
            )
    return notes


def guard_release(flow, path, rows, external, releases, host_receipts=None):
    if not releases:
        return
    import member_lab
    import research

    if any(r["status"] == "unknown" for r in (host_receipts or {}).values()):
        raise ValueError("unattributed host work requires verification before release")
    mail = flow.team.messages(rows, external)
    for p in coordination.agreements(mail).values():
        if p["status"] == "pending" and releases.intersection((p["sender"], p["to"])):
            raise ValueError("open agreement requires a response before release")
    unread = flow.team.inboxes(rows, external)
    for name in releases:
        row = rows[name]
        lab = member_lab.workspace(path, name)
        if any(
            research.receipt(d)["status"] == "unknown" for d in research.records(lab)
        ):
            raise ValueError("unconfirmed lab receipt before release")
        if (
            unread[name]
            or row["status"] in ("running", "uncertain")
            or row.get("error") == "AcknowledgedUncertain"
            or row["status"] == "pending"
            and row.get("phase") != "sleeping"
        ):
            raise ValueError("resolve outstanding work and mail before release")


def expand(plan, log):
    """Never modify the cached board plan or change the hash of a bound profile."""
    if not any(d.get("hires") for d in log):
        return plan
    plan = dict(plan, tasks=list(plan["tasks"]), team=dict(plan["team"]))
    reserve = plan["team"]["reserve"] = list(plan["team"].get("reserve", ()))
    originals = templates(plan)
    known = {t["id"]: t for t in plan["tasks"]}
    for i, d in enumerate(log):
        if not d.get("hires") or d["action"] == "superseded":
            continue
        if d.get("source") != "lead" or plan["team"].get("lead") != "astra":
            raise ValueError("unauthorized hiring record")
        released = ended([d])
        validate(d["hires"], plan, known, log[:i], d["action"], released)
        orders = {a["to"]: a["text"] for a in d["assignments"]}
        for h in d["hires"]:
            n = h["id"]
            if n not in orders:
                raise ValueError("missing initial assignment")
            task = dict(
                originals[h["template"]],
                id=n,
                template=h["template"],
                task=project.safe_text(orders[n]),
            )
            plan["tasks"].append(task)
            known[n] = task
            reserve.append(n)
    return plan


def prepare(flow, path, item, rows):
    """Publish checkpoints before the journal commit. An orphan seed has no authority."""
    for h in item["hires"]:
        name = h["id"]
        initial = seed(path, name)
        file = path / (name + ".json")
        if file.is_symlink() or (
            file.exists() and json.loads(file.read_text()) != initial
        ):
            raise ValueError("cannot overwrite a previous assistant")
        flow.save(file, initial)
        rows[name] = initial
