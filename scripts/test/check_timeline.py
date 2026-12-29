"""Read-only browser acceptance on DEMO batch 11 (19 members, merged intervals)."""

from io import BytesIO
import os
from pathlib import Path
import sys

from PIL import Image
from playwright.sync_api import expect, sync_playwright

target = sys.argv[1]
out = Path(os.environ["TAL_BOARD_TEST_OUTPUT"])
url = os.environ.get("TAL_BOARD_TEST_URL", "http://127.0.0.1:8642/")
errors = []
with sync_playwright() as app:
    browser = app.chromium.launch(
        args=["--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"]
    )
    page = browser.new_page(viewport={"width": 1546, "height": 985})
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("request", lambda r: errors.append(r.method) if r.method != "GET" else None)
    page.goto(url + "#run=" + target)
    loc = page.locator
    row = loc('[data-time="objective"]')
    bar = row.locator(".bar").first
    expect(bar).to_be_attached(timeout=15000)

    def height():
        return loc("#timeline").evaluate("e => e.clientHeight")

    initial = height()
    assert initial >= 300, initial
    assert bar.bounding_box()["height"] >= 12
    grip = loc("#timeGrip")
    grip.hover()
    rect = grip.bounding_box()
    page.mouse.down()
    page.mouse.move(rect["x"] + 125, rect["y"] - 62, steps=6)
    page.mouse.up()
    assert height() >= initial + 60
    assert loc("#viewport").bounding_box()["height"] >= 200
    saved = height()
    page.reload()
    expect(bar).to_be_attached(timeout=15000)
    assert height() == saved
    grip.press("ArrowDown")
    assert height() < saved
    grip.dblclick()
    assert height() == initial
    grip.hover()
    page.mouse.down()
    top = loc(".workspace").bounding_box()["y"]
    page.mouse.move(240, top + 132, steps=10)
    expect(loc("#viewport")).to_be_visible()
    assert abs(grip.bounding_box()["y"] + 8 - (top + 132)) < 3
    page.mouse.move(240, top + 5, steps=4)
    page.mouse.up()
    expect(loc("#viewport")).to_be_hidden()
    expect(loc("#activityOnly")).to_have_text("返回协作图")
    expect(loc(".time-row.important")).to_have_count(3)
    assert height() > 750 and all(loc(".tl-badge").all_text_contents())
    outdoors = Image.open(BytesIO(page.screenshot())).convert("RGB")
    outdoors.thumbnail((1280, 1280))
    outdoors.save(out / "activity.jpg", quality=85, optimize=True)
    loc("#activityOnly").click()
    expect(loc("#viewport")).to_be_visible()
    assert height() == initial
    grip.press("End")
    expect(loc("#viewport")).to_be_hidden()
    page.keyboard.press("Escape")
    expect(loc("#viewport")).to_be_visible()

    row.evaluate("n => n.scrollIntoView({block:'center'})")
    row.locator(".tlname").hover()
    peek = loc("#peek")
    expect(peek).to_contain_text("发给")
    rect = bar.bounding_box()
    # The first activity block contains messages to different people.
    for fraction, recipient in [(0.1, "sampler"), (0.45, "loss")]:
        page.mouse.move(rect["x"] + rect["width"] * fraction, rect["y"] + 6)
        expect(peek).to_contain_text("发给 " + recipient)
        assert len(peek.locator(".peek-mail").inner_text()) > 15
        assert peek.bounding_box()["y"] + peek.bounding_box()["height"] < rect["y"]
    page.evaluate("() => {timeline();drawStage()}")
    expect(peek).to_be_visible()
    expect(peek).to_contain_text("发给 loss")
    page.wait_for_function(
        """() => {
        const c=document.querySelector('#timeLights');
        if (c.width<200 || c.height<100) return false;
        const pixels=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
        return pixels.some((p,i)=>i%4===3 && p>60);
    }""",
        timeout=4000,
    )
    assert page.evaluate("""async () => {
        const c=document.querySelector('#timeLights'), before=c.toDataURL();
        await new Promise(resolve=>setTimeout(resolve,350));
        return c.toDataURL()!==before;
    }""")
    image = Image.open(BytesIO(page.screenshot())).convert("RGB")
    image.thumbnail((1280, 1280))
    image.save(out / "timeline.jpg", quality=86, optimize=True)
    assert (out / "timeline.jpg").stat().st_size <= 200 * 1024
    page.mouse.wheel(0, 180)
    expect(peek).to_be_hidden()
    loc("#motion").click()
    expect(loc("#timeLights")).to_be_hidden()
    loc("#motion").click()
    expect(loc("#timeLights")).to_be_visible()
    page.emulate_media(reduced_motion="reduce")
    expect(loc("#timeLights")).to_be_hidden()
    page.emulate_media(reduced_motion="no-preference")
    loc("#expand").click()
    expect(grip).to_be_hidden()
    expect(loc("#timeLights")).to_be_hidden()
    loc("#expand").click()
    expect(grip).to_be_visible()
    assert height() == initial
    assert not errors, errors
    # A single short row must resize even when there is no scrollbar.
    page.evaluate("""() => {
      refresh=async()=>{}; generation++;
      const run=structuredClone(data);
      run.tasks=run.tasks.slice(0,1);run.total=1;delete run.team;
      run.tasks[0].needs=[];show(run);
    }""")
    expect(loc(".time-row")).to_have_count(1)
    grip.dblclick()
    rect = grip.bounding_box()
    start = rect["y"] + rect["height"] / 2
    page.mouse.move(210, start)
    page.mouse.down()
    for dy in (10, 60, 120, 75):
        page.mouse.move(210, start - dy, steps=4)
        expect(loc("#viewport")).to_be_visible()
        assert abs(grip.bounding_box()["y"] - rect["y"] + dy) < 2
    page.mouse.up()
    page.wait_for_timeout(120)
    assert abs(grip.bounding_box()["y"] - rect["y"] + 75) < 2
    print("Timeline OK", initial, saved, image.size, out / "timeline.jpg")
    browser.close()
