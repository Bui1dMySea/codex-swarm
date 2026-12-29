"""Exercise formula display on the real scene DOM without modifying the run."""
import json
import sys
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import board

run, out, *live = sys.argv[1:]
sample = r"""平均值 $x^2$ 和 \(\sqrt{n}\)
$$\frac{a+b}{2}$$
\[\sum_{i=1}^{n} x_i\]
费用 $10 和 $20，代码 `$a$`，错误 $\badMacro{b}$。
```py
v = '$z$'
```
$\href{https://example.com}{no}$"""
with board.ThreadingHTTPServer((board.HOST, 0), board.Handler) as srv, sync_playwright() as pw:
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    browser = pw.chromium.launch(args=["--no-sandbox","--no-proxy-server"])
    url = f"http://127.0.0.1:{8642 if live else srv.server_port}/#run={run}&view=history"
    checks = []
    for width in (1620,390):
        page = browser.new_page(viewport=dict(width=width,height=900))
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("response", lambda r: errors.append(r.url) if r.status >= 400 else None)
        page.goto(url)
        page.wait_for_selector("#nodes [data-agent]", timeout=12000)
        page.locator('#mail').click(force=True) if width>600 else page.locator('#openInfo').click()
        page.locator('#mail').click()
        page.locator('#thread details.flow').first.locator("summary").click(timeout=6000)
        raw = page.locator('#thread .flow[open] .raw').first
        raw.evaluate("(el,t)=>el.textContent=t", sample)
        page.wait_for_selector(".math-block .katex",timeout=5000)
        page.evaluate("document.fonts.ready")
        data=raw.evaluate("""el=>({inline:el.querySelectorAll('.math-inline').length,
          blocks:el.querySelectorAll('.math-block').length,links:el.querySelectorAll('a').length,
          code:el.textContent.includes('$z$')&&el.textContent.includes('$a$'),
          price:el.textContent.includes('$10 和 $20'),fallback:el.textContent.includes('badMacro'),
          fits:document.documentElement.scrollWidth<=innerWidth && el.scrollWidth<=el.clientWidth+1})""")
        print(width,data,errors,flush=True)
        assert list(data.values()) == [2,2,0,True,True,True,True] and not errors
        checks.append(data)
        page.close()
    browser.close()
    srv.shutdown()
    (Path(out)/('formula-live.json' if live else 'formula-local.json')).write_text(json.dumps(checks))
