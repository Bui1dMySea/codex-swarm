"""Read-only browser regression for the three-batch window and review dock."""
import os
import time
from playwright.sync_api import sync_playwright, expect

url = os.environ.get("TAL_BOARD_TEST_URL", "http://127.0.0.1:8642/")
now = time.time()
errors, fetched = [], []


def batch(i, scope="demo", age=0):
    tasks = [
        dict(
            id=f"unit{n}",
            role="quality",
            model="flash",
            status="done",
            needs=[],
            task=f"核对第 {i} 批的单元 {n}，不读其他批次。",
            answer=f"批次 {i} 独立复核完成。" * 100,
            attempts=1,
            started=now - 80,
            ended=now - 79,
        )
        for n in range(2)
    ]
    return dict(
        id=f"{i:032x}",
        title="DEMO " + ("同题复核" if i % 2 else "验证｜跨期评测") + f" {i}",
        project="演示",
        created=now - age + i,
        scope=scope,
        controls=True,
        active=False,
        paused=False,
        total=len(tasks),
        tasks=tasks,
    )


runs = [batch(11, "other")] + [batch(i) for i in range(10, 0, -1)] + [batch(0, age=100000)]


def intercept(route):
    assert route.request.method == "GET"
    key = route.request.url.split("/")[-1]
    if key == "runs":
        route.fulfill(json=[{k: v for k, v in r.items() if k != "tasks"} for r in runs])
    else:
        fetched.append(int(key, 16))
        route.fulfill(json=next(r for r in runs if r["id"] == key))


