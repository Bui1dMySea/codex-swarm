"""Desktop browser regression for mixed batches, reading and clocks. GET fixtures only."""

import json
import os
import time
from pathlib import Path
from io import BytesIO
from PIL import Image
from playwright.sync_api import sync_playwright, expect

out = Path(os.environ["TAL_BOARD_TEST_OUTPUT"])
out.mkdir(exist_ok=True, parents=True)
url = os.environ.get("TAL_BOARD_TEST_URL", "http://127.0.0.1:8642/")
now = time.time()
errors = []
sizes = []


def task(i, status="done", needs=()):
    return dict(
        id=f"job-{i:02d}",
        role="quality",
        model="flash",
        status=status,
        task="查验指标定义和空输入。",
        answer="已核对。" if status == "done" else "",
        attempts=1,
        needs=list(needs),
        started=now - 7260,
        ended=now - 3 if status in ["failed", "done"] else None,
    )


def batch(id, title, tasks):
    return dict(
        id=id * 32,
        title=title,
        series="召回实验",
        project="演示",
        created=now - 7260,
        total=len(tasks),
        tasks=tasks,
        controls=True,
        paused=False,
        active=any(t["status"] == "running" for t in tasks),
    )


def mock(route):
    if route.request.method != "GET":
        errors.append(route.request.method)
        return route.abort()
    if route.request.url.endswith("/runs"):
        route.fulfill(json=[{k: v for k, v in r.items() if k != "tasks"} for r in runs])
    else:
        route.fulfill(json=next(r for r in runs if route.request.url.endswith(r["id"])))


def visible(p, box, selector):
    return p.evaluate(
        """([box,selector])=>{
    const r=document.querySelector(box).getBoundingClientRect(),x=document.querySelector(selector).getBoundingClientRect();
    return x.left>=r.left-1&&x.right<=r.right+1&&x.top>=r.top-1&&x.bottom<=r.bottom+1}""",
        [box, selector],
    )


def shot(p, name):
    pic = Image.open(BytesIO(p.screenshot())).convert("RGB")
    pic.thumbnail((1280, 1280))
    f = out / (name + ".jpg")
    pic.save(f, quality=87, optimize=True)
    assert f.stat().st_size < 204800


def no_overflow(p):
    assert p.evaluate("""()=>document.documentElement.scrollWidth<=innerWidth+1&&
        [...document.querySelectorAll('.heading,.rail-top,.evidence-row,.drawer-body,.timebox,#graphTools')].every(x=>x.scrollWidth<=x.clientWidth+1)""")


def refresh():
    page.locator("#refresh").click()
    page.wait_for_timeout(370)


