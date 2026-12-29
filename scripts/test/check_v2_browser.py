"""Drive the real local HTTP handler, scheduler and browser. No network TAL client."""

import json
import os
import sys
import threading
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from playwright.sync_api import sync_playwright, expect
from PIL import Image
from io import BytesIO

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import board
import flow
from test_v2 import sample, response

OUT = flow.swarm.STATE / "ui-v2" / uuid4().hex
OUT.mkdir(mode=0o700, parents=True)
os.environ["TMPDIR"] = str(OUT)
board.RUNS = flow.RUNS = OUT / "runs"
flow.swarm.STATE = OUT / "slots"
errors = []
calls = []


def model(*a):
    calls.append(a[0]["task"])
    rec = response(*a)
    if len(calls) <= 2:
        op = "*2" if len(calls) == 1 else "+1"
        rec["answer"] = json.dumps(
            dict(
                file="score.py",
                content=f"def score(x):\n    # <img src=x onerror='alert(1)'>\n    return x{op}\n",
            )
        )
    return rec


def offline(path, held, target, uncertain):
    flow.run_locked(path, uncertain, target)
    return os.getpid()


def shot(page, name):
    image = Image.open(BytesIO(page.screenshot())).convert("RGB")
    image.thumbnail((1280, 1280))
    dest = OUT / (name + ".jpg")
    image.save(dest, quality=80, optimize=True)
    assert dest.stat().st_size <= 204800
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    return str(dest)


with (
    patch.object(flow.swarm, "execute", side_effect=model),
    patch.object(board, "launch", side_effect=offline),
):
    path = flow.create(
        dict(
            mode="development",
            sandbox_repairs=0,
            task="修复计分函数的偏移量",
            title="排序计分 · 边界修复",
            sandbox=sample(),
        ),
        Path.cwd(),
    )
    with (
        board.ThreadingHTTPServer(("127.0.0.1", 0), board.Handler) as server,
        sync_playwright() as p,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        b = p.chromium.launch(
            args=["--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"]
        )
        page = b.new_page(
            viewport=dict(width=1380, height=870),
            reduced_motion="reduce",
            has_touch=True,
        )
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_default_timeout(17000)
        page.goto("http://127.0.0.1:" + str(server.server_port))
        expect(page.locator("#dispatch")).to_have_text("暂停派工", timeout=3500)
        page.locator("#dispatch").click()
        expect(page.locator("#dispatch")).to_have_text("继续派工")
        assert flow.paused(path)
        page.locator("#dispatch").click()
        expect(page.locator("[data-view=tests]")).to_contain_text("0/2", timeout=17000)
        page.locator("#changesTab").click()
        page.locator("[data-view=tests]").click()
        expect(page.locator("#detailContent")).to_contain_text("零值")
        page.locator("#tab-diff").click()
        expect(page.locator(".diff-add").last).to_contain_text("x*2")
        assert page.locator("#detailContent img").count() == 0
        shots = [shot(page, "diff")]
        page.locator("#retry").click()
        page.locator("#cancelRetry").click()
        assert len(calls) == 1
        page.locator("#retry").click()
        page.locator("#confirmRetry").click()
        expect(page.locator("[data-view=tests]")).to_contain_text("2/2", timeout=19500)
        page.keyboard.press("Escape")
        expect(page.locator("#ratio")).to_have_text("3 / 3", timeout=12000)
        shots.append(shot(page, "desktop"))
        page.set_viewport_size(dict(width=390, height=820))
        page.locator("#changes").tap()
        page.locator("[data-view=tests]").tap()
        expect(page.locator("#detailContent")).to_contain_text("负数")
        assert page.evaluate('document.querySelector("dialog").scrollWidth<=innerWidth')
        shots.append(shot(page, "tests-mobile"))
        page.keyboard.press("Escape")
        page.set_viewport_size(dict(width=320, height=740))
        shots.append(shot(page, "mobile"))
        page.locator("[data-view=diff]").tap()
        assert page.evaluate('document.querySelector("dialog").scrollWidth<=innerWidth')
        page.keyboard.press("Escape")
        assert len(calls) == 4 and not errors, (len(calls), errors)
        b.close()
        server.shutdown()
print(
    json.dumps(dict(out=str(OUT), shots=shots, errors=errors, offline_calls=len(calls)))
)
