"""Load trusted CPU libraries before dropping privileges. No guest code until isolate."""

import os
import sys
import runpy

sys.path.insert(0, os.path.dirname(__file__))
from linux_guest import isolate

root = sys.argv[1]
runtime = sys.argv[2] if len(sys.argv) > 2 else "torch"
sys.argv[:] = ["experiment.py"]
if runtime in ("torch", "numpy"):
    import numpy
if runtime == "torch":
    import torch

    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    # Import the lazy optimizer/autograd dependencies while still in the trusted runtime.
    p = torch.nn.Parameter(torch.ones(1))
    o = torch.optim.AdamW([p])
    import io

    buf = io.BytesIO()
    torch.save(p.detach(), buf)
    buf.seek(0)
    torch.load(buf, weights_only=True)
    import torch.profiler._cupti_monitor

    del p, o
if len(os.listdir("/proc/self/task")) != 1:
    raise RuntimeError("research bootstrap must be single threaded")
isolate(root, research=True)
sys.path.insert(0, "/work")
runpy.run_path("experiment.py", run_name="__main__")
