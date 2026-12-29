"""Exercise the same saved team brief across the desktop map, lanes and list."""

from io import BytesIO
import os
from pathlib import Path
import re
import sys

from PIL import Image
from playwright.sync_api import expect, sync_playwright

url = os.environ.get("TAL_BOARD_TEST_URL", "http://127.0.0.1:8642/")
out = Path(os.environ["TAL_BOARD_TEST_OUTPUT"])
target = sys.argv[1]
errors = []


def capture(name):
    image = Image.open(BytesIO(page.screenshot())).convert("RGB")
    image.thumbnail((1280, 1280))
    file = out / (name + ".jpg")
    image.save(file, quality=85, optimize=True)
    assert file.stat().st_size <= 200 * 1024


with sync_playwright() as app:
    browser = app.chromium.launch(
        args=["--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"]
    )
    page = browser.new_page(viewport={"width": 1546, "height": 985})
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("request", lambda r: errors.append(r.method) if r.method != "GET" else None)
    page.set_default_timeout(10000)
    loc = page.locator
    snapshot = page.request.get(url + "api/run/" + target).json()
    assert snapshot["closure"] and len(snapshot["tasks"]) == 19
    page.goto(url + "#run=" + target)
    expect(loc("#briefRows button")).to_have_count(19)
    page.wait_for_function("()=>map?.segments?.every(s=>s.run)")
    expect(loc("#batchVerdict")).to_contain_text("组合复验 15/15")
    for w, h in [(1280, 800), (1920, 985), (1546, 985)]:
        page.set_viewport_size({"width": w, "height": h})
        page.evaluate(
            "new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))"
        )
        assert page.evaluate("""()=>{
          const r=x=>x.getBoundingClientRect(), v=r($('viewport'));
          const frames=[...document.querySelectorAll('.team-map .round-frame')].map(r).sort((a,b)=>a.left-b.left);
          const names=[...document.querySelectorAll('.team-map .agent:not(.tile) .task-name')];
          return document.documentElement.scrollWidth<=innerWidth && $('fitSeries').getAttribute('aria-pressed')==='true'
            && frames.length===3 && frames.every((f,i)=>f.top>=v.top+axisInset()-1&&f.bottom<=v.bottom+1&&(!i||frames[i-1].right<=f.left+1))
            && names.length>=7 && names.every(n=>r(n).height>=13 && n.scrollWidth<=n.clientWidth+1)
            && ['briefRows','dock','taskList','timeline','graphTools'].every(id=>$(id).scrollWidth<=$(id).clientWidth+1);
        }"""), (w, h)
    capture("overview")
    fourth = loc('.round-band[data-round="4"] [data-card="content"]')
    fourth.hover()
    expect(loc('.task-brief[data-id="content"]')).to_have_class("task-brief traced")
    expect(loc('.time-row[data-time="content"]')).to_have_class(
        re.compile(r"\btraced\b")
    )
    expect(
        loc('.round-band[data-round="5"] [data-card="content"].traced')
    ).to_have_count(0)
    loc("#batchVerdict").press("Enter")
    expect(loc("#detailTitle")).to_contain_text("第 5 轮")
    expect(loc(".decision-reason")).to_have_text(snapshot["closure"]["reason"])
    loc("#tasksTab").click()
    query = loc("#briefQuery")
    query.fill("去重审计")
    expect(loc(".task-brief:visible")).to_have_count(1)
    expect(loc(".task-brief:visible")).to_have_attribute("data-id", "data")
    query.fill("没有这个任务")
    expect(loc("#briefEmpty")).to_be_visible()
    query.fill("PAIRS")
    expect(loc(".task-brief:visible")).to_have_count(1)
    loc(".task-brief:visible").click()
    expect(loc("#detailTitle")).to_contain_text("pairs")
    loc("#tasksTab").click()
    expect(query).to_have_value("PAIRS")
    page.evaluate("renderTaskList()")
    expect(loc(".task-brief:visible")).to_have_count(1)
    query.fill("")
    expect(loc(".task-brief:visible")).to_have_count(19)
    for mode in ("kanban", "list"):
        loc("#" + mode).click()
        expect(loc("#cards .card")).to_have_count(19)
        expect(loc("#cards")).to_contain_text(snapshot["tasks"][0]["brief"]["finding"])
        assert loc("#cards").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
        if mode == "kanban":
            expect(loc(".lane")).to_have_count(1)
            assert loc(".lane .card").evaluate_all(
                "cards=>cards[0].offsetTop===cards[2].offsetTop"
            )
        capture(mode)
        loc('#cards [data-card="data"]').click()
        expect(loc("#detailTitle")).to_contain_text("data")
        loc("#tasksTab").click()
    loc("#graph").click()
    expect(loc("#fitSeries")).to_have_attribute("aria-pressed", "true")
    assert loc(".owner-time .instant").last.evaluate("""e=>{
      const r=e.getBoundingClientRect(),track=e.parentElement.getBoundingClientRect();
      return r.right<=track.right+1 && r.left>=track.left-1;
    }""")
    # Local presentation fixture only. No scheduler or task state is updated.
    loc("#kanban").click()
    page.evaluate("""()=>{
        const original=data;
        try {
          const statuses=["failed","pending","running","done"];
          data={...data,tasks:data.tasks.slice(0,4).map((t,i)=>({
            ...t,status:statuses[i],phase:i===2?"testing":null,error:i===0?"InvalidPatch":null,
            brief:null,validation:null,project:i===2?{}:null,
          }))};
          drawCards();
        }finally{data=original}
    }""")
    expect(loc(".lane")).to_have_count(4)
    expect(loc(".lane")).to_have_text(
        [
            re.compile(".*" + v + ".*", re.S)
            for v in ("等待中", "执行中", "需处理", "已返回")
        ]
    )
    expect(loc("#cards")).to_contain_text("正在跑 pytest")
    expect(loc("#cards")).to_contain_text("补丁格式无效")
    assert loc(".lane .card").evaluate_all(
        "cards=>cards.every(c=>c.scrollWidth<=c.clientWidth+1)"
    )
    assert not errors, errors
    browser.close()
print("Desktop overview, filter, round links, board and list passed")
