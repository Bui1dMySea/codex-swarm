"""Exercise the desktop canvas with space-consuming scrollbars and fractional zoom."""

import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

URL = os.environ.get("TAL_BOARD_TEST_URL", "http://127.0.0.1:8642/")
OUT = Path(
    os.environ.get(
        "TAL_BOARD_TEST_OUTPUT",
        Path(__file__).resolve().parents[2] / ".local/stability",
    )
)
OUT.mkdir(parents=True, exist_ok=True)
os.environ["TMPDIR"] = str(OUT)
RUN = dict(
    id="c" * 32,
    title="协作看板改造与交互审查",
    project="tal-swarm",
    total=2,
    created=1797933060,
)
TASKS = [
    dict(
        id=name,
        role=role,
        status="done",
        attempts=1,
        needs=[],
        task="检查图形稳定性",
        model="flash",
        answer="完成",
        started=RUN["created"],
        ended=RUN["created"] + 30,
    )
    for name, role in [("graph-layout", "quality"), ("review-safety", "spec")]
]
results = []
errors = []


def intercept(route):
    assert route.request.method == "GET"
    route.fulfill(
        json=[RUN]
        if route.request.url.endswith("/runs")
        else dict(RUN, tasks=TASKS, controls=True, active=False, paused=False)
    )


def sample(case, expect_fit=True):
    frames = page.evaluate("""async () => {
        const v=document.getElementById("viewport"),n=v.querySelector(".agent"),f=[];
        for(let i=0;i<24;i++){
            await new Promise(resolve=>requestAnimationFrame(resolve));
            const r=n.getBoundingClientRect();
            if(i>=4) f.push([v.clientWidth,v.clientHeight,v.scrollWidth,v.scrollHeight,r.left,r.top]);
        }
        return f;
    }""")
    changes = sum(a != b for a, b in zip(frames, frames[1:]))
    row = dict(
        case=case,
        changes=changes,
        steps=len(frames) - 1,
        first=frames[:2],
        fit=expect_fit,
    )
    results.append(row)
    print(case, changes, frames[:2] if changes else frames[0], flush=True)


with sync_playwright() as p:
    browser = p.chromium.launch(
        args=[
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--no-proxy-server",
            "--disable-features=OverlayScrollbar",
        ],
        ignore_default_args=["--hide-scrollbars"],
    )
    page = browser.new_page(
        viewport={"width": 1192, "height": 820}, device_scale_factor=2
    )
    page.add_init_script(
        "window.resizeErrors=0;addEventListener('error',e=>{if(e.message.includes('ResizeObserver')) window.resizeErrors++})"
    )
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/api/**", intercept)
    page.goto(URL)
    expect(page.locator(".agent")).to_have_count(2)
    expect(page.locator("#detail")).to_be_hidden()
    expect(page.locator("#fitSeries")).to_have_attribute("aria-pressed", "true")
    page.locator("#actual").click()
    expect(page.locator("#actual")).to_have_text("100%")
    sample("overview")
    page.locator(".agent").first.click()
    page.locator("#viewport").focus()
    for w, h, scale in [
        (1192, 820, 1.1),
        (1215, 885, 1.1),
        (1252, 933, 1.15),
        (1138, 854, 1),
        (1440, 920, 1.25),
        (1440, 920, 1),
    ]:
        page.set_viewport_size(dict(width=w, height=h))
        page.evaluate("z=>document.body.style.zoom=z", scale)
        sample(f"{w}x{h}@{scale}")
    page.locator("#expand").click()
    sample("collapsed")
    page.locator("#expand").click()
    page.locator("#widen").click()
    sample("wide-inspector")
    for _ in range(6):
        page.locator("#larger").click()
    sample("pan", False)
    assert page.evaluate(
        "document.querySelector('#viewport').scrollWidth>document.querySelector('#viewport').clientWidth"
    )
    page.locator("#actual").click()
    sample("reset")
    page.locator("#widen").click()
    page.locator("#close").click()
    sample("closed")
    resize_errors = page.evaluate("window.resizeErrors")
    browser.close()
report = dict(frames=results, errors=errors, resize_errors=resize_errors)
(OUT / "stability.json").write_text(json.dumps(report, indent=2))
assert not errors, errors
assert not any(r["changes"] for r in results), (
    "canvas dimensions or node positions oscillated after settling"
)
assert all(r["first"][0][:2] == r["first"][0][2:4] for r in results if r["fit"]), (
    "unnecessary scrollbars"
)
assert not resize_errors, resize_errors
print("stable", len(results), "cases")
