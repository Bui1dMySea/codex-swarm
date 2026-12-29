"""Verify five independent branches on a local fixture without touching real runs."""

from scene_browser import board, flow, patch, Path, threading, uuid4, sync_playwright

runs = flow.swarm.STATE / "offline-tests" / uuid4().hex
with patch.object(board, "RUNS", runs), patch.object(flow, "RUNS", runs):
    paths = [
        flow.create(
            dict(
                series="研发验收",
                title=f"研发验收｜第{i}组",
                collaboration_id="verify-five",
                team=dict(
                    lead="astra",
                    lead_chat=True,
                    lead_count=5,
                    goal="检查",
                    acceptance="实测",
                ),
                tasks=[dict(id=f"member{j}", task="独立核查") for j in range(10)],
            ),
            Path.cwd(),
        )
        for i in range(5)
    ]
    with board.ThreadingHTTPServer(("127.0.0.1", 0), board.Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    args=["--no-sandbox", "--no-proxy-server"],
                )
                page = browser.new_page(viewport=dict(width=1600, height=970))
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(f"http://127.0.0.1:{server.server_port}/#run={paths[0].name}")
                page.wait_for_timeout(2400)
                ids = page.locator("[data-agent]").evaluate_all(
                    "(nodes)=>nodes.map(n=>n.dataset.agent)"
                )
                print(len(ids), ids[:9], errors)
                assert not errors and set("ABCDE").issubset(ids) and len(set(ids)) == 56
                browser.close()
        finally:
            server.shutdown()
