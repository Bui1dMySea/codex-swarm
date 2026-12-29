"""Desktop gestures across stage and round boundaries, using only browser fixtures."""

import json
import os
import time
from io import BytesIO
from pathlib import Path

from PIL import Image
from playwright.sync_api import expect, sync_playwright

out = Path(
    os.getenv(
        "TAL_BOARD_TEST_OUTPUT",
        Path(__file__).resolve().parents[2] / ".local/round-pan",
    )
)
out.mkdir(exist_ok=True, parents=True)
os.environ["TMPDIR"] = str(out)
url = os.getenv("TAL_BOARD_TEST_URL", "http://127.0.0.1:8642/")
now = time.time()
errors = []
reads = []


def stage(index, count=7):
    start = now - 1000 + index * 100
    tasks = [
        dict(
            id=name,
            role=role,
            model="flash",
            status="done",
            needs=[],
            started=start,
            ended=start + 75,
            attempts=1,
            task="独立验证",
            answer="已完成",
            events=[],
        )
        for name, role in [("design", "propose"), ("review", "critique")]
    ]
    mail = []
    for i in range(count):
        at = start + i * 10
        if i:
            msg = dict(
                sender="astra",
                to="review",
                id=f"astra:review{i}",
                text=f"复算第 {i + 1} 轮",
                at=at,
            )
            mail.append(msg)
            tasks[1]["events"].append(dict(msg, tool="receive"))
        for t in tasks:
            t["events"].append(
                dict(
                    tool="finish",
                    ok=True,
                    ended=at + 7,
                    at=at + 7,
                    summary=f"第 {i + 1} 轮结果",
                )
            )
    team = dict(
        goal="验证拖动",
        acceptance="窗口位置稳定",
        mail=mail,
        messages=len(mail),
        state="submitted",
        ready=[],
        decisions=[],
        decision_count=0,
        calls=count * 2,
        seconds=43200,
        elapsed_seconds=77,
        remaining_seconds=43123,
    )
    return dict(
        id=f"{index:032x}",
        series="协作流程演示",
        title=f"协作流程演示｜阶段 {index}",
        scope="demo",
        project="交互测试",
        created=start,
        controls=True,
        active=False,
        paused=False,
        total=len(tasks),
        tasks=tasks,
        team=team,
    )


runs = [stage(i) for i in range(5, 0, -1)]


def intercept(route):
    assert route.request.method == "GET"
    key = route.request.url.rsplit("/", 1)[-1]
    if key == "runs":
        route.fulfill(
            json=[
                {k: v for k, v in r.items() if k not in ("team", "tasks")} for r in runs
            ]
        )
    else:
        reads.append(key)
        route.fulfill(json=next(r for r in runs if r["id"] == key))


def snap(name):
    im = Image.open(BytesIO(page.screenshot())).convert("RGB")
    im.thumbnail((1280, 1280))
    dest = out / (name + ".jpg")
    im.save(dest, quality=84, optimize=True)
    assert dest.stat().st_size < 204800


