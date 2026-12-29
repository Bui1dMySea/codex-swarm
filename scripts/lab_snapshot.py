"""Pinned, operator-published numeric input sets. No member-controlled file paths."""
from pathlib import Path
import re,json,time
import host_jobs,research,member_lab,project

def catalog(flow,path):
    root=path/".snapshots"
    if not root.exists():return {}
    profile=host_jobs.profile(flow,path)
    result={}
    for file in sorted(root.glob("*/manifest.json")):
        doc=json.loads(file.read_text())
        if file.is_symlink() or doc["grant"]!=flow.digest(profile) or doc["checksum"]!=flow.digest(doc["spec"]):
            raise ValueError("snapshot profile or checksum mismatch")
        result[file.parent.name]=doc
    return result

def publish(flow,path,name,files,description):
    import owner
    if not host_jobs.NAME.fullmatch(name) or not files or any(not k.endswith(".npy") for k in files):
        raise ValueError("expected numeric snapshot")
    with flow.gate(path):
        owner.require_open(path)
        p=host_jobs.profile(flow,path)
        if not (path/member_lab.GRANT).exists() or time.time()>=p["deadline"]:
            raise ValueError("not a live approved research run")
        base=p["research"]
        spec=dict(seconds=base["seconds"],files={k:v for k,v in base["files"].items() if not k.endswith(".npy")})
        spec["files"].update(files)
        research.validate(flow,spec)
        folder=path/".snapshots"/name
        folder.mkdir(mode=0o700,parents=True,exist_ok=False)
    research.matrices(folder,spec)
    with flow.gate(path):
        owner.require_open(path)
        flow.save(folder/"manifest.json",dict(grant=flow.digest(p),checksum=flow.digest(spec),spec=spec,
                                               description=project.safe_text(description)[:700]))

def menu(flow,path):
    return {k:dict(description=v["description"],files=list(v["spec"]["files"]),checksum=v["checksum"]) for k,v in catalog(flow,path).items()}

def select(flow,path,source,base):
    refs=re.findall(r"^# snapshot: (.+)$",source,re.M)
    if not refs:return path,base
    if len(refs)!=1 or refs[0] not in (items:=catalog(flow,path)):
        raise ValueError("unknown or duplicate snapshot")
    return path/".snapshots"/refs[0],items[refs[0]]["spec"]

if __name__=="__main__":
    import sys,flow
    run,name,manifest=sys.argv[1:]
    if not re.fullmatch("[0-9a-f]{32}",run):raise ValueError("invalid run")
    publish(flow,flow.RUNS/run,name,**json.loads(Path(manifest).read_text()))
