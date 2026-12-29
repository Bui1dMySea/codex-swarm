"""Read-only browser acceptance for an existing project run."""

import json
import os
import sys
from pathlib import Path
from contextlib import ExitStack
import threading
from playwright.sync_api import sync_playwright, expect
from io import BytesIO
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import board

target = sys.argv[1]
out = Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
os.environ["TMPDIR"] = str(out)
with ExitStack() as stack:
    if len(sys.argv) > 3:
        url = sys.argv[3]
    else:
        server = stack.enter_context(
            board.ThreadingHTTPServer(("127.0.0.1", 0), board.Handler)
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/"
    p = stack.enter_context(sync_playwright())
    browser = p.chromium.launch(
        args=["--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"]
    )
    page = browser.new_page(
        viewport={"width": 1380, "height": 910}, reduced_motion="reduce"
    )
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.set_default_timeout(5000)
    page.goto(url + "#run=" + target)
    expect(page.locator("#follow")).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#meta")).to_contain_text(target[:8])
    page.locator('[data-card="patch"]').click()
    expect(page.locator("#tab-events")).to_be_visible()
    page.locator("#tab-events").click()
    page.wait_for_selector(".agent-step")

    def capture(name):
        assert page.evaluate(
            'document.documentElement.scrollWidth<=innerWidth && document.querySelector("dialog").scrollWidth<=innerWidth'
        )
        pic = Image.open(BytesIO(page.screenshot())).convert("RGB")
        pic.thumbnail((1280, 1280))
        dest = out / (name + ".jpg")
        pic.save(dest, quality=78, optimize=True)
        assert dest.stat().st_size <= 204800

    capture("events")
    row = board.detail(target)["tasks"][0]
    print("status", row["status"], "events", len(row["events"]))
    if row["status"] == "done":
        assert page.locator(".agent-step").count() == row["rounds"]
        page.locator("#tab-diff").click()
        expect(page.locator(".file-marker")).to_have_count(2)
        capture("diff")
        page.locator("#widen").click()
        expect(page.locator("#widen")).to_have_attribute("aria-pressed", "true")
        page.locator(".file-pick").select_option("1")
        expect(page.locator(".file-marker:visible")).to_have_count(1)
        capture("reading")
        page.locator(".file-pick").select_option("")
        expect(page.locator(".file-marker:visible")).to_have_count(2)
        page.locator("#widen").click()
        with page.expect_download() as dl:
            page.get_by_role("button", name="下载补丁").click()
        assert dl.value.path().read_text() == row["validation"]["diff"]
        page.locator("#tab-tests").click()
        expect(page.locator("details.test-row")).to_have_count(20)
        expect(page.locator("#detailContent")).to_contain_text("干净副本复验通过")
        capture("tests")
    for width in (390, 320):
        page.set_viewport_size({"width": width, "height": 844})
        for tab in ("events", "tests", "diff", "overview"):
            page.locator("#tab-" + tab).click()
            capture(f"{tab}-{width}")
    page.keyboard.press("Escape")
    assert not page.locator("dialog").is_visible()
    assert not errors, errors
    print(json.dumps(dict(ok=True, url=url, directory=str(out), errors=errors)))
    browser.close()