with sync_playwright() as api:
    browser = api.chromium.launch(
        args=["--no-sandbox", "--no-proxy-server", "--disable-dev-shm-usage"]
    )
    page = browser.new_page(
        viewport=dict(width=1480, height=940), reduced_motion="no-preference"
    )
    page.set_default_timeout(6000)
    page.on("pageerror", lambda err: errors.append(err.stack or str(err)))

    def report_warning(msg):
        if msg.type == "warning" and (
            "failed" in msg.text or "Batch unavailable" in msg.text
        ):
            errors.append(msg.text)

    page.on("console", report_warning)
    page.route("**/api/**", intercept)
    page.goto(url + "#run=" + runs[0]["id"])
    # These drag distances are calibrated to the full-width 1480 px canvas.
    page.locator("#railClose").click()
    page.wait_for_function(
        "()=>typeof records!=='undefined'&&records.size===5&&!loading.size"
    )
    page.wait_for_timeout(300)
    key = runs[0]["id"]
    stage_selector = f'.batch-field[data-batch="{key}"]'

    def state():
        page.evaluate(
            "new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))"
        )
        return page.evaluate("""() => ({
          x:camera.x,y:camera.y,z:zoom,active:data.id,
          frames:map.traffic.map(t=>t.round.index+1),
          alpha:map.traffic.map(t=>t.round.opacity),
          max:Math.max(...Array.from(document.querySelectorAll('.batch-field'),n=>n.querySelectorAll('.round-frame').length)),
          stages:map.segments.map(s=>s.index+1),
          busy:!!document.querySelector('[aria-busy=true]'),
          held:!!window.held?.isConnected
        })""")

    expect(page.locator("#fitSeries")).to_have_attribute("aria-pressed", "true")
    assert page.evaluate("zoom===map.fitZoom")
    # The fixed drag distances below exercise manual zoom as well as auto fit.
    page.evaluate("()=>{scale(.5);place()}")
    initial = state()
    assert initial["frames"] == [5, 6, 7] and initial["alpha"] == [1, 1, 1], initial
    assert initial["z"] == 0.5
    expect(page.locator("#windowRange")).to_have_text("第 5 批 · 5 – 7 / 7 轮")
    expect(page.locator("#windowNav button:visible")).to_have_count(0)
    snap("last-three")
    page.evaluate("window.held=map.traffic[1].members[0].node")
    b = (
        page.locator(stage_selector + " .round-band")
        .nth(1)
        .locator(".agent")
        .first.bounding_box()
    )
    x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    for delta, start in [(108, 5), (347, 5), (445, 4), (85, 4), (0, 5), (440, 4)]:
        page.mouse.move(x + delta, y, steps=4)
        s = state()
        assert s["frames"] == list(range(start, start + 3)), s
        assert s["held"] and not s["busy"] and s["max"] <= 3, s
        assert s["active"] == key and s["z"] == 0.5
        assert abs((initial["x"] - s["x"]) * s["z"] - delta) < 1, s
        if delta == 108:
            assert s["alpha"][-1] == 1, s
        if delta in (347, 85):
            assert 0 < s["alpha"][-1 if start == 5 else 0] < 1, s
    page.mouse.up()
    expect(page.locator("#detail")).to_be_hidden()
    frozen = state()
    page.evaluate("refresh()")
    page.wait_for_timeout(400)
    assert frozen == state(), (frozen, state())
    page.mouse.move(650, y)
    page.mouse.wheel(-840, 0)
    page.wait_for_timeout(200)
    middle = state()
    expect(page.locator("#windowRange")).to_have_text("第 5 批 · 2 – 4 / 7 轮")
    assert (
        middle["frames"] == [2, 3, 4] and abs(middle["x"] - frozen["x"] + 1680) < 1
    ), middle
    page.locator(stage_selector + ' .owner-node[data-round="3"]').click()
    expect(page.locator("#detailTitle")).to_contain_text("第 3 轮")
    expect(page.locator("#detailContent")).to_contain_text("复算第 4 轮")
    page.locator("#close").click()
    assert state()["x"] == middle["x"]
    page.mouse.move(650, y)
    page.mouse.wheel(-1010, 0)
    page.wait_for_timeout(260)
    seam = state()
    assert seam["active"] == key and seam["z"] == 0.5 and seam["frames"] == [1, 2, 3], (
        seam
    )
    snap("stage-boundary")
    for _ in range(9):
        page.mouse.wheel(-820, 0)
        page.wait_for_timeout(100)
        s = state()
        assert len(s["stages"]) == 3 and s["max"] <= 3 and s["active"] == key, s
    assert s["stages"][0] < 3, s
    page.locator("#locate").click()
    expect(
        page.locator(stage_selector + ' .owner-node[data-round="7"]')
    ).to_be_visible()
    # A long team next to short runs must stay mounted until we drag past it.
    runs[:] = [stage(5, 14)] + [stage(i, 1) for i in range(4, 0, -1)]
    page.reload()
    page.locator("#railClose").click()
    page.wait_for_function(
        "()=>records.size===5&&!loading.size&&map?.rounds.length===14"
    )
    page.wait_for_timeout(300)
    page.mouse.move(650, y)
    to_first = page.evaluate("()=>(camera.slots[4].start+600-camera.x)*zoom")
    page.mouse.wheel(to_first, 0)
    page.wait_for_timeout(280)
    assert page.evaluate("""()=>map.segments.some(s=>s.active&&!s.band.hidden
        &&s.firstRound===0&&s.opacity===1&&s.band.querySelector('.round-frame'))"""), (
        state()
    )
    page.locator("#fitSeries").click()
    expect(page.locator("#windowRange")).to_have_text("第 5 批 · 1 – 3 / 14 轮")
    assert state()["frames"] == [1, 2, 3]
    fitted = page.evaluate("()=>[camera.x,map.spacing]")
    page.mouse.move(650, y)
    page.mouse.wheel(370, 0)
    page.wait_for_timeout(250)
    expect(page.locator("#fitSeries")).to_have_attribute("aria-pressed", "true")
    assert page.evaluate("zoom===map.fitZoom")
    assert abs((state()["x"] - fitted[0]) * fitted[1] - 370) < 1
    assert not errors, errors
    print(
        json.dumps(
            dict(
                gestures=True,
                stage_count=5,
                rounds_per_stage=7,
                mixed_stage_lengths=[1, 1, 1, 1, 14],
                refresh_stable=True,
                errors=errors,
                reads=len(reads),
                initial=initial,
                edge=seam,
            )
        )
    )
    browser.close()
