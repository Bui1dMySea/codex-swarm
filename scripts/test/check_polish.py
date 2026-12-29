"""Desktop inspection, same-origin presentation only, no model or state writes."""

from pathlib import Path
import os, json
from io import BytesIO
from playwright.sync_api import sync_playwright, expect
from PIL import Image

root = Path(os.environ["TAL_BOARD_TEST_OUTPUT"])
root.mkdir(exist_ok=True, parents=True)
os.environ["TMPDIR"] = str(root)
base = os.environ.get("TAL_BOARD_TEST_URL", "http://127.0.0.1:8642/")
errors = []
report = []


def capture(name):
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(200)
    assert page.evaluate(
        """()=>document.documentElement.scrollWidth<=innerWidth && [...document.querySelectorAll(".drawer-body,.heading,.detail-tabs,.timebox,.drawer-top")].every(x=>x.scrollWidth<=x.clientWidth+1)"""
    )
    img = Image.open(BytesIO(page.screenshot())).convert("RGB")
    img.thumbnail((1280, 1280))
    file = root / (name + ".jpg")
    img.save(file, quality=88, optimize=True)
    assert file.stat().st_size <= 204800
    report.append([name, img.size, file.stat().st_size])


def intercept(route):
    assert route.request.method == "GET"
    route.fulfill(json=[summary] if route.request.url.endswith("/runs") else run)


with sync_playwright() as p:
    b = p.chromium.launch(
        args=["--no-sandbox", "--no-proxy-server", "--disable-dev-shm-usage"],
        ignore_default_args=["--hide-scrollbars"],
    )
    page = b.new_page(viewport=dict(width=1440, height=920), reduced_motion="reduce")
    page.set_default_timeout(4400)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base + "#run=" + os.environ["TAL_TEST_POLISH_A"])
    page.wait_for_selector(".agent")
    expect(page.locator(".route-arrow")).to_have_count(4)
    capture("desktop")
    page.locator("[data-time=review-safety]").hover()
    expect(page.locator(".agent.traced")).to_have_attribute(
        "data-card", "review-safety"
    )
    expect(page.locator(".wire.traced")).to_have_count(2)
    page.locator("#title").hover()
    expect(page.locator(".wire.traced")).to_have_count(0)
    page.locator("[data-card=graph-layout]").click()
    page.locator(".prompt-toggle").first.click()
    expect(page.locator(".prompt-toggle").first).to_have_attribute(
        "aria-expanded", "true"
    )
    page.locator(".prompt-toggle").first.click()
    page.locator(".raw").first.click()
    expect(page.locator(".response")).to_contain_text("**")
    page.locator(".raw").first.click()
    for w, h in [(1138, 854), (1280, 800), (1680, 998), (980, 840)]:
        page.set_viewport_size(dict(width=w, height=h))
        capture("desktop-" + str(w))
    page.set_viewport_size(dict(width=1440, height=920))
    page.goto(base + "#run=" + os.environ["TAL_TEST_POLISH_B"])
    page.wait_for_selector("[data-card=patch]")
    page.locator("[data-card=patch]").click()
    page.locator("#tab-diff").click()
    page.locator("#widen").click()
    capture("review")
    page.locator("#widen").click()
    page.locator("#close").click()
    summary = dict(
        id="b" * 32,
        title="长实验 · 分支复核",
        project="演示",
        created=1797933060,
        total=2,
    )
    code = "**检查**\n\n1. 执行 `pytest`\n2. 核对结果\n\n```python\nprint('<img src=x>')\n```\n<script>throw 2</script>"
    run = dict(
        summary,
        active=False,
        controls=True,
        paused=False,
        tasks=[
            dict(
                id="check" + str(i),
                task="检查评测结果",
                role="analyze",
                model="flash",
                status="done",
                attempts=1,
                started=1797933060,
                ended=1797933060 + 43200 - i,
                needs=[],
                answer=code,
            )
            for i in range(2)
        ],
    )
    page.route("**/api/**", intercept)
    page.goto(base + "#run=" + summary["id"])
    page.locator("[data-card=check0]").click()
    expect(page.locator(".response strong")).to_have_text("检查")
    expect(page.locator(".response img,.response script")).to_have_count(0)
    expect(page.locator("[data-time=check0] .time-duration")).to_contain_text("12")
    assert page.locator("[data-time=check0] .time-duration").inner_text() != "720分0秒"
    page.locator(".raw").click()
    assert page.locator(".response").text_content() == code
    capture("hours")
    assert not errors, errors
    b.close()
(root / "polish.json").write_text(
    json.dumps(dict(screens=report, errors=errors), indent=2)
)
print(len(report), "desktop captures", errors)
