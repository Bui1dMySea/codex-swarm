"""Operator-approved inheritance of the team's research and host capabilities."""
import json
import time
import sys
import re
import host_jobs
import research
import project

REPORT = ' 在源码开头用 # snapshot: 版本名 选择snapshots的数值快照，默认原输入。previous系列按快照独立。研究运行末尾打印 RESULT 加空格和纯数值JSON汇总（如 RESULT {"dev_gauc":0.6}），同队自动共享，严禁个人数据。引用已登记实验在源码单行写 # reuse: B1_00000002 可读 shared_B1_00000002.py，负责人代号lead。记录只作未独立复核的证据。'
GRANT = ".member-lab.json"
TOOLS = ("experiment", "host_job")


def grant(flow, path):
    import owner
    with flow.gate(path):
        plan, _ = flow.load(path)
        owner.require_open(path)
        p = host_jobs.profile(flow, path)
        if plan["team"].get("lead") != "astra" or not p or time.time() >= p["deadline"]:
            raise ValueError("requires live Astra host profile")
        ids = [t["id"] for t in plan["tasks"]]
        if any(not re.fullmatch(r"[a-zA-Z0-9_-]+", n) for n in ids):
            raise ValueError("unsafe member name")
        flow.save(path / GRANT, dict(profile=flow.digest(p), members=ids))


def access(flow, path, name):
    file = path / GRANT
    if file.is_symlink() or not file.is_file():
        return None
    g = json.loads(file.read_text())
    p = host_jobs.profile(flow, path)
    import owner, roster
    log = owner.history(path)
    plan = roster.expand(flow.payload_for(path)["plan"], log)
    member = next((t for t in plan["tasks"] if t["id"] == name), None)
    if (not p or g["profile"] != flow.digest(p) or not member or name in roster.ended(log)
            or member.get("template",name) not in g["members"]):
        raise ValueError("invalid lab grant")
    return p


def division(rows, log, policies):
    """Base the next division of work on real orders and current availability."""
    import lifetime
    eligible = [name for name, row in rows.items()
                if row["status"] in ("pending", "done")
                and lifetime.member(row, policies.get(name, {}))["state"] == "active"]
    work = [d for d in log if d["action"] in ("dispatch", "experiment")]
    first = not any(d.get("assignments") for d in work)
    return dict(available=eligible, member_first=bool(eligible and first),
                lead_trials=sum(d["action"] == "experiment" for d in work),
                member_orders=sum(len(d.get("assignments", [])) for d in work))


def workspace(path, name):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
        raise ValueError("invalid member")
    return path / ".member-labs" / name


def describe(flow, path, name):
    p = access(flow,path,name)
    if p is None:
        return None
    m = host_jobs.menu(path, p)
    if "research" in p:
        m["research"] = research.menu(workspace(path,name),p["research"])
    m["deadline"] = p["deadline"]
    import lab_snapshot
    m["snapshots"]=lab_snapshot.menu(flow,path)
    m["results"] = shared(path)
    m["instructions"] = ('新增研发动作，仍只返回一个JSON。若有research可用'
       '{"tool":"experiment","summary":"目的","python":"完整代码"}。'
       '独立CPU沙箱numpy、torch，只读research.files和上轮previous.py、prior.log、最近成功previous.bin，'
       '只写artifact.bin，禁止输出个体数据。若有host_jobs可用'
       '{"tool":"host_job","summary":"目的","name":"已授权名称","choices":[]}。'
       '主机任务与负责人共享，一次性，先协商，不得重放未知结果。')
    m["instructions"] += REPORT
    return m


def execute(flow, path, t, row, action, event, clock):
    name = t["id"]
    p = access(flow,path,name)
    if not p or time.time() >= p["deadline"] or clock.remaining() < 1:
        raise ValueError("no active member grant")
    tool = action["tool"]
    summary = project.safe_text(action["summary"])
    if not summary.strip() or len(summary)>500:
        raise ValueError("expected brief experiment purpose")
    if tool == "experiment":
        if set(action)!={"tool","python","summary"} or "research" not in p:
            raise ValueError("expected authorized python experiment")
        source = project.safe_text(action["python"])
        lab = workspace(path,name)
        number = row["calls"]
        research.run(flow,path,dict(number=number,python=source),clock,workspace=lab)
        receipt = research.receipt(lab / research.BASE / f"{number:08d}")
    else:
        if tool!="host_job" or set(action)-{"tool","name","choices","summary"}:
            raise ValueError("invalid host request")
        key=action["name"]
        if key not in host_jobs.menu(path,p)["host_jobs"]:
            raise ValueError("host job unavailable")
        choices=action.get("choices",[])
        host_jobs.validate_options(p["jobs"][key].get("options",{}),choices)
        plan, rows = flow.load(path)
        host_jobs.run(flow,path,plan,rows,key,choices,shared_clock=clock,member=name)
        receipt=host_jobs.menu(path,p)["host_receipts"].get(key,dict(status="unknown"))
    event.update(summary=summary,ok=receipt["status"]=="ok",result_status=receipt["status"])
    return receipt


if __name__=="__main__":
    import flow,sys
    run,=sys.argv[1:]
    if not re.fullmatch("[0-9a-f]{32}",run):
        raise ValueError("invalid run")
    grant(flow,flow.RUNS/run)


def numeric_result(output):
    """The same bounded metric contract for team sharing and goal receipts."""
    import math
    for line in reversed(output.splitlines()):
        if not line.startswith("RESULT "):
            continue
        try:
            data = json.loads(line[7:])
            if not isinstance(data,dict) or not 1 <= len(data) <= 24:
                return
            if any(not host_jobs.NAME.fullmatch(k) or type(v) not in (float,int)
                   or not math.isfinite(v) or abs(v)>1e16 for k,v in data.items()):
                return
            return data
        except (ValueError,TypeError,OverflowError) as exc:
            print(f"invalid numeric experiment result: {type(exc).__name__}", file=sys.stderr)
            return None


def share(flow, path, folder, actor, result):
    """Only publish successful, explicit numeric summaries within a granted team."""
    if result.get("status") != "ok" or not (path / GRANT).is_file():
        return
    data=numeric_result(result.get("output",""))
    if not data:
        return
    record = dict(actor=actor, number=folder.name, metrics=data,
                  source=result["source_sha256"], artifact=result["artifact_sha256"],
                  input=result["snapshot"])
    directory=path/".lab-results"
    directory.mkdir(mode=0o700,exist_ok=True)
    flow.save(directory/f"{actor}_{folder.name}.json",record)


def shared(path):
    files=sorted((path/".lab-results").glob("*.json"),key=lambda f:f.stat().st_mtime_ns)
    return [json.loads(f.read_text()) for f in files[-10:]]


def sources(path, files, source):
    """Resolve references from the team's own catalog, never a supplied path."""
    import hashlib
    refs=re.findall(r"^# reuse: ([A-Za-z0-9_-]+_[0-9]{8})$",source,re.M)
    if len(refs)>3:
        raise ValueError("too many source references")
    for ref in refs:
        rec=json.loads((path/".lab-results"/(ref+".json")).read_text())
        actor,number=ref.rsplit("_",1)
        root=path if actor=="lead" else workspace(path,actor)
        code=(root/research.BASE/number/"root/work/experiment.py").read_bytes()
        if hashlib.sha256(code).hexdigest()!=rec["source"]:
            raise ValueError("shared source changed")
        name="shared_"+ref+".py"
        if name in files:
            raise ValueError("shared filename conflict")
        files[name]=project.safe_text(code.decode())
