"""Optional local Chromium acceptance for the collaboration scene (no model calls)."""

import json
import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import board
import flow


def verify(page, path):
    # The client should only show arrivals after its initial read.
    page.wait_for_selector('[data-agent="A.alpha"].active')
    assert not page.is_visible("#bubble")
    assert "发现偏差" in page.inner_text("#panel")
    assert page.inner_text("#panel").index("发现偏差") < page.inner_text("#panel").index("当前工作")
    assert not page.locator("#panel img").count()
    evidence = page.get_by_text("证据、反例与消耗", exact=True)
    evidence.click()
    assert "反例甲" in page.inner_text("#panel")
    evidence.click()
    assert not page.locator('.liveBubble').count()
    point = '[data-agent="A.alpha"]'
    assert page.get_attribute("#zoomFit", "aria-pressed") == "true"
    page.click("#zoomOut")
    assert page.inner_text("#zoomLevel") == "90%"
    page.click("#zoomIn")
    assert page.inner_text("#zoomLevel") == "100%"
    page.click("#zoomFit")
    page.emulate_media(reduced_motion="reduce")
    expect(page.locator(point + " .orb")).to_have_css("animation-name", "none")
    page.emulate_media(reduced_motion="no-preference")
    expect(page.locator(point + " .orb")).to_have_css("animation-name", "workingGreen, drift")
    assert not page.locator('a[href^="/classic"]').count()
    page.click(point)
    canvas = page.locator("#scroll")
    expect(canvas).to_have_css("scrollbar-width", "none")
    expect(canvas).to_have_css("cursor", "default")
    page.hover(point)
    expect(page.locator(point + " .orb")).to_have_css("cursor", "pointer")
    expect(page.locator(point + " .caption")).to_have_css("cursor", "pointer")
    view = canvas.bounding_box()
    x, y = view["x"] + 12, view["y"] + 12
    scene = page.locator("#scene")
    origin = scene.bounding_box()
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 58, y + 32, steps=5)
    expect(canvas).to_have_css("cursor", "move")
    page.mouse.up()
    expect(canvas).to_have_css("cursor", "default")
    shifted = scene.bounding_box()
    assert abs(shifted["x"] - origin["x"] - 58) < 1
    assert abs(shifted["y"] - origin["y"] - 32) < 1
    assert page.is_visible("#reset")
    page.click("#zoomFit")
    scene.click(position={"x": 5, "y": 6})
    assert page.is_visible('#sub.agentStrip .stripRow:first-child [data-person="root"]')

    # Occupied destinations preview a free spot, then settle precisely there.
    node = page.locator(point)
    a = node.bounding_box()
    b = page.locator('[data-agent="A.beta"]').bounding_box()
    page.mouse.move(a["x"] + a["width"]/2, a["y"] + a["height"]/2)
    page.mouse.down()
    page.mouse.move(b["x"] + b["width"]/2, b["y"] + b["height"]/2, steps=5)
    hint = page.locator(".dropHint")
    expect(hint).to_be_visible()
    expect(node).to_have_css("cursor", "move")
    target = hint.bounding_box()
    page.mouse.up()
    expect(hint).to_have_count(0)
    expect(node).to_have_css("cursor", "pointer")
    page.wait_for_function("""([x,y])=>{
        const r=document.querySelector('[data-agent="A.alpha"]').getBoundingClientRect();
        return Math.abs(r.x-x)<1 && Math.abs(r.y-y)<1
    }""", arg=[target["x"], target["y"]])
    assert page.is_visible('#sub.agentStrip .stripRow:first-child [data-person="root"]')
    page.click("#auto")
    rect = page.locator(point).bounding_box()
    x, y = rect["x"] + 20, rect["y"] + 20
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x - 54, y + 31, steps=6)
    page.mouse.up()
    assert page.is_visible("#auto")
    page.mouse.move(2, 2)
    dropped = page.locator(point).bounding_box()
    assert dropped["x"] < rect["x"] - 30

    def send(num, *targets, status=None):
        file = path / "alpha.json"
        row = json.loads(file.read_text())
        if status:
            row["status"] = status
        row.setdefault("events", []).extend(
            dict(
                tool="send",
                message=dict(
                    id=f"alpha:{num}:{target}",
                    sender="alpha",
                    to=target,
                    at=time.time(),
                    text=f"独立验证 {num} <b>原文</b>",
                ),
            )
            for target in targets or ("beta",)
        )
        flow.save(file, row)

    send(1)
    badge = page.locator('.liveBubble[data-sender="A.alpha"]')
    expect(badge).to_be_visible()
    assert not badge.inner_text() and not page.is_visible("#bubble")
    assert "beta" in badge.get_attribute("aria-label")
    assert page.locator(point).bounding_box() == dropped, (dropped, page.locator(point).bounding_box())
    page.hover(point)
    expect(node.locator(".orb")).to_have_css("scale", "1.08")
    expect(page.locator("#links .related")).to_have_count(1)
    page.mouse.move(2, 2)
    expect(page.locator("#links .related")).to_have_count(0)
    badge.click()
    assert page.locator("details[open] .raw").inner_text().endswith("<b>原文</b>")
    send(2)
    page.wait_for_function(
        "()=>document.querySelector('#mail').textContent.endsWith(' 2')"
    )
    assert page.locator("details[open] .raw").inner_text().startswith("独立验证 1")
    page.click("#updates")
    assert page.locator("#thread details").count() == 2
    # A conversation opens on the pinned pair. Empty canvas restores the team.
    assert page.is_visible("#reset")
    page.locator("#scene").click(position={"x": 5, "y": 6})
    assert page.is_visible('#sub.agentStrip .stripRow:first-child [data-person="root"]')
    assert page.locator(point).bounding_box() == dropped
    page.click("#history")
    assert page.locator(".hit[data-pair]").count() == 1
    page.click(point)
    page.hover('[data-agent="A.gamma"]')
    expect(node.locator(".orb")).to_have_css("scale", "1.08")
    expect(page.locator("#links .related")).to_have_count(1)
    assert "alpha" in page.inner_text("#scope")
    page.locator("#scene").click(position={"x": 5, "y": 6})
    assert page.is_visible("#everyone")
    assert page.locator(point).get_attribute("aria-pressed") == "false"
    page.click(point)
    page.click("#panel .entry[data-pair]")
    assert page.locator("#thread details").count() == 2
    page.click("[data-back]")
    page.wait_for_selector("#panel .entry[data-pair]")
    assert page.locator(point).get_attribute("aria-pressed") == "true"
    page.click("#play")
    page.click("#togglePlay")
    assert page.locator("#seek").get_attribute("max") == "2"
    assert "独立验证 1" in page.inner_text("#bubble")
    page.locator("#seek").press("End")
    assert "独立验证 2" in page.inner_text("#bubble")
    page.locator("#seek").press("Home")
    page.select_option("#speed", "4")
    page.click("#togglePlay")
    page.wait_for_function("()=>document.querySelector('#seek').value==='2'")
    page.click("#exitPlay")
    assert not page.is_visible("#bubble")
    page.click("#sceneMode")
    assert page.locator(point).bounding_box() == dropped, (dropped, page.locator(point).bounding_box())
    # Status changes and simultaneous arrivals must not restart the scene.
    page.locator("#scene").click(position={"x": 5, "y": 6})
    page.mouse.move(2, 2)
    page.evaluate("()=>{window.beforePoll=[...document.querySelectorAll('.person')]}")
    send(3, "beta", "gamma", "delta", status="done")
    trails = page.locator(".transmitting .signal:has(circle[visibility=visible])")
    expect(trails).to_have_count(3)
    expect(page.locator(".lit")).to_have_count(4)
    assert page.locator(point).get_attribute("data-mode") == "ready"
    assert page.evaluate("()=>beforePoll.every(node=>node.isConnected)")
    assert page.locator(point).bounding_box() == dropped
    # Three messages from a single sender occupy one badge. A second
    # sender has an independent badge, even on the same conversation.
    expect(page.locator(".liveBubble")).to_have_count(1)
    before = badge.bounding_box()
    page.locator(point).press("ArrowUp")
    assert badge.bounding_box() != before
    flow.save(
        path / "beta.json",
        dict(
            run=path.name, id="beta", status="uncertain", phase="stopped",
            error="WebSocketTimeoutException",
            events=[
                dict(tool="recover", summary="负责人已下达修正方案，按新要求恢复"),
                dict(tool="send", message=dict(
                    id="beta:1", sender="beta", to="alpha", at=time.time(), text="独立复验"
                )),
            ],
        ),
    )
    expect(page.locator(".liveBubble")).to_have_count(2)
    page.hover('[data-agent="A.gamma"]')
    expect(page.locator(".transmitting")).to_have_count(3)
    expect(badge).to_have_count(0, timeout=11500)
    expect(page.locator(".liveBubble")).to_have_count(0, timeout=11500)
    expect(page.locator(".transmitting")).to_have_count(0)
    page.click('[data-agent="A.beta"]')
    assert "回复超时，交付待确认" in page.inner_text("#panel")
    assert "此前记录" in page.inner_text("#panel")
    assert "按新要求恢复" not in page.inner_text("#panel")
    flow.save(path/"new1.json",flow.roster.seed(path,"new1"))
    flow.save(path/".decisions.json", dict(run=path.name,items=[
        dict(number=1,key="change",action="dispatch",source="lead",reason="交接复验",
             at=time.time(),hires=[dict(id="new1",template="alpha",replaces="alpha")],
             controls=[dict(to="alpha",action="end",seconds=0)],
             assignments=[dict(to="new1",text="【核验】复验",acceptance="结果一致")])]))
    expect(page.locator('[data-agent="A.new1"]')).to_be_visible(timeout=11000)
    expect(page.locator('[data-agent="A.alpha"].retired')).to_be_visible()
    expect(page.locator('[data-agent="A.alpha"]')).to_contain_text("已退役")
    page.click("#reset")
    expect(page.locator('#sub [data-person="A.new1"]')).to_have_count(1)
    expect(page.locator('#sub [data-person="A.alpha"]')).to_contain_text("已退役")
    page.click('[data-agent="A.new1"]')
    expect(page.locator("#panel")).to_contain_text("成员交接")
    expect(page.locator("#panel")).to_contain_text("alpha")
    flow.save(
        path / ".decisions.json",
        dict(
            run=path.name,
            items=[
                dict(
                    number=1,
                    key="test",
                    action="complete",
                    terminal=True,
                    at=time.time(),
                    reason="离线验证",
                )
            ],
        ),
    )
    page.wait_for_selector('#history[aria-pressed="true"]')
    page.click("#sceneMode")
    assert not page.locator(".person").count()
    page.click("[data-history]")
    assert page.locator(".person").count() == 5


