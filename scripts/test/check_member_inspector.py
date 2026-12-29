"""Browser-only checks on a read-only 19-member DEMO run and a local status variant."""

from io import BytesIO
import os
from pathlib import Path
import sys

from PIL import Image
from playwright.sync_api import expect, sync_playwright

url = os.environ.get("TAL_BOARD_TEST_URL", "http://127.0.0.1:8642/")
out = Path(os.environ["TAL_BOARD_TEST_OUTPUT"])
target = sys.argv[1]
errors = []


def shot(name):
    img = Image.open(BytesIO(page.screenshot())).convert("RGB")
    img.thumbnail((1280, 1280))
    path = out / (name + ".jpg")
    img.save(path, quality=85, optimize=True)
    assert path.stat().st_size <= 200 * 1024


with sync_playwright() as app:
    browser = app.chromium.launch(
        args=["--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"]
    )
    page = browser.new_page(viewport={"width": 1546, "height": 985})
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("request", lambda r: errors.append(r.method) if r.method != "GET" else None)
    page.set_default_timeout(6500)
    loc = page.locator

    # Fix the right edge of this historical series while newer batches arrive.
    # Read the real records and keep the target run itself entirely unchanged.
    def as_of_target(route):
        response = route.fetch()
        runs = response.json()
        end = next(r["created"] for r in runs if r["id"] == target)
        route.fulfill(response=response, json=[r for r in runs if r["created"] <= end])

    page.route("**/api/runs", as_of_target)
    # Keep the run consistent across polls while other sessions work on it.
    snapshot = page.request.get(url + "api/run/" + target).json()
    page.route("**/api/run/" + target, lambda route: route.fulfill(json=snapshot))
    page.goto(url + "#run=" + target)
    page.set_viewport_size(dict(width=1920, height=985))
    loc(".team-map .batch-mark").last.wait_for(timeout=15000)
    page.wait_for_function("()=>map?.segments?.every(s=>s.run)")
    expect(loc("#tasksTab")).to_have_attribute("aria-selected", "true")
    expect(loc("#taskList .task-brief")).to_have_count(19)
    expect(loc("#taskList")).to_contain_text("三来源去重审计")
    expect(loc("#taskList")).to_contain_text("曝光加权User GAUC")
    for t in snapshot["tasks"]:
        if t.get("brief"):
            row = loc(f'.task-brief[data-id="{t["id"]}"]')
            expect(row.locator(".brief-goal")).to_have_text(t["brief"]["work"])
            expect(row.locator(".brief-progress")).to_have_text(t["brief"]["finding"])
            assert row.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    expect(loc("#rail")).to_be_hidden()
    shot("tasks")
    if page.evaluate("()=>teamRounds(data).length===5"):
        # The same agent appears twice on screen. Each node owns its own report.
        fourth = loc('.round-band[data-round="4"] [data-card="content"]')
        fifth = loc('.round-band[data-round="5"] [data-card="content"]')
        fourth.click()
        expect(loc("#detailTitle")).to_contain_text("第 4 轮")
        expect(loc(".round-facts")).to_contain_text("长差≥1.5倍")
        expect(loc("#detailContent")).not_to_contain_text("复核新旧模型归因")
        expect(loc(".signal-route")).to_have_count(1)
        loc(".signal-route").click()
        expect(loc(".signal-body pre")).to_contain_text("题型与长度交叉分析")
        fifth.click()
        expect(loc("#detailTitle")).to_contain_text("第 5 轮")
        expect(loc(".round-facts")).to_contain_text("复核新旧模型归因")
        expect(loc(".round-facts")).to_contain_text("净增近零，不能归因单一改动")
        expect(loc("#detailContent")).not_to_contain_text("长差≥1.5倍")
        expect(loc(".signal-route")).to_have_count(1)
        loc(".signal-route").click()
        expect(loc(".signal-body pre")).to_contain_text("固定权重干预")
        shot("member-round5")
        loc("#close").click()
        loc('.owner-node[data-round="4"]').click()
        expect(loc(".decision-input")).to_have_count(3)
        expect(loc(".decision-reason")).to_contain_text("未单独记录")
        expect(loc("#detailContent")).not_to_contain_text(snapshot["closure"]["reason"])
        expect(loc(".decision-order")).to_have_count(2)
        loc('.owner-node[data-round="5"]').click()
        expect(loc(".decision-input")).to_have_count(2)
        expect(loc(".decision-reason")).to_have_text(snapshot["closure"]["reason"])
        expect(loc("#detailRole")).to_contain_text("组合复验 15/15")
        expect(loc("#detailContent")).to_contain_text("没有后续派工")
        expect(loc(".decision-order")).to_have_count(0)
        shot("decision-final")
        loc("#close").click()
    loc("#taskList .task-brief[data-id=pairs]").click()
    expect(loc("#detailTitle")).to_contain_text("pairs")
    loc("#tasksTab").click()
    loc("#changesTab").click()
    expect(loc("#rail")).to_be_visible()
    page.evaluate("()=>{signature=''; show(data)}")
    expect(loc("#rail")).to_be_visible()
    loc("#changesTab").press("Home")
    expect(loc("#tasksTab")).to_be_focused()
    expect(loc("#taskList")).to_be_visible()
    loc("#reviewTab").click()
    expect(loc("#detailTitle")).to_contain_text("pairs")
    page.keyboard.press("Escape")
    expect(loc("#taskList")).to_be_visible()
    # Nested runs with more than three rounds use panning, not batch buttons.
    if loc("#earlier").is_visible():
        loc("#earlier").click()
    else:
        page.evaluate("()=>slideWindow(-1)")
    page.evaluate("()=>{scale(.2);place()}")
    page.wait_for_function("()=>map.segments.every(s=>s.run)")
    assert page.evaluate("""()=>{
      const r=$("viewport").getBoundingClientRect();
      const labels=[...document.querySelectorAll(".overview-result")].map(n=>n.getBoundingClientRect());
      return labels.length===10 && labels.every(b=>b.height>0 && b.top>r.top+56 && b.bottom<=r.bottom)
        && map.segments.length===3 && map.worldWidth*map.spacing>=r.width*.9;
    }""")
    shot("overview")
    page.evaluate("()=>{scale(.5);place()}")
    loc("#later").click()
    page.set_viewport_size(dict(width=1546, height=985))
    loc(".team-map .batch-mark").last.click(timeout=15000)
    loc("#batchDetails").get_by_text("进入详情").click()
    expect(loc(".rounds-only")).to_be_visible()
    if snapshot.get("closure"):
        expect(loc("#runState")).to_contain_text("主 Agent 已结束")
    elif snapshot["active"]:
        expect(loc("#runState")).to_contain_text("执行中")
    elif snapshot["team"]["state"] == "submitted":
        expect(loc("#runState")).to_contain_text("需要注意")
        expect(loc(".owner-node").last).to_contain_text("需要注意")
    total, peer, counts = page.evaluate("""()=>{
      const mail=teamMail(data);
      return [data.team.messages,mail.filter(m=>m.sender!=="astra"&&m.to!=="astra").length,
              teamRounds(data).map(r=>r.messages.length)];
    }""")
    assert sum(counts) == total and peer >= 143 and total - peer >= 14
    assert page.evaluate("""()=>{
      const run=structuredClone(data), last=teamRounds(run).at(-1);
      const actor=run.tasks.find(t=>t.id===last.tasks[0].id);
      const start=last.messages[0].at;
      actor.events=actor.events.filter(e=>e.tool!=="finish"||(e.ended??e.at)<start);
      const waiting=teamRounds(run).at(-1).tasks.find(t=>t.id===actor.id);
      return !waiting.answer&&!waiting.brief&&waiting.status!=="done";
    }""")
    expect(loc("#teamLog")).to_contain_text(f"全队 {total} 条消息")
    page.set_viewport_size(dict(width=1920, height=985))
    if len(counts) > 3:
        page.evaluate("()=>{camera.x=roundMid(map.segments[0],0);place()}")
    loc("#fitSeries").click()
    expect(loc(".round-mail").first).to_contain_text("本轮 157 条")
    expect(loc(".round-mail")).to_have_text([f"本轮 {n} 条" for n in counts[:3]])
    if len(counts) >= 2:
        second = loc('.round-frame[data-round="2"]')
        ids, members = page.evaluate("""()=>{
          const r=teamRounds(data)[1];return [r.messages.map(m=>m.id), r.tasks.map(t=>t.id)]
        }""")
        assert len(ids) == 7 and len(members) == 7
        expected = {
            m["id"]: m["text"]
            for t in snapshot["tasks"]
            for m in t["events"]
            if m["tool"] == "receive" and m["id"].startswith("astra:panel_real_v2_")
        }
        assert set(ids) == set(expected)
        loc('.owner-node[data-round="2"]').click()
        expect(loc("#detailTitle")).to_have_text("第 2 轮 · 一休决策")
        expect(loc(".decision-input")).to_have_count(7)
        expect(loc(".decision-reason")).to_contain_text("未单独记录")
        next_orders = {
            m["to"]: m["text"]
            for m in snapshot["team"]["mail"]
            if m["id"].startswith("astra:bridge_real_v3_")
        }
        assert len(next_orders) == 4
        common = loc(".decision-context pre").text_content()
        assert common
        assert loc(".decision-order").evaluate_all(
            "rows=>rows.map(r=>r.dataset.actor)"
        ) == list(next_orders)
        for name, original in next_orders.items():
            assert (
                common
                + loc(
                    f'.decision-order[data-actor="{name}"] .assignment'
                ).text_content()
                == original
            )
        expect(loc("#detailContent")).not_to_contain_text("复核新旧模型归因")
        shot("decision-round2")
        loc(".decision-more summary").click()
        page.evaluate("()=>{signature='';show(data)}")
        expect(loc(".decision-more")).to_have_attribute("open", "")
        loc('.decision-input[data-actor="content"] button').click()
        expect(loc("#detailTitle")).to_contain_text("第 2 轮")
        expect(loc("#detailTitle")).to_contain_text("content")
        loc("#close").click()
        for entry in [".round-title", ".round-mail", "background"]:
            if entry == "background":
                second.click(position={"x": 6, "y": 6})
            else:
                second.locator(entry).click()
            if entry == ".round-title":
                expect(loc("#memberTitle")).to_contain_text("第 2 轮")
                expect(loc("#memberStats")).to_contain_text("7 人")
                expect(loc("#memberOwner")).to_have_attribute("aria-pressed", "true")
                expect(loc("#memberLinks g")).to_have_count(7)
                loc("#memberRecords").click()
            expect(loc("#detailTitle")).to_contain_text("第 2 轮")
            expect(loc(".mail-count")).to_have_text(f"{len(ids)} 条消息")
            assert set(
                loc(".team-mail [data-mail]").evaluate_all(
                    "rows=>rows.map(r=>r.dataset.mail)"
                )
            ) == set(ids)
            expect(loc(".signal-range")).to_contain_text(f"/ {len(ids)}")
            loc(".signal-nav").last.click()
            expect(loc(".signal-range")).to_have_text("5–7 / 7")
            expect(loc(".signal-nav").last).to_be_disabled()
            loc(".signal-nav").first.click()
            expect(loc(".signal-range")).to_have_text("1–4 / 7")
            signal = loc(".signal-route").first
            signal.click()
            expect(loc(".signal-body > pre")).to_have_text(
                expected[signal.get_attribute("data-message")]
            )
            assert signal.get_attribute("data-message") == loc(
                ".team-mail [data-mail]"
            ).first.get_attribute("data-mail")
            start = min(
                m["at"]
                for t in snapshot["tasks"]
                for m in t["events"]
                if m.get("id") in expected
            )
            outputs = {
                t["id"]: next(
                    e["summary"]
                    for e in t["events"]
                    if e["tool"] == "finish"
                    and e["ok"]
                    and (e.get("ended") or e["at"]) > start
                )
                for t in snapshot["tasks"]
                if t["id"] in members
            }
            loc(".signal-answer summary").click()
            expect(loc(".signal-answer pre")).to_have_text(outputs["profile"])
            shot("round-content")
            signal.click()
            shot("round-mail")
            loc(".team-switch").get_by_text("本轮交付").click()
            assert loc("#detailContent h3").all_text_contents() == members
            assert loc("#detailContent pre.team-text").all_text_contents() == [
                outputs[k] for k in members
            ]
            if entry == "background":
                loc("#detailContent h3 button").get_by_text(
                    "content", exact=True
                ).click()
                expect(loc("#detailTitle")).to_contain_text("content")
                expect(loc("#detailTitle")).to_contain_text("第 2 轮")
                expect(loc("#ordinal")).to_have_text(
                    f"{members.index('content') + 1} / 7"
                )
                expect(loc(".signal-route")).to_have_count(1)
                expect(loc("#detailContent")).to_contain_text(outputs["content"])
                expect(loc("#detailContent")).not_to_contain_text("复核新旧模型归因")
                shot("member-round2")
                loc("#next").click()
                expect(loc("#detailTitle")).to_contain_text(
                    members[members.index("content") + 1]
                )
                expect(loc("#detailTitle")).to_contain_text("第 2 轮")
                loc("#previous").click()
                loc("#tab-events").click()
                # The first attempt was rejected, and a second finish succeeded.
                expect(loc(".agent-track .agent-step")).to_have_count(3)
                expect(loc(".agent-track .issue")).to_have_count(1)
                expect(loc("#detailContent")).not_to_contain_text("复核新旧模型归因")
                loc("#tasksTab").click()
                loc("#reviewTab").click()
                page.evaluate("()=>{signature='';show(data)}")
                expect(loc("#detailTitle")).to_contain_text("第 2 轮")
                expect(loc("#tab-events")).to_have_attribute("aria-pressed", "true")
                expect(loc(".agent-track .agent-step")).to_have_count(3)
                loc("#close").click()
                continue
            loc(".team-switch").get_by_text("本轮通信").click()
            expect(loc(".mail-count")).to_have_text(f"{len(ids)} 条消息")
            loc("#close").click()
            if entry == ".round-title":
                loc("#memberClose").click()
                expect(second.locator(entry)).to_be_focused()
        loc('.round-frame[data-round="1"] .round-mail').click()
        loc(".team-mail button.mail-people").first.click()
        assert page.evaluate("""()=>{
            const ids=new Set(teamRounds(data)[0].messages.map(m=>m.id));
            return [...document.querySelectorAll(".team-mail [data-mail]")].every(n=>ids.has(n.dataset.mail));
        }""")
        loc(".team-switch").get_by_text("本轮通信").click()
        expect(loc(".mail-count")).to_have_text(f"{counts[0]} 条消息")
        loc("#close").click()
    tile = loc(".team-map .cluster").first
    rect = tile.bounding_box()
    page.mouse.move(rect["x"] + rect["width"] / 2, rect["y"] + rect["height"] / 2)
    for wheel in (-110, -90, 140, 60):
        page.mouse.wheel(0, wheel)
        page.wait_for_timeout(150)
        after = tile.bounding_box()
        for coord, size in [("x", "width"), ("y", "height")]:
            assert (
                abs(after[coord] + after[size] / 2 - rect[coord] - rect[size] / 2) < 2
            ), (rect, after)
    loc("#fitSeries").click()
    # Only a single round has its own frame centred on the whole viewport.
    for z in (1, 0.8, 0.71, 0.63, 0.5, 0.39, 0.32, 0.26):
        bounds = page.evaluate(
            """z=>{
          scale(z);place();
          const v=$("viewport").getBoundingClientRect(), r=document.querySelector(".round-frame").getBoundingClientRect();
          const cells=[...document.querySelectorAll(".team-map .tile")];
          return {dy:Math.abs((r.top+r.bottom-v.top-v.bottom)/2),
            valid:cells.every(c=>{
              const b=c.getBoundingClientRect(),title=c.querySelector("b"),a=c.querySelector(".caption").getBoundingClientRect();
              return title.innerText.trim()&&a.top>=b.top-1&&a.bottom<=b.bottom+1&&
                (!c.dataset.count||title.scrollWidth<=title.clientWidth+1);
            })};
        }""",
            z,
        )
        assert bounds["valid"], (z, bounds)
        if len(counts) == 1:
            assert bounds["dy"] < 2, (z, bounds)
    cluster = loc(".team-map .cluster").first
    assert cluster.evaluate("""n=>[...n.querySelectorAll(".stack .portrait")].every(
        (p,i)=>p.innerHTML===face(indexOf(n._context.members[i].id),29).innerHTML)""")
    cluster.click()
    expect(loc("#memberPanel")).to_be_visible()
    expect(loc(".member-cell")).to_have_count(19)
    expect(loc("#memberStats")).to_contain_text("成员互发 143 条")
    expect(loc("#memberOwner")).to_contain_text("14 条")
    expect(loc("#memberLinks g")).to_have_count(31)
    assert page.evaluate("""()=>{
      const pairs=peerThreads(data,teamRounds(data)[0].messages);
      return pairs.every(p=>{
        const line=[...$("memberLinks").children].find(n=>n.dataset.pair===p.key);
        return line && Number(line.dataset.count)===p.messages.length &&
          line.querySelectorAll("circle").length===new Set(p.messages.map(m=>m.sender)).size;
      }) && $("viewport").closest("[inert]") && $("timeline").closest("[inert]")!==null;
    }""")
    loc("[data-member=data]").hover()
    expect(loc("#memberLinks g.lit")).to_have_count(4)
    expect(loc("#memberReadout")).to_contain_text("发给")
    expect(loc("#memberReadout .member-fact")).to_contain_text(
        "收到 11 条 · 发出 16 条"
    )
    assert loc("#memberReadout .mission").inner_text()
    assert loc("#memberReadout .finding").inner_text()
    shot("contact-highlight")
    # Pick a real point on the SVG line, not the rectangle enclosing its curve.
    trace = loc('#memberLinks g[data-pair="data/leakage"] .contact-hit')
    point = trace.evaluate("""p=>{
      const r=$("memberLinks").getBoundingClientRect();
      for(let i=25;i<80;i++){
        const pt=p.getPointAtLength(p.getTotalLength()*i/100);
        const x=pt.x+r.x,y=pt.y+r.y;
        if(document.elementFromPoint(x,y)===p)return [x,y];
      }
    }""")
    assert point
    page.mouse.click(*point)
    expect(loc("#detailTitle")).to_contain_text("第 1 轮")
    expect(loc(".team-mail [data-mail]")).to_have_count(9)
    assert page.evaluate("""()=>[...document.querySelectorAll(".team-mail [data-mail]")].every(el=>
      teamRounds(data)[0].messages.some(m=>m.id===el.dataset.mail&&pairKey(m)==="data/leakage"))""")
    page.keyboard.press("Escape")
    expect(loc("#memberPanel")).to_be_visible()
    expect(loc("#memberPairs")).to_be_focused()
    loc("#memberOwner").click()
    expect(loc("#memberOwner")).to_have_attribute("aria-pressed", "true")
    expect(loc('[data-member="astra"]')).to_be_visible()
    assert page.evaluate(
        """()=>[...memberWindow.links.values()].reduce((n,p)=>n+p.messages.length,0)===157"""
    )
    loc("#memberPairs").focus()
    loc("#memberPairs").select_option("astra/pairs")
    expect(loc("#memberPairs")).to_be_focused()
    expect(loc("#memberReadout")).to_contain_text("一休")
    loc(".network-open").click()
    expect(loc("#detailTitle")).to_contain_text("一休 → pairs")
    expect(loc(".team-mail [data-mail]")).to_have_count(2)
    loc("#close").click()
    loc("#memberOwner").click()
    expect(loc("#memberMotion")).to_have_attribute("aria-pressed", "true")
    page.wait_for_function(
        """()=>$("memberLinks").getAnimations({subtree:true}).some(a=>a.animationName==="contact-flow")"""
    )
    loc("#memberMotion").click()
    expect(loc("#memberMotion")).to_have_attribute("aria-pressed", "false")
    assert page.evaluate(
        """()=>!$("memberLinks").getAnimations({subtree:true}).some(a=>a.animationName==="contact-flow")"""
    )
    loc("#memberMotion").click()
    expect(loc("#memberMotion")).to_have_attribute("aria-pressed", "true")
    page.emulate_media(reduced_motion="reduce")
    expect(loc("#memberMotion")).to_be_disabled()
    assert page.evaluate(
        """()=>!$("memberLinks").getAnimations({subtree:true}).some(a=>a.animationName==="contact-flow")"""
    )
    page.emulate_media(reduced_motion="no-preference")
    expect(loc("#memberMotion")).to_be_enabled()
    loc("[data-member=clock]").focus()
    page.evaluate("()=>{signature='';show(data)}")
    expect(loc("[data-member=clock]")).to_be_focused()
    expect(loc("#memberPanel")).to_be_visible()
    page.mouse.click(18, 396)
    expect(loc("#memberPanel")).to_be_visible()
    loc("#refresh").click()
    expect(loc("#memberPanel")).to_be_visible()
    shot("members")
    loc("[data-member=data]").click()
    if len(counts) > 1:
        expect(loc("#detailTitle")).to_contain_text("第 1 轮")
        expect(loc("#detailTitle")).to_contain_text("data")
        expect(loc("#detailContent")).not_to_contain_text("主净增门槛")
        expect(loc(".round-frame.inspecting")).to_have_attribute("data-round", "1")
        expect(loc("#tab-diff")).to_be_hidden()
        loc("#tasksTab").click()
        loc("#taskList .task-brief[data-id=data]").click()
    expect(loc("#detailTitle")).to_contain_text("data")
    expect(loc("#detailMeta")).to_be_hidden()
    expect(loc(".task-context")).to_be_visible()
    expect(loc(".task-context .instruction")).to_be_hidden()
    expect(loc(".signal-route").first).to_be_visible()
    shot("task")
    loc("#memberClose").click()
    expect(loc("#memberPanel")).to_be_hidden()
    loc("#close").click()
    loc("#teamLog").click()
    expect(loc("#mailQuery")).to_be_visible()
    previous, following = loc(".signal-nav").all()
    expect(previous).to_be_disabled()
    expect(following).to_be_enabled()
    following.click()
    expect(loc(".signal-range")).to_contain_text("5–8 /")
    previous.click()
    expect(loc(".signal-range")).to_contain_text("1–4 /")
    expect(loc("#detailRole")).to_contain_text(
        f"成员互发 {peer} 条 · 一休补充 {total - peer} 条"
    )
    signal = loc(".signal-route").first
    expect(signal).to_be_visible()
    expect(signal.locator(".packet")).to_have_css("animation-name", "send-packet")
    assert signal.evaluate("e=>e.querySelector('.packet').getAnimations().length") == 1
    shot("routes")
    expect(loc(".signal-range")).to_contain_text(f"/ {peer}")
    loc(".signal-scope").select_option("all")
    expect(loc(".signal-range")).to_contain_text(f"/ {total}")
    loc(".signal-scope").select_option("peer")
    signal.click()
    expect(loc(".signal-body")).to_be_visible()
    assert len(loc(".signal-body").inner_text()) > 12
    signal.click()
    expect(loc(".signal-body")).to_be_hidden()
    loc("#mailMember").select_option("rank")
    loc("#mailQuery").fill("GAUC")
    expect(loc(".team-mail mark").first).to_be_visible()
    assert loc(".mail-people").evaluate_all(
        "rows=>rows.length>1&&rows.every(r=>r.innerText.includes('rank'))"
    )
    page.evaluate("refreshDetail()")
    expect(loc("#mailQuery")).to_have_value("GAUC")
    loc("#mailQuery").fill("")
    loc(".drawer-body").evaluate("e=>e.scrollTop=458")
    page.wait_for_timeout(200)
    assert page.evaluate("""()=>{
      const rect=s=>document.querySelector(s).getBoundingClientRect();
      return Math.abs(rect('.team-switch').top-rect('.dock-head').bottom)<1 &&
             Math.abs(rect('.mail-tools').top-rect('.team-switch').bottom)<1;
    }""")
    before = loc(".drawer-body").evaluate("e=>e.scrollTop")
    loc(".team-mail button.mail-people").nth(3).click()
    expect(loc(".team-mail")).to_have_class("agent-track team-mail paired")
    loc(".team-switch").get_by_text("全部消息").click()
    expect(loc("#mailMember")).to_have_value("rank")
    after = loc(".drawer-body").evaluate("e=>e.scrollTop")
    assert abs(after - before) < 2, (before, after)
    loc(".mail-order").click()
    expect(loc(".mail-order")).to_have_text("最早在前")
    loc(".mail-fold:visible").first.click()
    expect(loc(".mail-fold[aria-expanded=true]").first).to_be_visible()
    shot("messages")
    loc("#close").click()
    # A mixed-status snapshot in browser memory only. Never replay a job.
    page.evaluate("() => {refresh=async()=>{}; generation++}")
    page.wait_for_function("() => !busy")
    page.evaluate("""()=>{
      const run=structuredClone(data);
      run.active=false;
      run.team.mail=[];
      run.tasks.forEach((t,i)=>{
        t.events=t.events.filter(e=>e.tool!=="receive"||e.sender!=="astra");
        t.status=i>=16?'failed':i===15?'running':'done';
        t.phase=i>=16?'stopped':i===15?'thinking':'submitted';
      });
      toggleGroups(true);scale(.5);show(run);place();
    }""")
    loc(".cluster[data-count='3']").click()
    expect(loc(".member-frame")).to_have_count(1)
    assert page.evaluate("""()=>{
      const frame=document.querySelector(".member-frame").getBoundingClientRect();
      const returned=document.querySelector(".cluster[data-count='15']").getBoundingClientRect();
      return frame.bottom<returned.top&&[...document.querySelectorAll(".tile[data-status=failed]")].every(n=>{
        const b=n.getBoundingClientRect();
        return b.top>=frame.top&&b.bottom<=frame.bottom&&b.left>=frame.left&&b.right<=frame.right;
      });
    }""")
    page.mouse.click(18, 396)
    expect(loc(".member-frame")).to_be_visible()
    loc(".cluster[data-count='15']").click()
    expect(loc("#memberStats")).to_contain_text("15 人")
    # Include partners from other status groups. No unrelated pair may leak in.
    assert page.evaluate("""()=>{
        const s=memberWindow, group=new Set(s.ids);
        return group.size===15 && [...s.links.values()].every(p=>p.ids.some(id=>group.has(id)))
          && s.people.size===$("memberGrid").children.length;
    }""")
    page.keyboard.press("Escape")
    expect(loc("#memberPanel")).to_be_hidden()
    assert not errors, errors
    # The round title spans all groups, including failed and active members.
    title = loc('.round-frame[data-round="1"] .round-title')
    title.click()
    expect(loc("#memberGrid button")).to_have_count(19)
    expect(loc("#memberStats")).to_contain_text("19 人")
    page.evaluate("()=>{signature='';show(data)}")
    loc("#memberClose").click()
    expect(title).to_be_focused()
    # Do not turn dispatch metadata or common dependencies into conversations.
    page.evaluate("""()=>{
        const run=structuredClone(data);
        for(const t of run.tasks)t.events=[];
        run.team.mail=[];run.team.messages=0;show(run);showMembers();
    }""")
    expect(loc("#noLinks")).to_be_visible()
    expect(loc("#memberLinks g")).to_have_count(0)
    expect(loc("#memberPairs")).to_be_hidden()
    expect(loc(".member-cell")).to_have_count(19)
    assert not errors, errors
    print(
        "Zoom, member frames, 15-member conversations, search and conversation return OK"
    )
    browser.close()
