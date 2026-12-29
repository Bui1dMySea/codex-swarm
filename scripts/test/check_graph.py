"""Read-only visual and interaction checks. All state changes intercepted in the browser."""

from io import BytesIO
from pathlib import Path
import json
import os
from time import time

from PIL import Image
from playwright.sync_api import expect, sync_playwright

url = os.getenv("TAL_BOARD_TEST_URL", "http://127.0.0.1:8642/")
out = Path(
    os.environ.get(
        "TAL_BOARD_TEST_OUTPUT",
        Path(__file__).resolve().parents[2] / ".local/graph-check",
    )
)
out.mkdir(parents=True, exist_ok=True)
os.environ["TMPDIR"] = str(out)
errors = []
report = {"checks": [], "screens": [], "errors": errors}


def shot(name):
    image = Image.open(BytesIO(page.screenshot())).convert("RGB")
    image.thumbnail((1280, 1280))
    dest = out / f"{name}.jpg"
    image.save(dest, quality=86, optimize=True)
    assert dest.stat().st_size <= 204800
    report["screens"].append([dest.name, image.size, dest.stat().st_size])


def bounds():
    page.evaluate("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
    result = page.evaluate("""() => {
        const boxes=[...document.querySelectorAll('.node')].map(n=>{
            let a=n.getBoundingClientRect(), b=n.querySelector('.caption').getBoundingClientRect();
            return [b.left,a.top,b.right,b.bottom];
        });
        const overlaps=boxes.filter(([x,y,u,v],i)=>boxes.some(([a,b,c,d],j)=>
          j!==i && Math.min(u,c)>Math.max(x,a)+1 && Math.min(v,d)>Math.max(y,b)+1
        )).length;
        return {overlaps, page:document.documentElement.scrollWidth-innerWidth,
          drawer:document.querySelector('dialog').scrollWidth-document.querySelector('dialog').clientWidth,
          width:innerWidth,count:boxes.length};
    }""")
    assert result["page"] <= 0 and result["drawer"] <= 1 and not result["overlaps"], (
        result
    )
    return result


def task(name, status="done", role="analyze", needs=()):
    return dict(
        id=name,
        needs=list(needs),
        model="flash",
        role=role,
        task="检查排序逻辑是否覆盖异常输入，核对边界用例的输出。",
        attempts=1,
        status=status,
        started=start if status != "pending" else None,
        ended=start + 12 if status in ("done", "failed") else None,
        answer="排序与原始次序一致。" if status == "done" else "",
        effort="max",
    )


def intercept(route):
    assert route.request.method == "GET", route.request.method
    if (
        not route.request.url.endswith("/runs")
        and route.request.url.split("/")[-1] not in runs
    ):
        return route.continue_()
    route.fulfill(
        json=items
        if route.request.url.endswith("/runs")
        else runs[route.request.url.split("/")[-1]]
    )


def load(tasks, active=False):
    run.update(tasks=tasks, active=active, total=len(tasks))
    page.locator("#refresh").click()
    if len(tasks) == 43:
        expect(page.locator(".cluster")).to_have_attribute("data-count", "43")
        page.locator("#groupToggle").click()
    expect(page.locator("#cards .agent")).to_have_count(len(tasks))
    bounds()


with sync_playwright() as p:
    b = p.chromium.launch(
        args=["--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"]
    )
    page = b.new_page(
        viewport={"width": 1440, "height": 920}, has_touch=True, reduced_motion="reduce"
    )
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(5500)
    page.goto(url)
    page.wait_for_selector("#cards .agent, #cards .cluster")
    bounds()
    if os.environ.get("TAL_BOARD_CAPTURE_RUN"):
        page.goto(url + "#run=" + os.environ["TAL_BOARD_CAPTURE_RUN"])
        expect(page.locator("#meta")).to_contain_text(
            os.environ["TAL_BOARD_CAPTURE_RUN"][:8]
        )
        bounds()
        shot("live")
        page.locator("#follow").click()
    start = time() - 39
    summary = dict(
        id="c" * 32,
        title="搜索结果去重与排序",
        created=start,
        total=4,
        project="演示 · example_project",
    )
    run = dict(summary, controls=True, paused=False)
    items = [summary]
    runs = {summary["id"]: run}
    page.route("**/api/**", intercept)
    fixture = [
        task("review", "pending", "synthesize", ["unique", "ties", "edge"]),
        task("unique", "done", "patch"),
        task("ties", "failed", "quality"),
        task("edge", "running", "spec"),
    ]
    fixture[2]["error"] = "TimeoutError"
    load(fixture, True)
    expect(page.locator("#title")).to_have_text(summary["title"])
    assert page.locator(".wire").count() == 7
    shot("branch")
    page.locator("[data-card=unique]").click()
    expect(page.locator(".time-row[aria-pressed=true]")).to_have_attribute(
        "data-time", "unique"
    )
    page.locator("#related button").first.click()
    expect(page.locator("#detailTitle")).to_contain_text("review")
    page.locator("[data-time=ties]").click()
    expect(page.locator("#retry")).to_be_disabled()
    page.locator(".inbox").click()
    expect(page.locator(".answer")).to_have_count(4)
    page.locator("#close").click()
    for w in [1800, 1280, 1060, 1024, 861, 800, 768, 620, 600, 390, 320]:
        page.set_viewport_size(dict(width=w, height=840))
        bounds()
        if w == 390:
            shot("phone")
    page.locator("[data-card=ties]").tap()
    expect(page.locator("dialog")).to_be_visible()
    bounds()
    page.locator("#close").tap()
    page.set_viewport_size(dict(width=1400, height=880))
    load([task("t" + str(i) + "_long_label_" + "a" * 34) for i in range(43)])
    assert page.locator(".wire").count() == 86
    shot("batch")
    page.locator(".agent").last.click()
    expect(page.locator("#detailTitle")).to_contain_text("t42_")
    page.locator("#close").click()
    chain = [task(f"n{i}", needs=[f"n{i - 1}"] if i else []) for i in range(12)]
    chain[-1]["needs"].append("n0")
    load(list(reversed(chain)))
    assert page.locator(".wire").count() == 14
    page.locator("[data-card=n11]").click()
    expect(page.locator("#related .neighbor")).to_have_count(2)
    page.locator("#close").click()
    load([task("single", "uncertain")])
    page.locator(".agent").click()
    page.locator("#retry").click()
    expect(page.locator("#retryText")).to_contain_text("可能已扣费")
    run["tasks"][0]["attempts"] += 1
    page.locator("#refresh").click()
    expect(page.locator("#retryPrompt")).to_be_hidden()
    next_summary = dict(summary, id="d" * 32, title="新运行", total=1)
    runs[next_summary["id"]] = dict(next_summary, controls=True, tasks=[task("final")])
    items.insert(0, next_summary)
    page.locator("#refresh").click()
    expect(page.locator("#runCount")).to_have_text("2")
    expect(page.locator("#title")).to_have_text(summary["title"])
    page.locator("#close").click()
    expect(page.locator("#title")).to_have_text("新运行")
    items.clear()
    page.locator("#refresh").click()
    expect(page.locator("#blank")).to_contain_text("暂无")
    assert not errors, errors
    report["checks"] = [
        "narrow",
        "wide",
        "graph",
        "cross-layer",
        "43-task",
        "list of replies",
        "timeline",
        "upstream",
        "retry invalidation",
        "follow lock",
        "follow resume",
        "empty state",
    ]
    b.close()
(out / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
print("passed", len(report["checks"]), "errors", len(errors))