def verify_termination(page, url):
    def create(title, **options):
        return flow.create(
            dict(
                series="封存验收",
                title="封存验收｜" + title,
                tasks=[dict(id="alpha", task="验证"), dict(id="beta", task="核对")],
                **options,
            ),
            Path.cwd(),
            start_paused=True,
        )

    earlier = create("历史阶段")
    opts = dict(
        collaboration_id="archive_test",
        team=dict(lead="astra", goal="检查封存", acceptance="保留记录"),
    )
    a, b = create("甲组", **opts), create("乙组", **opts)
    flow.terminate(a, "保留原有实验")
    page.goto("about:blank")
    page.goto(url + "#run=" + a.name)
    page.wait_for_function("()=>document.querySelector('#stamp').textContent==='已暂停'")
    assert page.locator("#history").get_attribute("aria-pressed") == "false"
    flow.terminate(b, "保留原有实验")
    page.wait_for_selector('#history[aria-pressed="true"]')
    page.wait_for_function("()=>document.querySelector('#stamp').textContent==='已终止'")
    assert "终止原因" in page.inner_text("#panel")
    assert "验收结果" not in page.inner_text("#panel")
    assert page.inner_text("#panel").count("保留原有实验") == 1
    assert "已终止" in page.inner_text('.target[aria-current="true"]')
    dates = page.locator(".target time").evaluate_all("els=>els.map(e=>e.dateTime)")
    assert dates and dates == sorted(dates, reverse=True)
    page.select_option("#taskFilter", "open")
    assert page.locator('.target[aria-current="true"]').count() == 0
    page.select_option("#taskFilter", "ended")
    assert page.locator('.target[aria-current="true"]').count() == 1
    page.select_option("#taskFilter", "all")
    page.select_option("#stages", earlier.name)
    page.wait_for_function("()=>document.querySelector('#stamp').textContent==='已暂停'")
    assert flow.owner.closure(earlier) is None