with sync_playwright() as api:
    browser = api.chromium.launch(
        args=["--no-sandbox", "--no-proxy-server", "--disable-dev-shm-usage"],
        ignore_default_args=["--hide-scrollbars"],
    )
    page = browser.new_page(viewport=dict(width=1440, height=900), reduced_motion="reduce")
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/api/**", intercept)
    page.set_default_timeout(4500)
    loc = page.locator
    page.goto(url + "#run=" + runs[1]["id"])

    def visible(start):
        expect(loc(".batch-field")).to_have_count(3)
        expect(loc(".batch-note")).to_have_count(0)
        expect(loc("#windowRange")).to_have_text(f"{start} – {start+2} / 10 批")
        assert loc(".batch-field").evaluate_all(
            "nodes=>nodes.map(n=>parseInt(n.dataset.batch,16))"
        ) == list(range(start, start + 3))
        assert page.evaluate("()=>records.size<=7")
        assert not errors, errors

    visible(8)
    page.wait_for_function("()=>records.size>=5")
    expect(loc("#taskList")).to_be_visible()
    expect(loc("#changesTab")).to_be_disabled()
    loc("#railClose").click()
    expect(loc("#dock")).to_be_hidden()
    assert set(fetched) == {6, 7, 8, 9, 10}, fetched
    expect(loc("#sequence")).to_contain_text("第 10 / 10 批")
    original = page.url
    page.evaluate("""()=>{window.maxBatches=0;
      new MutationObserver(()=>{maxBatches=Math.max(maxBatches,
        document.querySelectorAll(".batch-field").length)})
      .observe(document.getElementById("cards"),{childList:true})}""")
    area = loc("#viewport").bounding_box()
    x, y = area["x"] + 160, area["y"] + 85
    def camera_state():
        page.evaluate("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r())))")
        return page.evaluate("[camera.x,camera.y,zoom]")

    expect(loc("#fitSeries")).to_have_attribute("aria-pressed", "true")
    assert page.evaluate("zoom===map.fitZoom")
    # Keep the existing pixel-distance checks at their original manual scale.
    page.evaluate("()=>{scale(.5);place()}")
    expect(loc("#fitSeries")).to_have_attribute("aria-pressed", "false")
    # The outer batches fade with drag distance on either side of the swap.
    rear = loc('.batch-field[data-batch="' + runs[1]["id"] + '"]')
    incoming = loc('.batch-field[data-batch="' + runs[4]["id"] + '"]')
    def opacity(band):
        camera_state()
        return float(band.evaluate("el=>getComputedStyle(el).opacity"))

    assert opacity(rear) == 1
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 48, y)
    assert opacity(rear) == 1
    # A wide viewport keeps an outer batch readable well past the old midpoint.
    page.mouse.move(x + 180, y, steps=4)
    assert opacity(rear) == 1
    page.mouse.move(x + 264, y, steps=4)
    rear_mid = opacity(rear)
    page.mouse.move(x + 326, y, steps=4)
    assert 0 < opacity(rear) < rear_mid < 1
    page.mouse.move(x + 380, y, steps=4)
    assert opacity(incoming) == 1
    visible(7)
    expect(rear).to_have_count(0)
    page.mouse.move(x + 95, y, steps=4)
    incoming_mid = opacity(incoming)
    page.mouse.move(x + 30, y, steps=4)
    assert 0 < opacity(incoming) < incoming_mid < 1
    page.mouse.move(x, y, steps=8)
    page.mouse.up()
    assert opacity(rear) == 1
    visible(8)

    # Moving an agent must drag the canvas. Crossing an edge must not replace
    # that agent, blink a loading state, lose displacement or inspect the node.
    agent = loc(".batch-field").nth(1).locator("[data-peer-task=unit0]")
    box = agent.bounding_box()
    sx, sy = box["x"] + box["width"]/2, box["y"] + box["height"]/2
    agent.evaluate("el=>window.heldNode=el")
    page.mouse.move(sx, sy)
    page.mouse.down()
    for dx, start_at in [(215,8), (380,7), (160,7), (0,8)]:
        page.mouse.move(sx + dx, sy, steps=5)
        assert camera_state()[2] == 0.5
        if dx==215:
            page.evaluate("refresh()")
            assert page.evaluate("drag.refreshAfter")
        visible(start_at)
        assert page.evaluate("heldNode.isConnected")
        left = page.evaluate("heldNode.getBoundingClientRect().left")
        assert abs(left - box["x"] - dx) < 1, (left,box,dx)
        assert not loc(".batch-field[aria-busy=true]").count()
    page.mouse.up()
    page.wait_for_timeout(90)
    expect(loc("#dock")).to_be_hidden()
    assert page.url == original
    assert all(fetched.count(i) == 1 for i in range(6, 10)), fetched
    # A header must track lateral motion instead of sticking to the viewport.
    header = loc(".batch-mark").nth(1)
    center = header.bounding_box()
    hx, hy = center["x"] + center["width"]/2, center["y"] + 22
    page.mouse.move(hx, hy)
    page.mouse.down()
    page.mouse.move(hx + 106, hy, steps=5)
    camera_state()
    assert abs(header.bounding_box()["x"] - center["x"] - 106) < 1
    page.mouse.move(hx, hy, steps=4)
    page.mouse.up()
    assert page.url == original
    page.set_viewport_size(dict(width=1200, height=810))
    assert camera_state()[2] == 0.5
    loc("#earlier").click()
    visible(7)
    assert camera_state()[2] == 0.5
    loc("#later").click()
    visible(8)
    loc("#fitSeries").click()
    fitted = camera_state()[2]
    assert fitted != 0.5
    page.set_viewport_size(dict(width=1440, height=900))
    assert camera_state()[2] != fitted
    assert page.evaluate("zoom===map.fitZoom")
    loc("#fitSeries").click()
    # Stop partway through a batch at fit zoom, then cross a window edge.
    start = camera_state()
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 125, y, steps=5)
    held = camera_state()
    page.mouse.up()
    page.wait_for_timeout(340)
    assert abs((start[0] - held[0]) * held[2] - 125) < 1
    assert camera_state() == held
    expect(loc("#fitSeries")).to_have_attribute("aria-pressed", "true")
    loc("#fitSeries").click()
    assert camera_state() == start
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 490, y, steps=12)
    cross = camera_state()
    page.mouse.up()
    visible(7)
    page.wait_for_timeout(260)
    assert camera_state() == cross
    expect(loc("#fitSeries")).to_have_attribute("aria-pressed", "true")
    for i in range(6, 0, -1):
        loc("#earlier").click()
        visible(i)
    assert page.url == original
    loc("#viewport").focus()
    page.keyboard.press("ArrowRight")
    visible(2)
    page.mouse.move(x, y)
    wheel_start = camera_state()
    page.mouse.wheel(540, 0)
    visible(3)
    page.wait_for_timeout(330)
    wheel_end = camera_state()
    expect(loc("#fitSeries")).to_have_attribute("aria-pressed", "true")
    assert abs((wheel_end[0] - wheel_start[0]) * wheel_end[2] - 540) < 1
    loc("#locate").click()
    expect(loc("#windowRange")).to_contain_text("8 – 10")
    loc("#fitSeries").click()
    visible(8)
    page.mouse.move(area["width"] / 2, y + 48)
    before = page.evaluate("zoom")
    page.mouse.wheel(0, -140)
    page.wait_for_function("z=>zoom>z", arg=before)
    expect(loc("#fitSeries")).to_have_attribute("aria-pressed", "false")
    page.wait_for_timeout(280)
    state = page.evaluate("[camera.x,camera.y,zoom]")
    loc("#refresh").click()
    page.wait_for_timeout(320)
    assert camera_state() == state
    loc(".batch-mark").nth(1).click()
    expect(loc("#batchDetails")).to_be_visible()
    expect(loc("#batchDetails button")).to_have_text(["取消", "进入详情"])
    assert loc("#batchDetails button").evaluate_all(
        "buttons=>buttons.every(b=>b.innerText.trim()&&b.offsetHeight>=32&&b.offsetWidth>=60)"
    )
    expect(loc("#sequence")).to_contain_text("第 10 / 10 批")
    loc("#batchDetails").get_by_role("button", name="取消").click()
    expect(loc("#batchDetails")).to_be_hidden()
    for batch_number in (9, 8, 10, 10):
        loc(".batch-mark").nth(batch_number - 8).click()
        loc("#batchDetails").get_by_role("button", name="进入详情").click()
        expect(loc("#detail")).to_be_hidden()
        expect(loc(".batch-field")).to_have_count(1)
        assert loc(".batch-field").get_attribute("data-batch") == f"{batch_number:032x}"
        expect(loc("#actual")).to_have_text("100%")
        loc("#sequence").get_by_role("button", name="返回系列").click()
        visible(8)
        expect(loc("#sequence")).to_contain_text("第 10 / 10 批")
        assert camera_state() == state
    loc("#fitSeries").click()
    target = loc(".batch-field").nth(1).locator("[data-peer-task=unit0]")
    target.hover()
    expect(loc("#peek")).to_contain_text("批次 9 独立复核完成")
    expect(loc("#dock")).to_be_hidden()
    loc("#viewport").focus()
    target.click()
    expect(loc("#detail")).to_be_visible()
    expect(loc("#title")).to_contain_text("同题复核 9")
    expect(loc("#detailContent")).to_contain_text("第 9 批")
    expect(loc("#reviewTab")).to_have_attribute("aria-selected", "true")
    expect(loc("#changesTab")).to_be_disabled()
    expect(loc("#peek")).to_be_hidden()
    page.keyboard.press("Escape")
    for mode, selector in [("graph", ".time-row"), ("list", ".card"), ("kanban", ".card")]:
        loc("#" + mode).click()
        loc(selector).first.hover()
        expect(loc("#peek")).to_contain_text("核对第 9 批")
        expect(loc("#detail")).to_be_hidden()
    assert page.evaluate("maxBatches") == 3
    assert set(fetched) == set(range(1, 11))

    loc("#graph").click()
    loc("#actual").click()
    expect(loc("#actual")).to_have_text("100%")

    def choose_history(number):
        loc("#recent").click()
        loc(f'#history button[title$="{number:032x}"]').click()

    # Pick a nearby batch from history, a distant one and an unrelated run.
    page.wait_for_function("id=>records.has(id)", arg=f"{10:032x}")
    choose_history(10)
    expect(loc("#sequence")).to_contain_text("第 10 / 10 批")
    expect(loc("#actual")).to_have_text("100%")
    assert not page.evaluate("id=>records.has(id)", arg=f"{1:032x}")
    choose_history(1)
    expect(loc("#sequence")).to_contain_text("第 1 / 10 批")
    expect(loc("#actual")).to_have_text("100%")
    choose_history(11)
    expect(loc("#title")).to_have_text("DEMO 同题复核 11")
    expect(loc("#fitSeries")).to_have_attribute("aria-pressed", "true")

    # Two dependencies split this crowded layer into non-interchangeable tasks.
    dense = batch(12)
    names = [f"paired_inference_{i}" for i in range(8)]
    dense["tasks"] = [
        dict(dense["tasks"][0], id=name) for name in names
    ] + [
        dict(dense["tasks"][0], id="matching_review", needs=names[:4]),
        dict(dense["tasks"][0], id="stability_review", needs=names[4:]),
    ]
    dense["total"] = len(dense["tasks"])
    runs.insert(0, dense)
    page.set_viewport_size(dict(width=1024, height=900))
    page.goto(url + "#run=" + dense["id"])
    expect(loc("#fitSeries")).to_have_attribute("aria-pressed", "true")
    expect(loc("#cards [data-card]")).to_have_count(10)
    assert page.evaluate("""()=>{
      const v=document.getElementById("viewport").getBoundingClientRect();
      return [...document.querySelectorAll("#cards [data-card]")].every(n=>{
        const caption=n.querySelector(".caption"),r=n.getBoundingClientRect();
        const label=n.querySelector(".task-name")||caption.querySelector("b");
        const c=caption.getBoundingClientRect();
        return r.top>=v.top+58&&c.bottom<=v.bottom&&r.left>=v.left&&r.right<=v.right&&
          label.scrollWidth<=label.clientWidth+1&&label.scrollHeight<=label.clientHeight+1;
      });
    }""")
    last_task = loc(f'#cards [data-card="{names[-1]}"]')
    last_task.click()
    expect(loc("#detailTitle .task-id")).to_have_text(names[-1])
    page.keyboard.press("Escape")
    expect(loc("#detail")).to_be_hidden()
    expect(loc(f'#cards [data-card="{names[-1]}"].recent-task')).to_be_visible()
    expect(loc("#fitSeries")).to_have_attribute("aria-pressed", "true")

    assert not errors, errors
    print("10 batches, max 3 visible, private scope, expiry, free pan, trackpad, keys, zoom, batch selection, hover OK")
    browser.close()
