"""Read-only browser smoke test for a real delegated handoff, before/after main acceptance."""

from contextlib import ExitStack
from pathlib import Path
import json
import sys
import threading

from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import board

target, folder = sys.argv[1:3]
out = Path(folder)
out.mkdir(exist_ok=True, parents=True)
record = board.detail(target)
assert record["team"]["lead"] == "astra" and record["team"]["messages"] == 2
closed = bool(record["closure"])
with ExitStack() as stack:
    if len(sys.argv) > 3:
        url = sys.argv[3]
    else:
        server = stack.enter_context(
            board.ThreadingHTTPServer(("127.0.0.1", 0), board.Handler)
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/"
    browser = stack.enter_context(sync_playwright()).chromium.launch(
        args=["--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"]
    )
    errors = []
    checks = []
    for width, height in [(1440, 900), (390, 844)]:
        page = browser.new_page(
            viewport={"width": width, "height": height}, reduced_motion="reduce"
        )
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on(
            "request",
            lambda req: errors.append(req.method) if req.method != "GET" else None,
        )
        page.set_default_timeout(6500)
        page.goto(url + "#run=" + target)
        expect(page.locator("#runState")).to_have_text(
            "已完成 · 主 Agent 已结束" if closed else "待一休验收"
        )
        expect(page.locator("#dispatch")).to_be_hidden()
        expect(page.locator("#teamLog")).to_contain_text("2 条消息")
        assert page.evaluate("teamRounds(data).length") == 1
        if width > 900:
            expect(page.locator(".leader").filter(has_text="Astra 派工")).to_have_count(
                1
            )
            page.locator(".owner-node").last.click()
            expect(page.locator(".decision-body")).to_contain_text("旧法工期13")
            expect(page.locator(".decision-body")).to_contain_text("新法工期8")
            if closed:
                expect(page.locator(".decision-body")).to_contain_text(
                    "Astra 交回的结论"
                )
            # Multiple simultaneous assignments must create only one new round.
            simulated = page.evaluate("""() => {
               const r=structuredClone(data);
               const at=Math.max(...r.tasks.flatMap(t=>t.events.map(e=>e.ended||e.at)))+5;
               r.tasks.forEach((t,i)=>{
                 const m={sender:"astra",decision:"new",id:"astra:lead_new_"+i,to:t.id,text:"试验",at};
                 r.team.mail.push(m);t.events.push({...m,tool:"receive"});
               });
               return teamRounds(r).map(round=>round.messages.length);
            }""")
            assert simulated == [2, 2], simulated
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        path = out / f"lead-{width}.png"
        page.screenshot(path=str(path))
        checks.append(
            dict(
                width=width,
                height=height,
                screenshot=str(path),
                bytes=path.stat().st_size,
            )
        )
        page.close()
    browser.close()
    assert not errors, errors
    print(json.dumps(dict(terminal=closed, views=checks, errors=errors)))
