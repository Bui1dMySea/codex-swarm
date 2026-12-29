from unittest import TestCase
from unittest.mock import patch
import time
from test_lead import delegated,order,final,fixtures,flow,finish
from test_research import MODEL
import test_host_jobs
import astra,host_jobs,member_lab,research

class MemberLab(TestCase):
    setUp=fixtures.TeamTests.setUp
    start=fixtures.TeamTests.start
    setup_run=test_host_jobs.HostTests.setup_run
    def dispatch(self,path,lab=False):
        def answer(packet,cwd,timeout,*,effort):
            raw=order("dev","review") if not packet.get("previous") else final()
            if lab: raw["python"]=""
            return dict(raw,host_job="")
        with patch.object(astra,"lead",side_effect=answer):
            self.assertTrue(flow.run(path,resume=True))
    def test_host(self):
        path=self.setup_run()
        self.assertIsNone(member_lab.describe(flow,path,"dev"))
        member_lab.grant(flow,path)
        with self.assertRaises(ValueError): member_lab.describe(flow,path,"invalid")
        self.turns=dict(dev=[dict(tool="host_job",name="fit",summary="验证拟合"),finish("完成")],review=[finish("复核完成")])
        self.dispatch(path)
        self.assertEqual(host_jobs.menu(path,host_jobs.profile(flow,path))["host_receipts"]["fit"]["status"],"ok")
        self.assertFalse(member_lab.describe(flow,path,"review")["host_jobs"])
    def test_reload(self):
        path=self.start(delegated(),start_paused=True)
        host_jobs.bind(flow,path,dict(effort="medium",deadline=int(time.time()+500),jobs={},research=dict(seconds=150,files={})))
        member_lab.grant(flow,path)
        def exp(code):return dict(tool="experiment",summary="复验",python=code)
        self.turns=dict(dev=[exp(MODEL+"\nprint('RESULT {\"epochs\":30}')"),exp("import torch;print(torch.load('previous.bin',weights_only=True).keys())"),finish("重载完成")],review=[finish("复核完成")])
        self.dispatch(path,True)
        lab=member_lab.describe(flow,path,"dev")["research"]
        self.assertEqual(lab["experiments"],2)
        self.assertEqual(lab["last"]["status"],"ok",lab)
        self.assertFalse(research.records(path))
        report=member_lab.shared(path)[0]
        self.assertEqual(report["metrics"],{"epochs":30})
        files={}
        member_lab.sources(path,files,"# reuse: dev_"+report["number"])
        self.assertIn("torch.save",next(iter(files.values())))
        self.assertFalse(member_lab.describe(flow,path,"review")["research"]["experiments"])
    def test_race(self):
        from concurrent.futures import ThreadPoolExecutor
        import json
        path=self.setup_run()
        member_lab.grant(flow,path)
        plan,rows=flow.load(path)
        flow.set_paused(path,False)
        timer=flow.team.ActiveClock(flow,path,plan,rows)
        timer.start()
        try:
            with ThreadPoolExecutor(2) as pool:
                list(pool.map(lambda n:host_jobs.run(flow,path,plan,rows,"fit",shared_clock=timer,member=n),["dev","review"]))
            receipt=json.loads((path/host_jobs.WORK/"fit/receipt.json").read_text())
            self.assertIn(receipt["member"],("dev","review"))
            self.assertEqual(receipt["status"],"ok")
            self.assertFalse(member_lab.describe(flow,path,"dev")["host_jobs"])
        finally:
            timer.stop()
    def test_parallel_lead(self):
        import json,time
        path=self.setup_run("""import time,json,pathlib
flag=pathlib.Path("ready")
for i in range(80):
 if flag.exists():break
 time.sleep(.05)
assert flag.exists()
pathlib.Path('metrics.json').write_text(json.dumps({'accuracy':1}))
""")
        member_lab.grant(flow,path)
        def ready():
            work=path/host_jobs.WORK/"fit"
            for _ in range(100):
                if work.exists():break
                time.sleep(.03)
            (work/"ready").touch()
            return finish("独立验收完成")
        self.turns=dict(dev=[ready],review=[finish("复核通过")])
        replies=[dict(order("dev","review"),host_job="fit"),dict(final(),host_job="")]
        with patch.object(astra,"lead",side_effect=replies):
            self.assertTrue(flow.run(path,resume=True))
        self.assertEqual(json.loads((path/host_jobs.WORK/"fit/receipt.json").read_text())["status"],"ok")
    def test_snapshots(self):
        import lab_snapshot, numpy as np, hashlib
        path=self.start(delegated(),start_paused=True)
        host_jobs.bind(flow,path,dict(effort="medium",deadline=int(time.time()+500),jobs={},research=dict(seconds=150,files={})))
        member_lab.grant(flow,path)
        file=path.parent/"x.npy"
        np.save(file,np.array([1,2,3]))
        pin=dict(path=str(file),sha256=hashlib.sha256(file.read_bytes()).hexdigest())
        lab_snapshot.publish(flow,path,"v2",{"x.npy":pin},"合成")
        self.assertIn("v2",member_lab.describe(flow,path,"dev")["snapshots"])
        with self.assertRaises(FileExistsError):
            lab_snapshot.publish(flow,path,"v2",{"x.npy":pin},"重复发布")
        with self.assertRaises(ValueError):lab_snapshot.select(flow,path,"# snapshot: ../v2",{})
        vault,spec=lab_snapshot.select(flow,path,"# snapshot: v2",{})
        self.assertTrue((vault/".research-inputs/x.npy").is_file())
        self.assertEqual(spec["files"]["x.npy"],pin)
