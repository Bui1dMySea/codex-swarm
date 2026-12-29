"""Desktop focus and motion. All tasks are browser fixtures and never sent to TAL."""

import json
import os
import time
from io import BytesIO
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright, expect

URL = os.environ.get("TAL_BOARD_TEST_URL", "http://127.0.0.1:8642/")
out = Path(os.environ["TAL_BOARD_TEST_OUTPUT"])
out.mkdir(exist_ok=True, parents=True)
os.environ["TMPDIR"] = str(out)
summary = dict(
    id="a" * 32,
    title="检索链路回归与边界复核",
    project="演示 · example_project",
    total=4,
    created=time.time() - 26,
)


def task(id, role, status, needs=()):
    return dict(
        id=id,
        role=role,
        needs=needs,
        model="flash",
        task="核对检索结果的顺序，检查空结果和重复项。" * 16,
        answer="核对完成，未发现顺序异常。\n" * 40 if status == "done" else "",
        started=summary["created"] if status != "pending" else None,
        ended=summary["created"] + 16 if status == "done" else None,
        attempts=1,
        status=status,
    )


tasks = [
    task("ranking", "patch", "done"),
    task("coverage", "quality", "running"),
    task("edge", "spec", "running"),
    task("verify", "synthesize", "pending", ["ranking", "coverage", "edge"]),
]
run = dict(summary, tasks=tasks, active=True, paused=False, controls=True)
errors = []


def intercept(route):
    assert route.request.method == "GET"
    route.fulfill(json=[summary] if route.request.url.endswith("/runs") else run)


def shot(name):
    img = Image.open(BytesIO(page.screenshot())).convert("RGB")
    img.thumbnail((1280, 1280))
    file = out / (name + ".jpg")
    img.save(file, quality=89, optimize=True)
    assert file.stat().st_size < 204800


def sample():
    return page.evaluate("""async()=>{
       const el=document.querySelector('#particles'), c=el.getContext('2d'), node=document.querySelector('.agent');
       const changes=new Set(),positions=new Set();
       for(let i=0;i<5;i++){
          await new Promise(r=>setTimeout(r,90));
          const a=c.getImageData(0,0,el.width,el.height).data;
          let hash=0;
          for(let j=3;j<a.length;j+=76)hash=(hash*31+a[j])|0;
          changes.add(hash);
          const rect=node.getBoundingClientRect();positions.add([rect.left,rect.top].join(','));
       }
       return [changes.size,positions.size];
    }""")


with sync_playwright() as p:
    b = p.chromium.launch(
        args=["--no-sandbox", "--no-proxy-server", "--disable-dev-shm-usage"],
        ignore_default_args=["--hide-scrollbars"],
    )
    page = b.new_page(
        viewport=dict(width=1440, height=900), reduced_motion="no-preference"
    )
    page.set_default_timeout(4500)
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.route("**/api/**", intercept)
    page.goto(URL)
    page.wait_for_selector(".agent")
    expect(page.locator("#detail")).to_be_hidden()
    expect(page.locator(".node.primary")).to_have_count(2)
    expect(page.locator(".wire.flowing")).to_have_count(2)
    page.wait_for_timeout(700)
    # Motion slows down without changing the refresh rate or pointer response.
    durations = page.evaluate("""() => {
        const bar = document.querySelector('.bar.active');
        const node = document.querySelector('.agent[data-status=running]');
        const wasSpot = node.classList.contains('spot');
        node.classList.add('spot');
        const pulse = getComputedStyle(node.querySelector('.orbit'), '::before').animationDuration;
        node.classList.toggle('spot',wasSpot);
        return [getComputedStyle(bar).animationDuration,pulse];
    }""")
    assert durations == ["2.25s", "3.5s"], durations
    shot("working")
    assert page.evaluate(
        """()=>{const v=document.querySelector("#viewport");return v.scrollHeight<=v.clientHeight+1}"""
    )
    moving = sample()
    assert moving[0] > 1 and moving[1] == 1, moving
    page.locator("[data-card=ranking]").hover()
    expect(page.locator(".agent.traced")).to_have_count(1)
    expect(page.locator(".agent.muted")).to_have_count(2)
    expect(page.locator("#detail")).to_be_hidden()
    page.locator("[data-card=ranking]").click()
    expect(page.locator("#detail")).to_be_visible()
    expect(page.locator(".reply-more")).to_have_attribute("aria-expanded", "false")
    assert page.locator(".response").bounding_box()["height"] < 165
    shot("compact")
    page.locator(".reply-more").click()
    expect(page.locator(".reply-more")).to_have_attribute("aria-expanded", "true")
    assert page.locator(".response").text_content() == tasks[0]["answer"]
    page.keyboard.press("Escape")
    page.locator("#title").hover()
    tasks[2].update(status="failed", error="TimeoutError", ended=time.time())
    page.locator("#refresh").click()
    expect(page.locator(".node.primary")).to_have_count(1)
    expect(page.locator(".node.primary")).to_have_attribute("data-card", "edge")
    expect(page.locator(".wire.flowing")).to_have_count(1)
    page.locator("#motion").click()
    page.wait_for_timeout(260)
    stopped = sample()
    assert stopped == [1, 1], stopped
    page.locator("#motion").click()
    page.emulate_media(reduced_motion="reduce")
    page.wait_for_timeout(300)
    reduced = sample()
    assert reduced == [1, 1], reduced
    page.emulate_media(reduced_motion="no-preference")
    page.locator("#list").click()
    expect(page.locator("#particles")).to_be_hidden()
    page.locator("#graph").click()
    page.locator(".inbox").click()
    expect(page.locator(".answer[open]")).to_have_count(0)
    page.keyboard.press("Escape")
    for t in tasks:
        t.update(status="done", ended=time.time(), answer="已完成。")
    run.update(active=False)
    page.locator("#refresh").click()
    expect(page.locator(".inbox.primary")).to_be_visible()
    expect(page.locator(".wire.flowing")).to_have_count(0)
    page.wait_for_timeout(1500)
    assert not errors, errors
    print(
        json.dumps(dict(moving=moving, paused=stopped, reduced=reduced, errors=errors))
    )
    b.close()
