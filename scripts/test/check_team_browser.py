"""Read-only browser acceptance on the two-member TAL pilot."""

from contextlib import ExitStack
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import threading

from PIL import Image
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import board

target = sys.argv[1]
out = Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
os.environ["TMPDIR"] = str(out)
with ExitStack() as stack:
    if len(sys.argv) > 3:
        url = sys.argv[3]
    else:
        server = stack.enter_context(
            board.ThreadingHTTPServer(("127.0.0.1", 0), board.Handler)
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/"
    app = stack.enter_context(sync_playwright())
    browser = app.chromium.launch(
        args=["--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"]
    )
    page = browser.new_page(
        viewport={"width": 1440, "height": 910}, reduced_motion="reduce"
    )
    page.set_default_timeout(6000)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on(
        "request",
        lambda req: errors.append(req.method) if req.method != "GET" else None,
    )
    page.goto(url + "#run=" + target)
    expect(page.locator("#runState")).to_contain_text("需要注意")
    expect(page.locator("#runHint")).to_contain_text("21 次调用")
    expect(page.locator("#runHint")).to_contain_text("12小时")
    expect(page.locator("#teamLog")).to_contain_text("5 条消息")
    expect(page.locator(".talk-link")).to_have_text(["2 条", "2 条"])
    expect(page.locator(".talk-link").last).to_have_attribute("data-direction", "both")
    expect(page.locator(".owner-node").last).to_contain_text("需要注意")
    expect(page.locator(".round-title")).to_have_text(["第 1 轮协作", "第 2 轮协作"])
    expect(page.locator(".handoff-wire")).to_have_count(0)

    def assert_clearance():
        spaces = page.evaluate("""() => {
          const box = n => n.getBoundingClientRect();
          return map.traffic.flatMap((tr,i)=>{
            const [upper,lower]=tr.members.map(n=>box(n.node)), talk=box(tr.talk);
            const report=box(map.layers[tr.round.layer+1][0].node);
            const owner=box(map.layers[tr.round.layer+2][0].node);
            return [owner.left-report.right, talk.top-upper.bottom,lower.top-talk.bottom];
          });
        }""")
        assert min(spaces) >= 4, spaces

    assert_clearance()
    shot_graph = out / "collaboration.jpg"
    image = Image.open(BytesIO(page.screenshot())).convert("RGB")
    image.thumbnail((1280, 1280))
    image.save(shot_graph, quality=82, optimize=True)
    assert shot_graph.stat().st_size <= 204800
    page.locator(".talk-link").last.hover()
    expect(page.locator("#peek")).to_contain_text("builder → reviewer")
    page.locator(".talk-link").last.click()
    expect(page.locator(".team-mail .agent-step")).to_have_count(2)
    expect(page.locator(".team-mail")).not_to_contain_text("一休 →")
    expect(page.locator(".team-mail")).to_contain_text("随附测试 5/5")
    page.locator("#close").click()
    page.locator(".owner-node").last.click()
    expect(page.locator("#detailTitle")).to_have_text("第 2 轮 · 一休决策")
    expect(page.locator("#detailRole")).to_contain_text("尚未启动复核")
    expect(page.locator(".decision-input")).to_have_count(2)
    expect(page.locator(".decision-order")).to_have_count(0)
    expect(page.locator("#detailContent")).not_to_contain_text("第 1 轮交付")
    assert_clearance()
    page.locator("#close").click()
    expect(page.locator("#dispatch")).to_be_hidden()
    page.locator("#teamLog").click()
    expect(page.locator("#detailTitle")).to_contain_text("团队通信")
    expect(page.locator(".team-mail .agent-step")).to_have_count(5)
    expect(page.locator(".team-mail")).to_contain_text("一休 → reviewer")
    page.locator("#close").click()
    for scale in (0.4, 0.5, 0.8, 1, 1.5, 0.5):
        page.evaluate("z => {scale(z); place()}", scale)
        assert_clearance()
    page.locator('[data-card="reviewer"]').first.click()
    expect(page.locator("#detailTitle")).to_contain_text("第 1 轮")
    expect(page.locator(".signal-route")).to_have_count(2)
    expect(page.locator("#detailContent")).not_to_contain_text("随附测试 5/5")
    page.locator('[data-card="reviewer"]').last.click()
    expect(page.locator("#detailTitle")).to_contain_text("reviewer")
    expect(page.locator("#detailTitle")).to_contain_text("第 2 轮")
    expect(page.locator(".signal-route")).to_have_count(3)
    expect(page.locator('[data-card="reviewer"][aria-pressed=true]')).to_have_count(1)
    page.locator("#tab-events").click()
    expect(page.locator("#detailContent")).to_contain_text("来自 一休")
    expect(page.locator("#detailContent")).to_contain_text("随附测试 5/5")
    page.locator(".agent-step .team-peer").first.click()
    expect(page.locator("#detailTitle")).to_contain_text("builder")
    expect(page.locator("#detailTitle")).to_contain_text("第 2 轮")
    expect(page.locator("#detailContent")).not_to_contain_text("新建文件")
    expect(page.locator("#detailContent")).to_contain_text("来自 reviewer")
    expect(page.locator("#detailContent")).to_contain_text("4/5 通过")
    expect(page.locator("#detailContent")).to_contain_text("5/5 通过")
    assert page.evaluate(
        'document.documentElement.scrollWidth<=innerWidth && document.querySelector("dialog").scrollWidth<=document.querySelector("dialog").clientWidth+1'
    )
    image = Image.open(BytesIO(page.screenshot())).convert("RGB")
    image.thumbnail((1280, 1280))
    shot = out / "team.jpg"
    image.save(shot, quality=77, optimize=True)
    assert shot.stat().st_size <= 204800
    expect(page.locator("#tab-diff")).to_be_hidden()
    page.locator("#tasksTab").click()
    page.locator('.task-brief[data-id="builder"]').click()
    page.locator("#tab-diff").click()
    expect(page.locator("#detailContent")).to_contain_text("isfinite")
    page.locator("#tab-tests").click()
    expect(page.locator("#detailContent")).to_contain_text("5")
    states = page.evaluate("""() => {
      closeTask(false);
      const original = data, copy = structuredClone(data);
      copy.team.calls = 85;
      copy.team.state = "ready";
      copy.team.ready = ["builder"];
      copy.tasks[0].status = "pending";
      copy.tasks[0].answer = "";
      show(copy);
      const ready = !$("dispatch").hidden && $("dispatch").dataset.action === "resume"
        && $("runHint").textContent.includes("85 次调用") && document.querySelectorAll(".owner-node").length===1;
      const before = document.querySelector(".talk-link");
      const ticking = structuredClone(copy);
      ticking.team.remaining_seconds -= 5; ticking.team.elapsed_seconds += 5;
      show(ticking);
      const steady = before === document.querySelector(".talk-link");
      const spent = structuredClone(copy);
      Object.assign(spent.team, {state:"budget",remaining_seconds:0,elapsed_seconds:43200});
      spent.tasks[0].status="failed";
      show(spent);
      taskTools(data.tasks[0]);
      const expired = $("dispatch").hidden && $("retry").hidden && $("runState").textContent.includes("已用完");
      const empty=structuredClone(original);
      empty.tasks.forEach(t=>t.events=[]);
      empty.team.mail=[];empty.team.messages=0;
      show(empty);
      const noFake=!document.querySelector(".talk-link") && !priorRounds(empty).length;
      const multi=structuredClone(empty);
      const member=i=>({...structuredClone(empty.tasks[0]),id:"peer"+i,events:[]});
      multi.tasks.push(member(2));multi.total=3;
      const posts=Array.from({length:105},(_,i)=>({
        at:1000+i,id:"reviewer:"+i,sender:"reviewer",to:i<104?"builder":"peer2",text:"查验 "+i
      }));
      multi.tasks[0].events=posts.map(message=>({tool:"send",message}));
      multi.team.mail=posts.slice(-100);multi.team.messages=posts.length;
      show(multi);
      const direct=document.querySelector(".talk-link").dataset.direction==="single"
        && document.querySelector(".talk-link").getAttribute("aria-label").includes("reviewer → peer2");
      traceBranch("builder");traceBranch("");
      const fullCount=document.querySelector(".talk-link").textContent==="104 条";
      const crowded=structuredClone(multi);
      for(let i=3;i<20;i++)crowded.tasks.push(member(i));
      crowded.total=crowded.tasks.length;
      show(crowded);
      const folded=!!document.querySelector(".cluster")
        && document.querySelector(".round-mail").textContent==="本轮 105 条"
        && document.querySelector(".talk-link").hidden
        && !document.querySelector(".talk-wire").getAttribute("d");
      expandAll=true;drawStage();
      const expanded=document.querySelectorAll("#cards .agent").length===20
        && !!document.querySelector(".talk-wire").getAttribute("d");
      expandAll=false;
      show(original);
      return {ready,expired,steady,noFake,direct,fullCount,folded,expanded};
    }""")
    assert all(states.values()), states
    assert not errors, errors
    print(
        json.dumps(
            dict(
                run=target,
                peer_navigation=True,
                messages=5,
                interactions=states,
                graph=str(shot_graph),
                tests="4/5 → 5/5",
                errors=errors,
                screenshot=str(shot),
                size=image.size,
                bytes=shot.stat().st_size,
            ),
            ensure_ascii=False,
        )
    )
    browser.close()
