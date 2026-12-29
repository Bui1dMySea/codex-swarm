import tempfile, hashlib
from pathlib import Path
from unittest.mock import patch
import research, astra, owner, host_jobs, time
from test_lead import delegated, order, final, fixtures, flow, finish
from unittest import TestCase

MODEL = """import torch, numpy, socket
from pathlib import Path
assert not Path('/etc/passwd').exists()
try: socket.socket()
except OSError: pass
else: raise AssertionError('network allowed')
torch.manual_seed(17)
m=torch.nn.Linear(2,1)
o=torch.optim.AdamW(m.parameters(),lr=0.05)
x=torch.randn(50,2)
for i in range(30):
 o.zero_grad();loss=(m(x)-x[:,0:1]).square().mean();loss.backward();o.step()
print('loss',loss.item())
torch.save(m.state_dict(),'artifact.bin')
"""
if __name__ == "__main__":
    print(
        research.execute(Path(tempfile.mkdtemp()), {"experiment.py": MODEL}, None, 150)
    )


class Lab(TestCase):
    setUp = fixtures.TeamTests.setUp
    start = fixtures.TeamTests.start

    def test_train_reload(self):
        path = self.start(delegated(), start_paused=True)
        import numpy as np

        train = path.parent / "train.npy"
        np.save(train, np.arange(8))
        pin = dict(
            path=str(train), sha256=hashlib.sha256(train.read_bytes()).hexdigest()
        )
        host_jobs.bind(
            flow,
            path,
            dict(
                deadline=int(time.time() + 500),
                effort="medium",
                jobs={},
                research=dict(seconds=140, files={"train.npy": pin}),
            ),
        )
        self.turns = dict(review=[finish("核验通过")], dev=[finish("核验结束")])
        steps = []

        def answer(packet, cwd, timeout, *, effort):
            steps.append(packet)
            lab = packet["research"]
            if len(steps) == 1:
                return dict(order("dev", "review"), host_job="", python="")
            if lab["experiments"] == 0:
                return dict(
                    final("wait"),
                    host_job="",
                    python=MODEL + "\nassert numpy.load('train.npy').sum()==28",
                )
            self.assertEqual(lab["last"]["status"], "ok", lab)
            if lab["experiments"] == 1:
                self.assertNotEqual(
                    lab["last"]["source_sha256"], lab["last"]["artifact_sha256"]
                )
                self.assertGreater(lab["last"]["artifact_bytes"], 0)
                return dict(
                    final("wait"),
                    host_job="",
                    python="import torch; print(torch.load('previous.bin',weights_only=True)['weight'].shape)",
                )
            self.assertIn("[1, 2]", lab["last"]["output"])
            return dict(final(), host_job="", python="")

        with patch.object(astra, "lead", side_effect=answer):
            self.assertTrue(flow.run(path, resume=True))
            self.assertTrue(flow.run(path, resume=True))
        self.assertEqual(len(steps), 4)

    def test_five(self):
        from test_lead_chat import chat_plan
        import lead_chat

        spec = chat_plan()
        spec["team"]["lead_count"] = 5
        paths = [self.start(spec, start_paused=True) for _ in range(5)]
        with self.assertRaisesRegex(ValueError, "full"):
            self.start(spec)
        a, b, c, d, e = paths

        def chat(p):
            return lead_chat.for_run(flow, p, flow.load(p)[0])

        for i, p in enumerate([a, b]):
            flow.save(
                p / ".decisions.json",
                dict(
                    run=p.name,
                    items=[
                        dict(
                            number=1,
                            action="message",
                            recipient=e.name,
                            ended=i,
                            message="hello",
                        )
                    ],
                ),
            )
        self.assertEqual([m["sender"] for m in chat(e).dialogue()], [a.name, b.name])
        self.assertFalse(chat(c).dialogue())
        self.assertFalse(chat(d).dialogue())
        self.assertEqual(len(chat(a).dialogue()), 1)

    def test_unused_not_counted(self):
        spec = delegated()
        spec["team"]["reserve"] = ["review"]
        path = self.start(spec)
        self.turns = dict(dev=[finish("复验通过")])
        with patch.object(astra, "lead", side_effect=[order("dev"), final()]):
            self.assertTrue(flow.run(path))
        info = flow.summary(path)["team"]
        self.assertEqual(info["unused_helpers"], ["review"])
        self.assertEqual(list(info["handoff"]["members"]), ["dev"])
        self.assertTrue(flow.complete(path, "证明按需启动")["terminal"])

    def test_directed_lead(self):
        from test_lead_chat import chat_plan, send
        import lead_chat

        spec = chat_plan()
        spec["team"]["lead_count"] = 3
        a, b, c = [self.start(spec) for _ in range(3)]
        with (
            patch.object(
                astra,
                "lead",
                side_effect=[
                    dict(send("复验数据"), recipient=c.name),
                    dict(final("wait"), message="", recipient=""),
                ],
            ),
            patch.object(lead_chat.Round, "wake") as wake,
        ):
            flow.run(a)
            wake.assert_called_once_with(c)
        self.assertFalse(lead_chat.for_run(flow, b, flow.load(b)[0]).dialogue())
        self.assertEqual(
            lead_chat.for_run(flow, c, flow.load(c)[0]).dialogue()[0]["sender"], a.name
        )
