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
    for width, replay in ((1620, True), (390, True), (1620, False), (390, False)):
        view = "history" if replay else "scene"
        page = browser.new_page(
            viewport={"width": width, "height": 900}, reduced_motion="reduce"
        )
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        if not replay:
            # Render an isolated live preview without reopening the archived run.
            record = board.detail(run, scene=True)
            record.update(closed=False, active=True)
            # Spread exchanges over hours to catch accidental time-window filtering.
            for i, m in enumerate(reversed(record["messages"])):
                m["at"] -= i * 3600
            record["created"] = record["messages"][0]["at"] - 1
            for actor in record["agents"].values():
                actor["state"] = "running"
            page.route("**/api/scene/" + run, lambda route: route.fulfill(json=record))
        page.goto(f"http://127.0.0.1:{srv.server_port}/#run={run}&view={view}")
        page.locator("#nodes [data-agent]").first.wait_for(state="visible", timeout=30000)
        print(width, errors, page.locator("body").inner_text()[:150], flush=True)
        assert not errors and page.evaluate(
            "document.documentElement.scrollWidth<=innerWidth"
        )
        assert page.get_by_text("北辰", exact=True).count()
        coords = page.locator("#nodes [data-agent]").evaluate_all("""els=>Object.fromEntries(els.map(el=>{
            const r=el.getBoundingClientRect();
            return [el.dataset.agent,[Math.round(r.x+r.width/2),Math.round(r.y+r.height/2)]]
        }))""")
        print("layout", view, width, coords, flush=True)
        assert coords["root"][1] < coords["L0"][1] == coords["L1"][1]
        for lead, member in (("L0", "L0.calc"), ("L1", "L1.audit")):
            assert coords[lead][1] < coords[member][1]
            assert abs(coords[lead][0] - coords[member][0]) <= 2
        assert abs(2 * coords["root"][0] - coords["L0"][0] - coords["L1"][0]) <= 2
        page.screenshot(path=str(Path(out) / f"hierarchy-{view}-{width}.png"))
        count = "()=>Array.from(document.querySelectorAll('#links [data-count]')).reduce((n,e)=>n+Number(e.dataset.count),0)"
        assert page.evaluate(count) == 14
        assert page.locator("#links title", has_text="创建负责人").count() == 2
        assert page.locator("#links title", has_text="创建成员").count() == 2
        assert "累计交流量" in page.locator("#frequency").text_content()
        if width > 600:
            page.locator("#play").evaluate("el=>el.click()")
            for step in [1, 8, 18, 3]:
                page.locator("#seek").evaluate(
                    "(el,n)=>{el.value=n;el.dispatchEvent(new Event('input'))}", step
                )
                assert page.evaluate(count) == max(0, step - 4)
                if step in (1, 3):
                    assert ("创建负责人" if step == 1 else "创建成员") in page.locator("#bubble").inner_text()
            page.locator("#exitPlay").evaluate("el=>el.click()")
            assert page.evaluate(count) == 14
            print(
                page.locator("[data-agent]").evaluate_all(
                    "els=>els.map(x=>x.dataset.agent)"
                )
            )
            page.locator('[data-agent="L0.calc"],[data-pick="L0.calc"]').first.click(
                timeout=2500
            )
            page.wait_for_timeout(300)
            assert "创建者" in page.locator("body").inner_text()
            page.mouse.move(1,1)
            page.locator("#panel [data-reset]").first.evaluate("el=>el.click()")
        for pair, label in (("L0~root", "创建负责人"), ("L0~L0.calc", "创建成员")):
            page.set_default_timeout(3000)
            page.locator("#links .hit[data-pair='"+pair+"']").evaluate("el=>el.dispatchEvent(new MouseEvent('click',{bubbles:true}))")
            first = page.locator("#thread details").first
            assert first.get_attribute("open") is not None and label in first.inner_text()
            assert page.locator("#thread details", has_text=label).count() == 1
            page.mouse.move(1,1)
            page.locator("#panel [data-reset]").first.evaluate("el=>el.click()")
        page.screenshot(path=str(Path(out) / f"pool-{view}-{width}.png"))
        assert not errors, errors
        page.close()
    browser.close()
    srv.shutdown()
