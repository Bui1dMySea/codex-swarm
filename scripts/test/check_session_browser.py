"""Local board only. Reuse anonymized provider counts, never the resumable IDs."""

from contextlib import ExitStack
from pathlib import Path
import sys
import threading
from unittest.mock import patch
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright
from test_team import board, flow
from test_lead import delegated
import swarm_sessions

directory = Path(sys.argv[1]).resolve()
test_path = directory / "browser" / uuid4().hex
with ExitStack() as stack:
    for mod in (board, flow):
        stack.enter_context(patch.object(mod, "RUNS", test_path))
    plan = delegated()
    plan["team"]["lead_seconds"] = 300
    p = flow.create(plan, Path.cwd())
    for actor, source in ((".owner", ".owner"), (".team/review", ".team/check")):
        target = p / actor
        target.mkdir(parents=True)
        stats = swarm_sessions.stats(directory / "live" / source)
        flow.save(
            target / swarm_sessions.FILE,
            dict(stats, scope=dict(cwd=str(target), model=stats["model"])),
        )
    server = stack.enter_context(
        board.ThreadingHTTPServer(("127.0.0.1", 0), board.Handler)
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    stack.callback(server.shutdown)
    url = f"http://127.0.0.1:{server.server_port}/#run={p.name}"
    browser = stack.enter_context(sync_playwright()).chromium.launch(
        args=["--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"]
    )
    for width in (1440, 390):
        errors = []
        page = browser.new_page(
            viewport=dict(width=width, height=890), reduced_motion="reduce"
        )
        page.set_default_timeout(6500)
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.goto(url)
        expect(page.locator("#runState")).to_be_visible()
        if width < 900:
            page.locator("#changes").click()
        panel = page.locator("#agentUsage")
        expect(panel).to_be_visible()
        stats = board.detail(p.name)["sessions"]
        total = sum(row["usage"]["totalTokens"] for row in stats.values())
        expect(panel.locator("summary")).to_contain_text(f"{total:,}")
        panel.locator("summary").click()
        expect(panel.locator(".usage-row")).to_have_count(2)
        expect(panel).to_contain_text("恢复 1 次")
        assert panel.evaluate("(n)=>n.scrollWidth<=n.clientWidth+1")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.screenshot(path=str(test_path / f"session-{width}.png"))
        page.locator("#agentUsage summary").press("Enter")
        expect(panel.locator("#usageRows")).not_to_be_visible()
        assert not errors, errors
        print(width, total, test_path)
        page.close()
    browser.close()