with sync_playwright() as api:
    b = api.chromium.launch(
        args=["--no-sandbox", "--no-proxy-server", "--disable-dev-shm-usage"],
        ignore_default_args=["--hide-scrollbars"],
    )
    page = b.new_page(viewport=dict(width=1440, height=900))
    page.set_default_timeout(5200)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "console",
        lambda m: errors.append(m.text) if "Board refresh failed" in m.text else None,
    )
    page.route("**/api/**", mock)
    r = batch(
        "a",
        "并行模块 · 边界复核",
        [task(i) for i in range(1, 20)] + [task(20, "failed")],
    )
    runs = [r]
    page.goto(url)
    for w, h in [(1100, 800), (1280, 800), (1440, 900), (1920, 1080)]:
        page.set_viewport_size(dict(width=w, height=h))
        expect(page.locator(".cluster")).to_have_attribute("data-count", "19")
        expect(page.locator("#jumpIssue")).to_contain_text("job-20")
        page.locator("#locate").click()
        assert visible(page, "#viewport", "[data-card=job-20]")
        assert visible(page, "#timeline", "[data-time=job-20]")
        no_overflow(page)
        sizes.append(w)
    page.set_viewport_size(dict(width=1440, height=900))
    page.locator(".cluster").focus()
    page.keyboard.press("Enter")
    expect(page.locator(".agent")).to_have_count(20)
    page.locator("#jumpIssue").click()
    expect(page.locator("#detailTitle")).to_contain_text("job-20")
    page.wait_for_timeout(200)
    assert visible(page, "#viewport", "[data-card=job-20]")
    page.keyboard.press("Escape")
    page.locator("#groupToggle").click()
    expect(page.locator(".cluster")).to_have_count(1)
    page.locator("[data-time=job-13]").click()
    expect(page.locator("[data-card=job-13]")).to_have_attribute("aria-pressed", "true")
    r["tasks"][6].update(status="failed", answer="")
    refresh()
    expect(page.locator("#detailTitle")).to_contain_text("job-13")
    runs.insert(0, batch("b", "第二轮 · 修复验证", [task(1)]))
    refresh()
    expect(page.locator("#newRun")).to_contain_text("1 条新运行")
    expect(page.locator("#title")).to_have_text(r["title"])
    page.locator("#newRun").click()
    expect(page.locator("#title")).to_have_text(runs[0]["title"])
    expect(page.locator("#sequence")).to_contain_text("第 2 / 2 批")
    page.locator("#sequence button").first.click()
    expect(page.locator("#title")).to_have_text(r["title"])
    # One extra skip-level edge must prevent an invalid merge.
    r["tasks"] = [task(i) for i in range(1, 9)] + [
        task(9, needs=[f"job-{i:02d}" for i in range(1, 9)]),
        task(10, needs=["job-09", "job-01"]),
    ]
    r["total"] = 10
    refresh()
    expect(page.locator(".cluster")).to_have_attribute("data-count", "7")
    expect(page.locator(".wire[data-from=job-01][data-to=job-10]")).to_have_count(1)
    page.locator("[data-time=job-02]").click()
    expect(page.locator("#related .neighbor")).to_have_count(1)
    page.keyboard.press("Escape")
    # A complete project fixture with prior test output and a live test in flight.
    tasks = [task(i, "running" if i <= 6 else "done") for i in range(1, 21)]
    for i, t in enumerate(tasks):
        t.update(
            phase="testing" if i < 2 else "thinking" if i < 6 else "verified",
            rounds=37,
            repairs=2,
            project=dict(
                write=["main.py"],
                create=[],
                tests=["test_main.py"],
                acceptance={},
                seconds=43200,
            ),
            elapsed=12362,
            elapsed_at=time.time(),
            events=[
                dict(tool="read_file", at=time.time() - 23, subject="main.py", ok=True)
            ],
            validation=dict(
                file="project",
                files=["main.py"],
                diff="--- a/main.py\n+++ b/main.py\n-x\n+y",
                passed=18 if i < 6 else 20,
                total=20,
                baseline=13,
                baseline_total=20,
                tests=[],
                output="",
                replayed=i >= 6,
                stale=i < 6,
                runtime="Linux · pytest",
            ),
        )
    runs.insert(0, batch("c", "检索链路回归与边界复核", tasks))
    page.evaluate("id=>location.hash='run='+id", runs[0]["id"])
    expect(page.locator(".evidence-row")).to_have_count(20)
    expect(page.locator("#taskList .task-brief")).to_have_count(20)
    expect(page.locator("#taskList")).to_contain_text("正在跑 pytest")
    page.locator("#changesTab").click()
    expect(page.locator(".rail-events").first).to_contain_text("正在跑 pytest")
    expect(page.locator("#evidence")).to_contain_text("预计剩余 8 小时 33 分")
    assert page.locator("#evidence").bounding_box()["height"] > 650
    no_overflow(page)
    shot(page, "projects")
    page.locator(".rail-events").first.click()
    expect(page.locator("#monitor")).to_contain_text("上次测试 18 / 20")
    expect(page.locator("#monitor")).to_contain_text("最近记录")
    expect(page.locator("#rail")).to_be_hidden()
    shot(page, "monitor")
    tasks[0].update(
        phase="paused", status="pending", elapsed=12360, elapsed_at=now - 3000
    )
    refresh()
    expect(page.locator("#monitor")).to_contain_text("剩余 8 小时 34 分")
    page.keyboard.press("Escape")
    page.locator("#evidence").evaluate("el=>el.scrollTop=620")
    page.locator(".rail-diff").nth(10).click()
    page.keyboard.press("Escape")
    assert page.locator("#evidence").evaluate("el=>el.scrollTop") > 400
    page.locator("#railClose").click()
    expect(page.locator("#rail")).to_be_hidden()
    page.locator("#changes").click()
    for w in [960, 1024, 1100, 1280, 1440, 1920]:
        page.set_viewport_size(dict(width=w, height=860))
        no_overflow(page)
        page.locator("#locate").click(trial=True, timeout=3000)
    # A saved project can pass its fixed cases while the model is interrupted.
    tasks[0].update(
        status="uncertain", phase="stopped", error="EmptyModelReply", ended=time.time()
    )
    task_id = tasks[0]["id"]
    long_case = "research/batch_attempt_0001/reviews/test_acceptance.py::test_fixed_cases"
    tasks[0]["validation"].update(
        passed=13,
        total=15,
        stale=False,
        auto="interrupt",
        fixed=dict(passed=3, total=3, missing=0),
        added=dict(passed=10, total=12, missing=0),
        error="pytest 未全部通过",
        tests=[dict(name=long_case, ok=False, before="failed", actual="failed")],
    )
    tasks[0]["events"].append(
        dict(
            tool="auto_tests",
            reason="interrupt",
            ok=False,
            at=time.time(),
            passed=13,
            total=15,
        )
    )
    refresh()
    row = page.locator(".evidence-row[data-id=" + task_id + "]")
    expect(row).to_contain_text("模型空回复")
    expect(row).to_contain_text("验收 3/3")
    expect(row).to_contain_text("新增 10/12")
    row.locator(".rail-tests").click()
    panel = page.locator("#detailContent")
    expect(panel).to_contain_text("固定验收 3/3")
    expect(panel).to_contain_text("新增测试 10/12")
    expect(panel).to_contain_text("中断后自动复验")
    expect(panel.locator(".test-row summary b")).to_have_text("test_fixed_cases")
    expect(panel.locator(".case-path")).to_have_text(long_case)
    expect(panel).not_to_contain_text("干净副本复验通过")
    no_overflow(page)
    shot(page, "validation")
    page.locator("#tab-events").click()
    expect(panel).to_contain_text("自动复验")
    page.locator("#tab-tests").click()
    tasks[0]["validation"].update(stale=True, check_error="OSError", auto=None)
    refresh()
    expect(panel).to_contain_text("自动复验未完成")
    expect(panel).not_to_contain_text("等待新一轮测试")
    assert not errors, errors
    b.close()
print(json.dumps(dict(focus=sizes, rail_rows=20, errors=errors)))
