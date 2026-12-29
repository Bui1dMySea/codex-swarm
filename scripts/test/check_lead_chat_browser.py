"""Check the Astra line and conversation against an isolated board server."""

from contextlib import ExitStack
from pathlib import Path
import threading
from unittest.mock import patch
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from test_team import board, flow
from test_lead_chat import chat_plan


ROOT = flow.BASE / "tmp" / ("lead-chat-browser-" + uuid4().hex)
with ExitStack() as stack:
    for module in (board, flow):
        stack.enter_context(patch.object(module, "RUNS", ROOT))
    a, b = [flow.create(chat_plan(), Path.cwd()) for _ in range(2)]
    legacy = chat_plan()
    legacy["team"].pop("lead_chat")
    archived = flow.create(legacy, Path.cwd())
    for n, (path, line) in enumerate(
        ((a, "请核对复验口径。"), (b, "分母经双方确认一致。")), 1
    ):
        flow.save(
            path / ".decisions.json",
            dict(
                run=path.name,
                items=[
                    dict(
                        action="message",
                        number=1,
                        ended=1780000000 + n,
                        message=line,
                        key="",
                        reason="复验证据",
                    ),
                ],
            ),
        )
    server = stack.enter_context(
        board.ThreadingHTTPServer(("127.0.0.1", 0), board.Handler)
    )
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    stack.callback(server.shutdown)
    url = f"http://127.0.0.1:{server.server_port}/"
    browser = stack.enter_context(sync_playwright()).chromium.launch(
        args=["--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"]
    )
    for width in (1440, 390):
        page = browser.new_page(
            viewport=dict(width=width, height=900), reduced_motion="reduce"
        )
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(url + "#run=" + a.name)
        line = page.locator("#leadConversationOpen")
        expect(page.locator(".collaboration-lead")).to_have_count(2)
        expect(line).to_have_accessible_name("查看 Astra 1 与 Astra 2 的对话，共 2 条")
        expect(line).to_contain_text("↔ 2")
        if width > 600:
            assert page.evaluate("""()=>{
                const [a,b]=[...document.querySelectorAll(".collaboration-lead")].map(n=>n.getBoundingClientRect());
                const link=document.querySelector("#leadConversationOpen").getBoundingClientRect();
                return link.left>=a.right && link.right<=b.left && link.top>=a.top && link.bottom<=b.bottom;
            }""")
        line.press("Enter")
        dialogue = page.get_by_role("dialog", name="Astra 对话")
        expect(dialogue.locator(".lead-message-head strong")).to_have_text(
            ["Astra 1 → Astra 2", "Astra 2 → Astra 1"]
        )
        expect(dialogue.locator(".lead-message p")).to_have_text(
            ["请核对复验口径。", "分母经双方确认一致。"]
        )
        assert page.evaluate("()=>document.documentElement.scrollWidth<=innerWidth")
        page.keyboard.press("Escape")
        expect(dialogue).to_be_hidden()
        expect(line).to_be_focused()
        page.goto(url + "#run=" + archived.name)
        expect(page.locator("#title")).to_be_visible()
        expect(line).to_be_hidden()
        assert page.request.get(url + "api/lead-chat/" + archived.name).status == 404
        assert not errors, errors
        print(f"{width}px: link, both directions, full text and keyboard verified")
        page.close()
    browser.close()
