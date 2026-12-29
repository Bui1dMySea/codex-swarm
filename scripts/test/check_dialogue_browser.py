"""Probe real board HTTP serialization and interaction without touching its listener."""

import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import board
from playwright.sync_api import sync_playwright

run, out = sys.argv[1:3]
with (
    board.ThreadingHTTPServer((board.HOST, 0), board.Handler) as srv,
    sync_playwright() as driver,
):
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    browser = driver.chromium.launch(
        args=["--no-sandbox", "--no-proxy-server"],
    )
    for width in (1620, 390):
        page = browser.new_page(viewport={"width": width, "height": 900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"http://127.0.0.1:{srv.server_port}/#run={run}&view=history")
        page.wait_for_selector("#nodes [data-agent]", timeout=12000)
        print(width, page.locator("#sub").text_content(), errors, flush=True)
        assert not errors
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert "负责人互聊 0 条" in page.locator("#sub").text_content()
        assert "研究笔记 1 条" in page.locator("#sub").text_content()
        assert "交付 2 次" in page.locator("#sub").text_content()
        assert page.locator("#nodes [data-agent]").count() == 3
        if width > 600:
            page.get_by_text("公开研究笔记", exact=True).wait_for(timeout=3000)
            page.locator("#panel details").last.locator("summary").click(timeout=3000)
            assert "任务成员池" not in page.locator("#panel").inner_text()
        page.screenshot(path=str(Path(out) / f"notes-{width}.png"))
        page.close()
    browser.close()
    srv.shutdown()
