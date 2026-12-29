"""Run the real slot locks and local pytest sandboxes against an isolated board."""

import json
import statistics
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from test_quotas import lead_plan
from test_board import board, flow

out = Path(sys.argv[1]).resolve()
runtime = out / "slots"
runtime.mkdir()
(runtime / flow.sandbox.SLOT_CONFIG).write_text("40")
files = {
    "test/test_capacity.py": "def test_capacity():\n    assert sum(range(100)) == 4950\n"
}

with patch.object(flow.sandbox, "RUNTIME", runtime):
    barrier = threading.Barrier(41, timeout=20)
    release = threading.Event()

    def hold():
        with flow.sandbox.slot(time.monotonic() + 20):
            barrier.wait()
            assert release.wait(20)

    with ThreadPoolExecutor(40) as pool:
        jobs = [pool.submit(hold) for _ in range(40)]
        barrier.wait()
        start = time.monotonic()
        try:
            with flow.sandbox.slot(start + 0.3):
                raise AssertionError("41st slot entered")
        except TimeoutError as error:
            print(type(error).__name__, "41st sandbox blocked", flush=True)
        finally:
            release.set()
        for j in jobs:
            j.result()
    with flow.sandbox.slot(time.monotonic() + 2):
        pass

    gate = threading.Barrier(40, timeout=20)

    def test(i):
        gate.wait()
        start = time.monotonic()
        result = flow.native.run(files, ["test/test_capacity.py"], out / f"sandbox-{i}")
        assert result["ok"] and result["passed"] == result["total"] == 1, i
        return round(time.monotonic() - start, 3)

    start = time.monotonic()
    with ThreadPoolExecutor(40) as pool:
        durations = list(pool.map(test, range(40)))
    print(
        json.dumps(
            dict(
                native_passed=len(durations),
                batch_seconds=round(time.monotonic() - start, 3),
                median_seconds=statistics.median(durations),
                slowest_seconds=max(durations),
            )
        ),
        flush=True,
    )

original = flow.RUNS / os.environ["TAL_TEST_FIRST"]
template = json.loads((original / "builder.json").read_text())
# The fixture members have new IDs, so copy local activity without old mail.
template["events"] = [
    {k: v for k, v in event.items() if k != "message"}
    for event in template["events"]
    if event["tool"] != "receive"
]
template["received"] = []

paths = []
with (
    patch.object(flow, "RUNS", out / "runs"),
    patch.object(board, "RUNS", out / "runs"),
    patch.object(flow.project, "snapshot", return_value={}),
):
    for i in range(2):
        plan = lead_plan(20)
        plan["collaboration_id"] = "stress-40"
        plan["title"] = f"{plan['series']}｜沙箱满配 {i + 1}"
        for j, task in enumerate(plan["tasks"]):
            task["task"] = (
                f"独立验证第 {j + 1} 个模块的固定用例，并记录错误边界及验收结果。"
            )
        path = flow.create(plan, Path.cwd())
        paths.append(path)
        for task in plan["tasks"]:
            name = task["id"]
            flow.save(path / f"{name}.json", dict(template, id=name, run=path.name))
    with board.ThreadingHTTPServer(("127.0.0.1", 0), board.Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/"
        with sync_playwright() as p:
            browser = p.chromium.launch(
                args=["--no-sandbox", "--disable-dev-shm-usage"]
            )
            for width, height in [(1440, 900), (390, 844)]:
                elapsed = []
                for _ in range(5):
                    page = browser.new_page(viewport=dict(width=width, height=height))
                    errors = []
                    page.on("pageerror", lambda exc: errors.append(str(exc)))
                    started = time.monotonic()
                    page.goto(url + "#run=" + paths[0].name)
                    expect(page.locator(".collaboration-member")).to_have_count(40)
                    elapsed.append(round((time.monotonic() - started) * 1000))
                    assert page.evaluate(
                        "() => document.documentElement.scrollWidth<=innerWidth"
                    )
                    assert page.locator(".lead-avatar .sprite").count() == 2
                    assert (
                        len(
                            set(
                                page.locator(".lead-avatar").evaluate_all(
                                    "(nodes)=>nodes.map(n=>n.innerHTML)"
                                )
                            )
                        )
                        == 2
                    )
                    expect(
                        page.locator(".collaboration-objective").last
                    ).to_contain_text("第 20 个模块")
                    page.locator(".collaboration-member").last.click()
                    expect(page.locator("#detail")).to_be_visible()
                    assert not errors, errors
                    page.close()
                print(
                    json.dumps(
                        dict(
                            width=width,
                            samples_ms=elapsed,
                            median_ms=statistics.median(elapsed),
                            max_ms=max(elapsed),
                        )
                    ),
                    flush=True,
                )
            browser.close()
        server.shutdown()