def main():
    runs = flow.swarm.STATE / "offline-tests" / uuid4().hex
    with patch.object(board, "RUNS", runs), patch.object(flow, "RUNS", runs):
        path = flow.create(
            dict(
                series="协作现场",
                title="协作现场｜离线验收",
                team=dict(lead="astra", goal="核对交互", acceptance="无重放"),
                tasks=[dict(id=m, task="独立测试") for m in ["alpha", "beta", "gamma", "delta"]],
            ),
            Path.cwd(),
        )
        flow.save(
            path / "alpha.json",
            dict(
                run=path.name,
                id="alpha",
                status="running",
                phase="thinking",
                attempts=1,
            ),
        )
        flow.save(path / ".decisions.json", dict(run=path.name, items=[
            dict(key="fixture", number=1, at=time.time(), action="wait", source="lead", reason="检查",
                 report=dict(finding="发现偏差 <img>", evidence="复算记录", counterexample="反例甲",
                             next_step="核验口径", cost="1 秒"))]))
        with (
            board.ThreadingHTTPServer(("127.0.0.1", 0), board.Handler) as server,
            flow.lock(path),
        ):
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                with (
                    sync_playwright() as p,
                    p.chromium.launch(
                        args=["--no-sandbox", "--no-proxy-server"]
                    ) as browser,
                ):
                    page = browser.new_page(viewport=dict(width=1440, height=900))
                    errors = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.set_default_timeout(12000)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    verify(page, path)
                    verify_termination(page, f"http://127.0.0.1:{server.server_port}/")
                    assert not errors, errors
            finally:
                server.shutdown()
    print("PASS: concurrent arrivals, stable status updates, stable drag, pinned thread, update, closure, history")


if __name__ == "__main__":
    main()
