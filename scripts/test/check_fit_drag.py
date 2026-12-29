"""Read-only regression for dragging from a long team into its short successor."""

from io import BytesIO
import os
from pathlib import Path
import sys

from PIL import Image
from playwright.sync_api import expect, sync_playwright

target = sys.argv[1]
out = Path(os.environ["TAL_BOARD_TEST_OUTPUT"])
url = os.getenv("TAL_BOARD_TEST_URL", "http://127.0.0.1:8642/")
errors = []

with sync_playwright() as app:
    browser = app.chromium.launch(
        args=["--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"]
    )
    page = browser.new_page(viewport={"width": 1920, "height": 985})
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "request",
        lambda req: errors.append(req.method) if req.method != "GET" else None,
    )
    loc = page.locator
    page.set_default_timeout(8500)

    def as_of_target(route):
        response = route.fetch()
        runs = response.json()
        end = next(r["created"] for r in runs if r["id"] == target)
        route.fulfill(response=response, json=[r for r in runs if r["created"] <= end])

    def state():
        page.evaluate(
            "new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r())))"
        )
        return page.evaluate("""()=>{
            const v=$("viewport").getBoundingClientRect();
            const band=[...document.querySelectorAll(".team-map:not([hidden]) .round-frame")];
            const bounds=band.map(n=>n.getBoundingClientRect()).filter(r=>r.right>=v.left&&r.left<=v.right);
            return {x:camera.x,y:camera.y,z:zoom,spacing:map.spacing,fit:map.fitZoom,
                h:v.height,frames:bounds.length,overflow:Math.max(0,...bounds.flatMap(r=>[v.top+axisInset()-r.top,r.bottom-v.bottom]))};
        }""")

    def shot(name):
        img = Image.open(BytesIO(page.screenshot())).convert("RGB")
        img.thumbnail((1280, 1280))
        path = out / (name + ".jpg")
        img.save(path, quality=85, optimize=True)
        assert path.stat().st_size <= 204800

    page.route("**/api/runs", as_of_target)
    page.goto(url + "#run=" + target)
    page.wait_for_function(
        "()=>map?.segments?.every(s=>s.run)&&map.segments.some(s=>s.model?.rounds?.length===5)"
    )
    expect(loc("#fitSeries")).to_have_attribute("aria-pressed", "true")
    before = state()
    assert before["z"] == before["fit"] and before["frames"] >= 1, before
    shot("fit-default")
    v = loc("#viewport").bounding_box()
    x, y = v["x"] + v["width"] * 0.25, v["y"] + v["height"] * 0.42

    def drag(px):
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + px, y + 12, steps=8)
        during = state()
        page.mouse.up()
        page.wait_for_timeout(240)
        assert state() == during
        expect(loc("#fitSeries")).to_have_attribute("aria-pressed", "true")
        return during

    dragged = drag(280)
    assert abs((before["x"] - dragged["x"]) * before["spacing"] - 280) < 1, (
        before,
        dragged,
    )
    loc("#fitSeries").click()
    explicit = state()
    held = drag(111)
    shot("fit-dragged")
    assert abs((explicit["x"] - held["x"]) * explicit["spacing"] - 111) < 1, (
        explicit,
        held,
    )
    assert held["y"] == 0 and held["z"] == explicit["z"] == held["fit"]
    assert 1 <= held["frames"] <= 3 and held["overflow"] < 2, held
    loc("#refresh").click()
    page.wait_for_timeout(350)
    assert state() == held
    # Recreate a taller timeline under the graph, then drag back toward batch 12.
    for _ in range(3):
        loc("#timeGrip").press("ArrowUp")
    compressed = state()
    assert compressed["h"] < held["h"] and compressed["x"] == held["x"], compressed
    assert compressed["z"] == compressed["fit"] and compressed["overflow"] < 2, (
        compressed
    )
    moved = drag(-155)
    assert abs((moved["x"] - compressed["x"]) * compressed["spacing"] - 155) < 1
    assert moved["z"] == compressed["z"] and moved["overflow"] < 2, moved
    shot("fit-timeline")
    page.set_viewport_size(dict(width=1546, height=910))
    small = state()
    assert (
        small["x"] == moved["x"]
        and small["z"] == small["fit"]
        and small["overflow"] < 2
    ), small
    loc("#larger").click()
    expect(loc("#fitSeries")).to_have_attribute("aria-pressed", "false")
    manual = state()
    page.set_viewport_size(dict(width=1920, height=985))
    assert state()["z"] == manual["z"]
    loc("#viewport").focus()
    page.keyboard.press("0")
    expect(loc("#fitSeries")).to_have_attribute("aria-pressed", "true")
    # At narrow fit, a team and its one-agent successor share the canvas.
    # Measure the rendered circles and text, including ancestor transforms.
    page.set_viewport_size(dict(width=1280, height=985))
    loc("#fitSeries").click()
    state()
    sizes = page.evaluate("""()=>{
        const ordinary=map.segments.find(s=>!s.model.rounds&&s.run.id===data.id);
        const team=map.segments.find(s=>s.model.rounds);
        camera.x=ordinary.start-ordinary.width/2;
        camera.panned=true;
        place();
        const measure=node=>{
            const face=node.querySelector(".orbit").getBoundingClientRect();
            const label=node.querySelector(".task-name")||node.querySelector(".caption>span.clip");
            const scale=node.getBoundingClientRect().width/node.offsetWidth;
            return {size:face.width,font:parseFloat(getComputedStyle(label).fontSize)*scale,
                    gap:label.getBoundingClientRect().top-face.bottom};
        };
        return {member:measure(team.band.querySelector('.round-band[data-round="5"] [data-peer-task]')),
                agent:measure(ordinary.band.querySelector(".agent")),
                leader:measure(ordinary.band.querySelector(".leader")),
                inbox:measure(ordinary.band.querySelector(".inbox"))};
    }""")
    for key in ("agent", "inbox"):
        assert abs(sizes[key]["size"] - sizes["member"]["size"]) < 0.5, sizes
    assert sizes["leader"]["size"] >= sizes["agent"]["size"], sizes
    assert all(s["font"] >= 11.9 and s["gap"] >= 2 for s in sizes.values()), sizes
    shot("fit-adjacent-icons")
    # The adjacent task becomes a fixed-size row when it has more space.
    # It must not inherit inverse scaling from circular nodes.
    page.set_viewport_size(dict(width=1546, height=985))
    expect(loc(".agent .overview-result").first).to_be_visible()
    wide = loc(".batch-field .agent:not(.tile)").first
    assert wide.evaluate("""n=>{
        const label=n.querySelector(".task-name").getBoundingClientRect();
        const orbit=n.querySelector(".orbit").getBoundingClientRect();
        const card=n.getBoundingClientRect();
        return label.height>=14 && label.height<card.height/2 &&
            label.top>=card.top && label.bottom<=card.bottom && orbit.right<label.left;
    }""")
    assert not errors, errors
    print("fit + pan OK", before, held, small)
    browser.close()
