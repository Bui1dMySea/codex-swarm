"""Playwright smoke test. Use the live loopback server and intercept synthetic transitions."""

import io
import json
import os
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[2] / ".local"
OUT = ROOT / ".codex/dual-source/tmp/tal-swarm/ui-check"
OUT.mkdir(mode=0o700, parents=True, exist_ok=True)
os.environ["TMPDIR"] = str(OUT)
URL = os.environ.get("TAL_BOARD_TEST_URL", "http://127.0.0.1:8642/")
report = {}


def snapshot(page, name):
    pic = Image.open(io.BytesIO(page.screenshot())).convert("RGB")
    pic.thumbnail((1280, 1280))
    target = OUT / f"{name}.jpg"
    pic.save(target, quality=78, optimize=True)
    report[name] = [str(target), pic.size, target.stat().st_size]
    assert target.stat().st_size <= 204800


def layout(page):
    return page.evaluate(
        """() => document.documentElement.scrollWidth<=innerWidth && [...document.querySelectorAll('button,select,.card,.timebox')].every(el=>el.getBoundingClientRect().right<=innerWidth+1)"""
    )


with sync_playwright() as p:
    browser = p.chromium.launch(
        headless=True,
        args=["--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"],
    )
    errors = []
    page = browser.new_page(
        has_touch=True, viewport=dict(width=1440, height=950), reduced_motion="reduce"
    )
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.goto(URL)
    page.wait_for_selector(".card", timeout=12000)
    assert page.locator("#state").inner_text() == "已连接"
    assert layout(page)
    report["live_runs"] = page.locator("#history button").count()
    page.locator("#recent").click()
    page.locator("#history button").filter(has_text="补丁建议与交叉评审").first.click()
    expect(page.locator("#title")).to_have_text("补丁建议与交叉评审")
    assert page.locator(".card").count() == 3
    assert page.locator("#follow").get_attribute("aria-pressed") == "false"
    snapshot(page, "desktop")
    page.locator("[data-card=quality]").focus()
    page.keyboard.press("Enter")
    assert page.locator("dialog").is_visible()
    assert "上游材料" in page.locator("#detailContent").inner_text()
    assert "完整回复" in page.locator("#detailContent").inner_text()
    page.keyboard.press("Escape")
    assert page.evaluate("document.activeElement.dataset.card") == "quality"
    page.locator("#larger").click()
    expect(page.locator("#actual")).to_have_text("60%")
    page.locator("#actual").click()
    page.locator("#list").click()
    assert page.locator(".rows .card").count() == 3
    page.locator("#expand").click()
    assert not page.locator("#timeline").is_visible()
    page.locator("#expand").click()
    page.locator("#kanban").click()
    page.locator("#recent").click()
    page.locator("#search").fill("不存在的任务")
    assert page.locator("#history button").count() == 0
    page.locator("#search").fill("")
    page.locator("#dismiss").click()
    page.locator("#graph").click()
    page.set_viewport_size(dict(width=390, height=844))
    assert layout(page)
    snapshot(page, "mobile")
    page.locator("[data-card=spec]").tap() if page.evaluate(
        "navigator.maxTouchPoints>0"
    ) else page.locator("[data-card=spec]").click()
    assert page.locator("dialog").is_visible()
    assert page.evaluate('document.querySelector("dialog").scrollWidth<=innerWidth')
    page.locator("#close").click()
    page.set_viewport_size(dict(width=320, height=700))
    assert layout(page)
    report["live_checks"] = [
        "history",
        "keyboard",
        "focus-return",
        "details",
        "upstream",
        "view-switch",
        "filter",
        "mobile-390-320",
        "reduced-motion",
    ]
    page.set_viewport_size(dict(width=1366, height=850))
    one = dict(
        id="a" * 32, title="模拟批次甲", created=1797923520, total=1, project="验收"
    )
    two = dict(one, id="b" * 32, title="模拟批次乙")
    mock = dict(items=[one], state="pending", offline=False)

    def intercept(route):
        if mock["offline"]:
            return route.fulfill(status=503, body="offline")
        if route.request.url.endswith("/runs"):
            return route.fulfill(json=mock["items"])
        summary = next(
            (r for r in mock["items"] if r["id"] == route.request.url.split("/")[-1]),
            None,
        )
        if summary is None:
            return route.continue_()
        task = dict(
            id="safe",
            needs=[],
            model="flash",
            role="analyze",
            task="<img src=x onerror=alert(1)>",
            attempts=1,
            status=mock["state"],
            started=1797923521,
            ended=1797923524,
            answer="A" * 2000 if mock["state"] == "done" else "",
        )
        route.fulfill(
            json=dict(summary, tasks=[task], active=mock["state"] == "running")
        )

    page.route("**/api/**", intercept)
    page.locator("#follow").click()
    expect(page.locator("#title")).to_have_text("模拟批次甲")
    assert page.locator("#cards img").count() == 0
    mock["items"] = [two, one]
    mock["state"] = "running"
    page.wait_for_selector(".bar.active", timeout=6500)
    assert page.locator("#title").inner_text() == "模拟批次乙"
    assert (
        page.locator(".bar.active").evaluate("e=>getComputedStyle(e).animationName")
        == "none"
    )
    page.locator(".card").click()
    mock["state"] = "done"
    expect(page.locator("#detailContent h3").last).to_have_text(
        "完整回复", timeout=6500
    )
    assert page.locator("#detailContent pre").last.inner_text() == "A" * 2000
    page.keyboard.press("Escape")
    mock["offline"] = True
    page.locator("#refresh").click()
    page.wait_for_selector("#notice", timeout=5000)
    mock["offline"] = False
    mock["state"] = "failed"
    page.wait_for_selector("#notice", state="hidden", timeout=5500)
    expect(page.locator(".card")).to_contain_text("请求失败")
    report["simulated_checks"] = [
        "latest",
        "pending",
        "running",
        "done",
        "full-text",
        "safe-text",
        "offline",
        "reconnect",
        "failed",
    ]
    report["page_errors"] = errors
    assert not errors, errors
    browser.close()
(OUT / "checks.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
print(json.dumps(report, ensure_ascii=False))
