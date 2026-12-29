"""Mixed named/legacy batch history and independent large graph drag. No model calls."""

import os
import time
from playwright.sync_api import expect, sync_playwright

url = os.getenv("TAL_BOARD_TEST_URL", "http://127.0.0.1:8642/")
now = int(time.time())
errors = []


def run(i, title, series=None, scope="repo", age=0):
    tasks = [
        dict(
            id=f"unit{j}",
            task=f"复核 {j}",
            status="done",
            role="quality",
            model="flash",
            answer="完成",
            started=now - 90,
            ended=now - 20,
            needs=[] if j < 8 else [f"unit{k}" for k in range(j - 8, 8, 2)],
            attempts=1,
        )
        for j in range(10)
    ]
    return dict(
        id=f"{i:032x}",
        title=title,
        series=series,
        scope=scope,
        project="demo",
        total=len(tasks),
        created=now + i - age,
        tasks=tasks,
        controls=True,
        active=False,
        paused=False,
    )


named = "批改 DEMO 第二阶段"
latest = run(5, "DEMO 关键统计库并行开发与交叉评审", named)
runs = [
    latest,
    run(4, "DEMO 同题反例复核"),
    run(3, "DEMO 沙箱｜输出复核"),
    run(2, "DEMO 第二阶段｜交叉核验"),
    run(1, "DEMO 第二阶段｜反例审查"),
    run(0, "DEMO 另一目录", scope="other"),
]


def mock(route):
    assert route.request.method == "GET"
    key = route.request.url.split("/")[-1]
    if key == "runs":
        route.fulfill(json=[{k: v for k, v in r.items() if k != "tasks"} for r in runs])
    else:
        route.fulfill(json=next(r for r in runs if r["id"] == key))


def check_single(page):
    loc = page.locator
    page.goto(url + "#run=" + runs[-1]["id"])
    expect(loc(".agent")).to_have_count(10)
    expect(loc("#sequence")).to_be_hidden()
    expect(loc("#fitSeries")).to_have_attribute("aria-pressed", "true")
    loc("#actual").click()
    expect(loc("#actual")).to_have_text("100%")
    for _ in range(6):
        loc("#larger").click()
    port = loc("#viewport")
    port.evaluate("n=>n.scrollTo(0,0)")
    box = port.bounding_box()
    assert port.evaluate(
        "n=>n.scrollHeight>n.clientHeight+140 && n.scrollWidth>n.clientWidth+100"
    )
    x, y = box["x"] + 190, box["y"] + 195
    assert page.evaluate(
        "([x,y])=>!document.elementFromPoint(x,y).closest('button')", [x, y]
    )
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x - 88, y - 130, steps=10)
    page.mouse.up()
    page.wait_for_timeout(320)
    scroll = port.evaluate("n=>[n.scrollLeft,n.scrollTop]")
    assert scroll == [88, 130], scroll
    expect(loc("#detail")).to_be_hidden()
    loc("#refresh").click()
    page.wait_for_timeout(300)
    assert port.evaluate("n=>[n.scrollLeft,n.scrollTop]") == scroll
    expect(port).not_to_have_class("panning")
    assert not errors, errors
    print("single graph drag OK", scroll)


def check_history(page):
    loc = page.locator
    page.goto(url + "#run=" + latest["id"])
    expect(loc("#sequence")).to_contain_text("第 5 / 5 批")
    expect(loc("#fitSeries")).to_have_attribute("aria-pressed", "true")
    expect(loc("#windowRange")).to_contain_text("3 – 5 / 5")
    expect(loc(".batch-field")).to_have_count(3)
    loc("#recent").click()
    expect(loc("#history .series[open] button")).to_have_count(5)
    expect(loc("#history .series summary")).to_contain_text(named)
    expect(loc("#history .series summary")).to_contain_text("自动关联")
    loc("#search").fill("反例审查")
    expect(loc("#history .series button")).to_contain_text("第 1 批")
    page.keyboard.press("Escape")
    loc("#earlier").click()
    expect(loc("#windowRange")).to_contain_text("2 – 4 / 5")
    assert page.url.endswith(latest["id"])
    assert not errors, errors
    print("mixed history and window OK")


def check_boundaries(page):
    def groups(*records):
        entries = [{k: v for k, v in r.items() if k != "tasks"} for r in records]
        return page.evaluate(
            "rows=>groupRuns(rows).map(g=>g.items.map(t=>parseInt(t.id,16)))", entries
        )

    # No cross-project joins, substring matches, phase collisions or age leakage.
    assert groups(latest, run(4, "DEMO 补充", scope="other")) == [[5], [4]]
    assert groups(latest, run(4, "DEMOX 补充"), run(3, "核对 DEMO 口径")) == [
        [5],
        [4],
        [3],
    ]
    assert groups(latest, run(4, "DEMO 第一阶段"), run(3, "DEMO 补充", age=100000)) == [
        [5],
        [4],
        [3],
    ]
    assert groups(latest, run(4, "【dsr】第 2 阶段")) == [[5, 4]]
    assert groups(run(6, "DEMO：补充测试"), latest) == [[6, 5]]
    assert groups(latest, run(4, "无代号标题", named, age=100000)) == [[5, 4]]
    other = run(6, "DEMO 交叉", "评测 DEMO 第二阶段")
    assert groups(other, latest, run(4, "DEMO 第二阶段")) == [[6], [5], [4]]
    third = run(6, "DEMO 复核", "批改 DEMO 第三阶段")
    assert groups(third, latest, run(4, "DEMO 第二阶段")) == [[6], [5, 4]]
    print("scope, phase, aliases, time window and conflicts OK")


with sync_playwright() as api:
    browser = api.chromium.launch(
        args=["--no-sandbox", "--no-proxy-server", "--disable-dev-shm-usage"]
    )
    page = browser.new_page(
        viewport=dict(width=1060, height=840), reduced_motion="reduce"
    )
    page.route("**/api/**", mock)
    page.on("pageerror", lambda e: errors.append(str(e)))
    check_single(page)
    check_history(page)
    check_boundaries(page)
    browser.close()
