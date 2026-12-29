"""Verify persistent member filtering against the archived DEMO collaboration."""

import os

from playwright.sync_api import expect, sync_playwright


def check_pin(page, scope):
    loc = page.locator
    # Open the same view with either the full team or a particular round.
    page.evaluate(
        """scope=>showMembers(scope==="round"
            ?{round:teamRounds(data)[0],node:document.querySelector(".round-title")}
            :undefined)""",
        scope,
    )
    expect(loc("#memberGrid button")).to_have_count(19)
    member = loc('[data-member="leakage"]')
    member.click()
    expect(member).to_have_attribute("aria-pressed", "true")
    expect(loc("#detailTitle")).to_contain_text("leakage 的对话")
    expect(loc("#mailMember")).to_have_count(0)
    assert page.evaluate("""()=>{
        const mail=memberWindow.scope?.messages||teamMail(data);
        const direct=mail.filter(m=>[m.sender,m.to].includes("leakage")&&
            ![m.sender,m.to].includes("astra"));
        const contacts=new Set(direct.flatMap(m=>[m.sender,m.to]));
        const links=[...$("memberLinks").children];
        const shown=[...document.querySelectorAll(".team-mail [data-mail]")].map(n=>n.dataset.mail);
        return $("memberGrid").childElementCount===contacts.size &&
            [...$("memberGrid").children].every(n=>contacts.has(n.dataset.member)) &&
            links.length===contacts.size-1 &&
            links.every(g=>g.dataset.pair.split("/").includes("leakage")) &&
            shown.length===direct.length && direct.every(m=>shown.includes(m.id));
    }""")
    messages = loc(".team-mail [data-mail]")
    total = messages.count()
    loc('[data-member="clock"]').hover()
    page.evaluate("()=>$('memberLinks').dispatchEvent(new MouseEvent('click',{bubbles:true}))")
    page.evaluate("()=>refresh()")
    expect(member).to_have_attribute("aria-pressed", "true")
    expect(messages).to_have_count(total)

    loc("#memberPairs").select_option("clock/leakage")
    loc("#memberReadout .network-open").click()
    expect(loc("#detailTitle")).to_contain_text("clock")
    expect(messages).to_have_count(11)
    loc("#detailContent").get_by_role("button", name="leakage 的对话").click()
    expect(messages).to_have_count(total)
    if loc("#memberOwner").is_visible():
        loc("#memberOwner").click()
        expect(loc('[data-member="astra"]')).to_be_visible()
        expect(messages).to_have_count(total + 1)
        loc("#memberOwner").click()
        expect(messages).to_have_count(total)
    loc("#close").click()
    expect(member).to_have_attribute("aria-pressed", "true")
    loc("#memberUnpin").click()
    expect(loc("#memberGrid button")).to_have_count(19)
    expect(loc("#memberUnpin")).to_be_hidden()
    loc("#memberClose").click()
    print(f"{scope}: {total} direct messages verified")


if __name__ == "__main__":
    url = os.environ.get("TAL_BOARD_TEST_URL", "http://127.0.0.1:8642/")
    with sync_playwright() as app:
        browser = app.chromium.launch(
            args=["--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"]
        )
        page = browser.new_page(viewport={"width": 1920, "height": 985})
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(url + "#run=" + os.environ["TAL_TEST_PIN"])
        expect(page.locator("#title")).to_contain_text("日内 User GAUC")
        expect(page.locator("#collaborationOpen")).to_be_hidden()
        check_pin(page, "team")
        check_pin(page, "round")
        assert not errors, errors
