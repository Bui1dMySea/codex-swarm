"""Check the current research question and history against the recorded revision count."""
import sys
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import board
import flow
import pool

run, *live = sys.argv[1:]
state = pool.read(flow.RUNS / run)
count = len(state["study"]["history"])
assert count
with board.ThreadingHTTPServer((board.HOST, 0), board.Handler) as srv, sync_playwright() as pw:
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    browser = pw.chromium.launch(args=["--no-sandbox","--no-proxy-server"])
    for width in (1620,390):
        page = browser.new_page(viewport=dict(width=width,height=900))
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.goto(f"http://127.0.0.1:{8642 if live else srv.server_port}/#run={run}&view=history")
        page.set_default_timeout(9000)
        page.wait_for_selector("#nodes [data-agent]")
        if width<600:
            page.locator('#openInfo').click()
        history=page.locator("#studyHistory")
        history.locator(":scope > summary").click()
        assert history.locator("details").count()==count
        history.locator("details > summary").first.focus()
        page.keyboard.press("Enter")
        assert history.locator("details[open] .raw").inner_text().strip()
        first=history.locator("details").last
        first.locator("summary").click()
        first.locator(".prose table").wait_for()
        assert first.locator(".prose h3").count() >= 2
        assert first.locator(".prose strong").count() >= 2
        assert first.locator(".prose tbody tr").count() >= 3
        assert "###" not in first.locator(".prose").inner_text()
        assert "**" not in first.locator(".prose").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth && document.querySelector('#right').scrollWidth<=document.querySelector('#right').clientWidth+1")
        assert not errors, errors
        print(width,count,"versions OK")
        page.close()
    browser.close()
    srv.shutdown()
