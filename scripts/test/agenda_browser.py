"""Offline acceptance for the research topic panel. No business data or model calls."""

import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import board
import flow


def verify(browser, url, width):
    page = browser.new_page(
        viewport=dict(width=width, height=900), reduced_motion="reduce"
    )
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url)
    page.set_default_timeout(8000)
    if width < 600:
        page.locator('[data-agent="A"]').click()
    panel = page.locator("#panel")
    expect(panel.locator(".topic")).to_be_visible()
    text = panel.inner_text()
    for label in (
        "当前假设",
        "已有证据",
        "潜在反例",
        "指标审查",
        "未解决问题",
        "下一步决策",
        "质疑",
        "抽样遗漏",
        "2 / 10000",
    ):
        assert label in text, (label, text[:220])
    assert "工程日志" not in text
    assert not panel.locator("img").count()
    summary = panel.get_by_text("实验记录与回执", exact=True)
    summary.focus()
    page.keyboard.press("Enter")
    expect(panel.get_by_text("工程日志", exact=True)).to_be_visible()
    assert panel.evaluate("el=>el.scrollWidth<=el.clientWidth") and not errors, errors
    print(width, "agenda + diagnostics + debate + keyboard + overflow OK")
    page.close()


def main():
    runs = flow.swarm.STATE / "offline-tests" / uuid4().hex
    with patch.object(board, "RUNS", runs), patch.object(flow, "RUNS", runs):
        p = flow.create(
            dict(
                series="议题",
                title="议题｜隔离验收",
                team=dict(lead="astra", goal="核对覆盖", acceptance="识别偏差"),
                tasks=[dict(id="dev", task="复核")],
            ),
            Path.cwd(),
        )
        now = time.time()
        event = dict(
            tool="discuss",
            round=1,
            ended=now,
            at=now,
            ok=True,
            discussion=dict(kind="challenge", text="抽样遗漏"),
        )
        flow.save(
            p / "dev.json",
            dict(run=p.name, id="dev", status="pending", phase="ready", events=[event]),
        )
        topic = dict(
            hypothesis="假设 <img>",
            support="两个样本",
            alternative="抽样偏差",
            metric_review="样本不足",
            unknowns="对照缺失",
            next_test="核对覆盖",
            response="先补齐对照",
        )
        flow.save(
            p / ".decisions.json",
            dict(
                run=p.name,
                items=[
                    dict(
                        key="fixture",
                        number=1,
                        at=now,
                        ended=now,
                        action="wait",
                        source="lead",
                        reason="检查",
                        topic=topic,
                        support=dict(
                            unit="实体", count=2, minimum=10000, sufficient=False
                        ),
                        report=dict(
                            finding="工程日志",
                            evidence="运行",
                            counterexample="反例",
                            next_step="检查",
                            cost="1秒",
                        ),
                    )
                ],
            ),
        )
        with board.ThreadingHTTPServer(("127.0.0.1", 0), board.Handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                with (
                    sync_playwright() as pw,
                    pw.chromium.launch(
                        args=["--no-sandbox", "--no-proxy-server"]
                    ) as browser,
                ):
                    for width in (1440, 390):
                        verify(
                            browser, f"http://127.0.0.1:{server.server_port}/", width
                        )
            finally:
                server.shutdown()


if __name__ == "__main__":
    main()
