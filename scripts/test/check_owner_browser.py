"""Read-only browser acceptance on the offline Astra decision pilot."""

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
    expect(page.locator("#runState")).to_have_text("一休已验收")
    expect(page.locator("#dispatch")).to_be_hidden()
    expect(page.locator("#runHint")).to_contain_text("2 次决策")
    expect(page.locator(".leader")).to_contain_text("一休派工")
    expect(page.locator(".round-title")).to_have_text(["第 1 轮协作", "第 2 轮协作"])
    expect(page.locator(".round-frame")).to_have_count(2, timeout=2000)
    assert page.evaluate("""() => map.traffic.every(tr=>{
      const r=tr.frame.getBoundingClientRect();
      return tr.band.querySelectorAll(".node").length>0 &&
        [...tr.band.querySelectorAll(".node:not(.leader),.node:not(.leader) .caption,.talk-link")].every(n=>{
          const v=n.getBoundingClientRect();
          return v.left>=r.left && v.right<=r.right && v.top>=r.top && v.bottom<=r.bottom;
        });
    })""")
    expect(page.locator(".owner-node")).to_have_count(2)
    expect(page.locator(".handoff-wire")).to_have_count(0)
    expect(page.locator(".owner-node").first).to_contain_text("继续研发")
    expect(page.locator(".owner-node").last).to_contain_text("验收通过")
    expect(page.locator(".delivery")).to_have_count(2)
    expect(page.locator(".delivery").last).to_contain_text("1 / 1")
    expect(page.locator(".talk-link")).to_have_count(1)
    assert page.evaluate("""() => {
      const titles=[...document.querySelectorAll(".round-title")];
      const captions=[...document.querySelectorAll(".node .caption,.round-title,.talk-link")].map(n=>n.getBoundingClientRect());
      return titles.every(n=>!n.hidden&&n.style.top===titles[0].style.top)
        && captions.every((r,i)=>captions.slice(i+1).every(s=>s.left>=r.right||s.right<=r.left||s.top>=r.bottom||s.bottom<=r.top));
    }""")
    image = Image.open(BytesIO(page.screenshot())).convert("RGB")
    image.thumbnail((1280, 1280))
    graph = out / "rounds.jpg"
    image.save(graph, quality=86, optimize=True)
    assert graph.stat().st_size <= 204800
    assert page.evaluate("""() => {
      const layers=map.layers.map(layer=>layer.map(n=>n.t?.id||n.i));
      return JSON.stringify(layers)===JSON.stringify([[-1],["designer","auditor"],[-2],[-3],["auditor"],[-2],[-3]])
        && map.links.every(({a,b})=>a.x<b.x && a.layer+1===b.layer)
        && map.links.length===8;
    }""")
    page.locator(".owner-node").first.hover()
    expect(page.locator("#peek")).to_contain_text("下一轮交给 auditor")
    page.locator(".owner-node").first.click()
    expect(page.locator("#detailTitle")).to_contain_text("第 1 轮")
    journal = page.evaluate("()=>data.team.decisions")
    expect(page.locator(".decision-input")).to_have_count(2)
    expect(page.locator(".decision-reason")).to_have_text(journal[0]["reason"])
    expect(page.locator(".decision-order")).to_have_count(1)
    expect(page.locator(".decision-order")).to_have_attribute("data-actor", "auditor")
    expect(page.locator(".decision-order .assignment")).to_have_text(journal[0]["text"])
    expect(page.locator("#detailContent")).not_to_contain_text(journal[1]["reason"])
    page.locator(".team-switch").get_by_text("本轮交付").click()
    page.locator(".team-switch").get_by_text("一休决策").click()
    expect(page.locator(".decision-reason")).to_have_text(journal[0]["reason"])
    page.locator(".decision-order button").click()
    expect(page.locator("#detailTitle")).to_contain_text("第 2 轮")
    expect(page.locator("#detailTitle")).to_contain_text("auditor")
    page.locator("#close").click()
    page.locator('.round-frame[data-round="1"] .round-title').click()
    if page.locator("#memberPanel").is_visible():
        page.locator("#memberRecords").click()
    expect(page.locator("#detailTitle")).to_contain_text("第 1 轮")
    expect(page.locator("#detailContent")).to_contain_text("auditor")
    page.locator("#close").click()
    if page.locator("#memberPanel").is_visible():
        page.locator("#memberClose").click()
    owner_row = page.locator(".owner-time")
    expect(owner_row.locator(".bar")).to_have_count(2, timeout=2000)
    assert owner_row.evaluate("""row => {
      const bars = row.querySelectorAll(".bar");
      return parseFloat(bars[0].style.width) > 0 &&
             Math.abs(parseFloat(bars[1].style.left)+parseFloat(bars[1].style.width)-100)<0.01 &&
             row.querySelector(".time-duration").textContent.length>0;
    }""")
    owner_row.click()
    expect(page.locator("#detailContent .owner-entry")).to_have_count(2)
    page.locator("#close").click()
    page.locator(".owner-node").last.click()
    expect(page.locator("#detailTitle")).to_contain_text("第 2 轮")
    expect(page.locator("#detailRole")).to_contain_text("验收通过")
    expect(page.locator(".decision-input")).to_have_count(1)
    expect(page.locator(".decision-input")).to_have_attribute("data-actor", "auditor")
    expect(page.locator(".decision-reason")).to_have_text(journal[1]["reason"])
    expect(page.locator(".decision-order")).to_have_count(0)
    expect(page.locator("#detailContent")).not_to_contain_text(journal[0]["reason"])
    expect(page.locator("#detailContent")).to_contain_text("没有后续派工")
    expect(page.locator("#detailContent")).not_to_contain_text("待一休决策")
    assert page.evaluate(
        'document.documentElement.scrollWidth<=innerWidth && document.querySelector("dialog").scrollWidth<=document.querySelector("dialog").clientWidth+1'
    )
    image = Image.open(BytesIO(page.screenshot())).convert("RGB")
    image.thumbnail((1280, 1280))
    shot = out / "owner.jpg"
    image.save(shot, quality=82, optimize=True)
    assert shot.stat().st_size <= 204800
    page.locator("#close").click()
    page.locator("#teamLog").click()
    expect(page.locator(".team-mail")).to_contain_text("一休 → auditor")
    states = page.evaluate("""() => {
      closeTask(false);
      const original=data, controls=$("dispatch"),result={};
      for(const [action,active,paused,label,button] of [
        ["reviewing",true,false,"正在复核","暂停派工"],
        ["reviewing",false,false,"需要注意 · 复核中断","重试决策"],
        ["error",false,false,"决策失败","重试决策"],
        ["wait",false,false,"等待新证据",null],
        ["continue",false,true,"派工已暂停","继续派工"],
        ["complete",false,false,"一休已验收",null]
      ]){
        const copy=structuredClone(original);
        copy.team.decision.action=action;copy.active=active;copy.paused=paused;
        copy.team.can_decide=!["complete","wait"].includes(action);
        show(copy);
        result[action+"-"+active]=$("runState").textContent===label && (button?
          !controls.hidden&&controls.textContent===button&&controls.dataset.action===(active?"pause":"resume"):controls.hidden);
      }
      show(original);return result;
    }""")
    assert all(states.values()), states
    closed = page.evaluate("""() => {
      const original=data, copy=structuredClone(data);
      copy.closure={...copy.team.decision,terminal:true,reply:"已完成"};
      copy.team.state="completed";copy.controls=false;
      show(copy);
      const ok=$("runState").getClientRects().length > 0 && $("runState").innerText.includes("主 Agent 已结束") &&
        $("runState").innerText.includes("已完成") && $("dispatch").hidden &&
        [...document.querySelectorAll(".owner-node")].at(-1).innerText.includes("主 Agent 已结束") &&
        !document.querySelector(".wire.flowing,.bar.active");
      show(original);return ok;
    }""")
    assert closed
    # Browser-only evidence. A queued message has no round until it is received.
    sequence = page.evaluate("""() => {
      const original=data,run=structuredClone(data),box=$("viewport");
      const auditor=run.tasks.find(t=>t.id==="auditor");
      const start=run.team.decision.ended;
      let queued=true;
      const append=i=>{
        const msg={id:"astra:fixture"+i,sender:"astra",to:"auditor",text:"补验证 "+i,at:start+10*i};
        run.team.mail.push(msg);
        queued=queued&&teamRounds(run).length===i-1;
        auditor.events.push({...msg,tool:"receive"},{tool:"finish",ok:true,summary:"验证 "+i,ended:msg.at+5});
      };
      for(let i=3;i<=6;i++)append(i);
      reading=false;
      show(structuredClone(run));
      const mounted=()=>[...box.querySelectorAll(".round-frame")].map(el=>el.dataset.round).join();
      const followed=mounted()==="4,5,6"&&map.rounds.length===6;
      const one=map.rounds.slice(1).every(r=>r.tasks.length===1&&r.tasks[0].id==="auditor");
      const forward=map.links.every(({a,b})=>b.wx>a.wx);
      camera.x-=150;reading=true;placeSeries();
      const held=camera.x;
      append(7);show(structuredClone(run));
      const steady=camera.x===held&&zoom===map.fitZoom&&map.rounds.length===7&&mounted()==="4,5,6";
      const same=structuredClone(run);same.team.elapsed_seconds++;
      show(same);
      const unchanged=camera.x===held;
      show(original);return {queued,one,forward,followed,steady,unchanged};
    }""")
    assert all(sequence.values()), sequence
    assert not errors, errors
    print(
        json.dumps(
            dict(
                states=states,
                rounds=sequence,
                errors=errors,
                graph=str(graph),
                detail=str(shot),
                size=image.size,
                bytes=shot.stat().st_size,
            )
        )
    )
    browser.close()
