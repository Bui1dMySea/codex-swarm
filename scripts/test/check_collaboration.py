"""Check the opt-in parent/Astra view with both archived pilot runs."""

from contextlib import ExitStack
import json
from pathlib import Path
import os
import sys
import threading

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import board

FIRST = os.environ["TAL_TEST_FIRST"]
SECOND = os.environ["TAL_TEST_SECOND"]
OTHER = os.environ["TAL_TEST_OTHER"]
out = Path(sys.argv[1])
out.mkdir(exist_ok=True, parents=True)
reports = []
with ExitStack() as stack:
    if len(sys.argv) > 2:
        base = sys.argv[2]
    else:
        server = stack.enter_context(
            board.ThreadingHTTPServer(("127.0.0.1", 0), board.Handler)
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}/"
    browser = stack.enter_context(sync_playwright()).chromium.launch(
        args=["--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"]
    )
    for width, height in [(1440, 900), (390, 844)]:
        page = browser.new_page(
            viewport=dict(width=width, height=height), reduced_motion="reduce"
        )
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(base + "#run=" + FIRST)
        graph = page.get_by_role("region", name="协作总览")
        expect(graph).to_be_visible()
        expect(page.locator("#batchStage")).to_be_hidden()
        expect(graph.locator("#collaborationStatus")).to_have_text("2 / 2 支团队已验收")
        cards = graph.locator(".collaboration-branch")
        expect(cards).to_have_count(2)
        assert set(
            cards.evaluate_all("(cards) => cards.map(card=>card.dataset.run)")
        ) == {FIRST, SECOND}
        expect(graph.locator(".lead-avatar")).to_have_count(2)
        expect(graph.locator(".collaboration-member .portrait")).to_have_count(4)
        expect(graph.locator(".collaboration-root .portrait")).to_have_count(1)
        expect(cards.first.locator("ul")).to_contain_text("测试 2/2")
        assert page.evaluate("() => document.documentElement.scrollWidth<=innerWidth")
        screenshot = out / f"collaboration-{width}.png"
        page.screenshot(path=str(screenshot))
        graph.locator("#collaborationRoot").click()
        expect(page.locator("#detail")).to_be_visible()
        page.locator("#close").click()
        target = graph.locator(f'[data-run="{SECOND}"]')
        target.locator(".collaboration-lead").click()
        expect(page.locator("#detail")).to_be_visible()
        expect(page.locator("#title")).to_have_text("Swarm 配额实测｜负责人 2")
        page.locator("#close").click()
        target.locator('[data-task="builder"]').click()
        expect(page.locator("#detailTitle")).to_contain_text("自主开发")
        expect(page.locator("#detailRole")).to_contain_text("验收 2/2")
        page.locator("#close").click()
        page.locator("#collaborationOpen").click()
        expect(page.locator("#batchStage")).to_be_visible()
        expect(graph).to_be_hidden()
        page.locator("#collaborationOpen").click()
        expect(graph).to_be_visible()
        page.goto(base + "#run=" + OTHER)
        expect(page.locator("#title")).to_have_text("Swarm 配额实测｜负责人 3")
        expect(page.locator("#collaborationOpen")).to_be_hidden()
        assert not errors, errors
        reports.append(
            dict(
                width=width, screenshot=str(screenshot), bytes=screenshot.stat().st_size
            )
        )
        page.close()
    browser.close()
print(json.dumps(reports))
