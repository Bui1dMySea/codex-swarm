#!/usr/bin/env python3
"""Loopback-only monitor and dispatcher for TAL Swarm runs."""

import fcntl
import gzip
import http.client
import json
import os
import re
import subprocess
import sys
import time
import threading
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import flow  # noqa: E402
import board_scene  # noqa: E402

from swarm_paths import BASE, PORT
RUNS = BASE / "tal-swarm-runs"
STATE = BASE / "tal-swarm-board"
WEB = Path(__file__).resolve().parent / "web"
HOST = "127.0.0.1"
URL = f"http://{HOST}:{PORT}/"
WEEK = 7 * 86400
STATIC = {
    "/formula.js": ("formula.js", "text/javascript"),
    "/markdown-it.min.js": ("markdown-it/markdown-it.min.js", "text/javascript"),
    "/katex/katex.mjs": ("katex/katex.mjs", "text/javascript"),
    "/katex/katex.min.css": ("katex/katex.min.css", "text/css"),
    **{"/katex/fonts/" + f.name: ("katex/fonts/" + f.name, "font/woff2")
       for f in (WEB / "katex/fonts").glob("KaTeX_*.woff2")},
    "/": ("scene.html", "text/html"),
    "/scene.css": ("scene.css", "text/css"),
    "/scene.js": ("scene.js", "text/javascript"),
    "/live.js": ("live.js", "text/javascript"),
    "/classic": ("index.html", "text/html"),
    "/board.js": ("board.js", "text/javascript"),
    "/board.css": ("board.css", "text/css"),
}


def loopback_host(host):
    # A desktop tunnel preserves the browser's local port in the Host header.
    match = re.fullmatch(
        r"(?:localhost|127[.]0[.]0[.]1|\[::1\])(?::([0-9]{1,5}))?",
        host or "",
        re.ASCII | re.IGNORECASE,
    )
    return bool(match and (match[1] is None or 1 <= int(match[1]) <= 65535))


def local_request(headers):
    host = headers.get("Host")
    return (
        loopback_host(host)
        and headers.get("Origin", f"http://{host}") == f"http://{host}"
        and headers.get("Sec-Fetch-Site", "none") in {"none", "same-origin"}
    )


@lru_cache(128)
def metadata(path, stamp):
    payload = json.loads((path / ".plan.json").read_text())["payload"]
    plan = payload["plan"]
    roles = [t["role"] for t in plan["tasks"]]
    fallback = {
        ("patch", "spec", "quality"): "补丁建议与交叉评审",
        ("spec", "quality"): "需求与质量评审",
        ("propose", "critique", "revise"): "方案推演与反例验证",
    }.get(tuple(roles))
    if not fallback:
        fallback = "依赖汇总" if any(t["needs"] for t in plan["tasks"]) else "并行分析"
    return dict(
        id=path.name,
        title=plan.get("title") or fallback,
        project=Path(payload["cwd"]).name,
        scope=flow.digest(payload["cwd"])[:16],
        series=plan.get("series"),
        created=stamp / 1e9,
        total=len(roles),
    ), plan


def describe(path):
    info, plan = metadata(path, (path / ".plan.json").stat().st_mtime_ns)
    if plan.get("team", {}).get("lead") != "astra":
        return info, plan
    collaboration_id = plan.get("collaboration_id")
    if collaboration_id is None:
        # Read-only annotation for runs created before plans supported this field.
        annotation = path / ".collaboration.json"
        if annotation.is_file() and not annotation.is_symlink():
            try:
                collaboration_id = json.loads(annotation.read_text())
            except (OSError, ValueError) as err:
                print(
                    f"{path.name} collaboration {type(err).__name__}", file=sys.stderr
                )
    if flow.valid_collaboration_id(collaboration_id):
        info["collaboration_id"] = collaboration_id
        if plan["team"].get("lead_chat"):
            info["lead_chat_enabled"] = True
            info["lead_count"]=plan["team"].get("lead_count",2)
    return info, plan


def listing(*, cards=False):
    if not RUNS.is_dir():
        return []
    runs = []
    with os.scandir(RUNS) as entries:
        for e in entries:
            if not re.fullmatch("[0-9a-f]{32}", e.name) or not e.is_dir(
                follow_symlinks=False
            ):
                continue
            try:
                path = Path(e.path)
                info, plan = describe(path)
                if "leads" in plan:
                    import pool
                    runs.append(pool.card(path, info))
                    continue
                runs.append(board_scene.card(info, path, is_active) if cards else info)
            except (OSError, KeyError, ValueError, TypeError) as err:
                print(
                    f"{e.name} plan {type(err).__name__}", file=sys.stderr, flush=True
                )
    return sorted(runs, key=lambda r: r["created"], reverse=True)


def is_active(path):
    if not (path / ".lock").exists():
        return False
    with (path / ".lock").open() as f:
        try:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            # Expected lock contention is the live signal, not a read failure.
            return True
        return False


def load_briefs(name):
    """Optional editorial notes, independent of the immutable run records."""
    path = STATE / "briefs" / (name + ".json")
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        return {}
    try:
        notes = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(notes, dict):
            raise ValueError("expected a task index")
        return notes
    except (OSError, ValueError) as err:
        print(f"briefs/{name}: {type(err).__name__}", file=sys.stderr, flush=True)
        return {}


def delivery_brief(task, row, note):
    answer = row.get("answer")
    if row["status"] != "done" or not isinstance(answer, str) or not answer.strip():
        return None
    if isinstance(note, dict) and note.get("source") == flow.digest(
        [task["task"], answer]
    ):
        work, finding = note.get("work"), note.get("finding")
    else:
        lines = answer.strip().splitlines()
        if len(lines) < 2:
            return None
        first = re.fullmatch(r"工作[：:]\s*(.+)", lines[0])
        second = re.fullmatch(r"结论[：:]\s*(.+)", lines[1].strip())
        if not first or not second:
            return None
        work, finding = first[1], second[1]
    if all(
        isinstance(s, str) and 0 < len(s.strip()) <= limit
        for s, limit in ((work, 40), (finding, 80))
    ):
        return dict(work=work.strip(), finding=finding.strip())
    return None


def detail(name, *, scene=False):
    if not re.fullmatch("[0-9a-f]{32}", name):
        raise ValueError("invalid run")
    path = RUNS / name
    if path.is_symlink():
        raise ValueError("unexpected link")
    info, plan = describe(path)
    if "leads" in plan:
        import pool
        view = pool.detail(path,info,plan)
        if scene:
            board_scene.live_tools(path, view)
        return view
    if plan.get("team", {}).get("lead") == "astra":
        plan = flow.roster.expand(plan, flow.owner.history(path))
        info = dict(info, total=len(plan["tasks"]))
    active = is_active(path)
    briefs = load_briefs(name)
    tasks = []
    team_rows = {}
    for t in plan["tasks"]:
        if not re.fullmatch("[a-zA-Z0-9_-]{1,64}", t["id"]):
            raise ValueError("invalid id")
        file = path / (t["id"] + ".json")
        if file.is_symlink():
            raise ValueError("unexpected link")
        try:
            # The dispatcher atomically replaces each checkpoint. Its time
            # and its elapsed value must come from the same open inode.
            with file.open() as source:
                r = json.load(source)
                saved_at = os.fstat(source.fileno()).st_mtime
            if r.get("run") != name or r.get("id") != t["id"]:
                raise ValueError("inconsistent row")
        except (OSError, ValueError) as err:
            print(f"{name}/{t['id']} {type(err).__name__}", file=sys.stderr, flush=True)
            r = dict(status="failed", error=type(err).__name__)
        elapsed = r.get("elapsed")
        if type(elapsed) not in (float, int) or not 0 <= elapsed < float("inf"):
            elapsed = None
        status = r["status"]
        if status == "running" and not active:
            status = "uncertain"
        if "team" in plan:
            team_rows[t["id"]] = dict(r, status=status)
        tasks.append(
            dict(
                **t,
                status=status,
                attempts=r.get("attempts", 0),
                auto_repairs=r.get("auto_repairs", 0),
                repair_call=r.get("repair_call", False),
                repair_pending=r.get("repair_pending", False),
                repair_limit=plan.get("sandbox_repairs", 0) if "sandbox" in t else 0,
                error=r.get("error"),
                started=r.get("dispatched", r.get("started")),
                ended=r.get("finished", r.get("ended")),
                elapsed=elapsed,
                elapsed_at=saved_at if elapsed is not None else None,
                answer=r.get("answer", ""),
                brief=delivery_brief(t, r, briefs.get(t["id"])),
                provider=r.get("provider"),
                actual_model=r.get("model"),
                effort=r.get("reasoning_effort"),
                phase=r.get("phase"),
                **({"turn_started": r.get("turn_started")} if "team" in plan else {}),
                events=r.get("events", []),
                rounds=r.get("rounds", 0),
                repairs=r.get("repairs", 0),
                tokens=r.get("tokens"),
                validation=r.get("validation"),
            )
        )
    closed = flow.owner.closure(path)
    result = dict(
        **info,
        sessions=flow.agent_stats(path, plan),
        active=not closed and active,
        paused=not closed and flow.paused(path),
        tasks=tasks,
        controls=not closed,
        closure=closed,
    )
    sent, dialogue = [], []
    if team_rows:
        mail = flow.team.owner_mail(path)
        result["team"] = flow.team.overview(path, plan, team_rows, external=mail)
        sent = flow.team.messages(team_rows, mail)
        result["team"]["mail"] = sent[-100:]
        if not scene and (result["team"]["auto_decide"] or closed):
            result["team"]["decisions"] = flow.owner.history(path)[-30:]
        if round_chat := flow.lead_chat.for_run(flow, path, plan):
            if peer := round_chat.peer():
                mail = dialogue = round_chat.dialogue()
                result["lead_chat"] = dict(
                    peer=peer.name,
                    **({"peers":[p.name for p in round_chat.peers()]} if round_chat.count>2 else {}),
                    count=len(mail),
                    sent=sum(m["sender"] == name for m in mail),
                )
    if scene:
        return board_scene.project(result, sent, flow.owner.history(path), dialogue)
    return result


def launch(path, inherited, target, uncertain):
    """Pass the exclusive flock to the detached scheduler without an unlock gap."""
    cwd = Path(flow.payload_for(path)["cwd"])
    if not cwd.is_dir():
        raise ValueError("missing original directory")
    with (path / ".dispatch.log").open("ab") as log:
        process = subprocess.Popen(
            [
                "nohup",
                sys.executable,
                "-I",
                "-B",
                str(Path(__file__).resolve()),
                "--dispatch",
                path.name,
                str(inherited.fileno()),
                target,
                "1" if uncertain else "0",
            ],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            pass_fds=(inherited.fileno(),),
            cwd=cwd,
        )
    threading.Thread(target=process.wait, daemon=True).start()
    return process.pid


def control(name, action, body):
    if not re.fullmatch("[0-9a-f]{32}", name):
        raise ValueError("bad run")
    path = RUNS / name
    if not isinstance(body, dict) or path.is_symlink() or not path.is_dir():
        raise ValueError("bad request")
    if action not in ("pause", "resume", "retry") or (action != "retry" and body):
        raise ValueError("bad action")
    if action == "pause":
        plan, rows = flow.load(path, check_cwd=False)
        flow.owner.require_open(path)
        reviewing = plan.get("team", {}).get("auto_decide") and is_active(path)
        if not reviewing and not any(
            row["status"] in ("pending", "running") for row in rows.values()
        ):
            raise RuntimeError("nothing to pause")
        flow.set_paused(path, True)
        return 200, dict(paused=True)
    with flow.lock(path) as held:
        plan, rows = flow.load(path, check_cwd=False)
        flow.owner.require_open(path)
        flow.sandbox.check_plan_quota(plan)
        flow.sandbox.check_runtime(plan)
        was_paused = flow.paused(path)
        target = ""
        uncertain = False
        team_info = flow.team.overview(path, plan, rows) if "team" in plan else None
        if flow.limits.held(path):
            raise RuntimeError("Astra held by main agent")
        if team_info and team_info["remaining_seconds"] <= 0:
            raise RuntimeError("team active time exhausted")
        if action == "retry":
            target = body.get("task")
            if (
                (team_info or {}).get("lead") == "astra"
                and isinstance(target, str)
                and rows.get(target, {}).get("status") == "failed"
            ):
                raise RuntimeError("Astra must issue a corrective assignment")
            if (
                body.keys() - {"task", "attempts", "ack"}
                or not isinstance(target, str)
                or target not in rows
                or type(body.get("attempts")) is not int
                or type(body.get("ack", False)) is not bool
            ):
                raise ValueError("invalid retry")
            row = rows[target]
            uncertain = row["status"] in ("running", "uncertain")
            if (
                was_paused
                or row.get("attempts") != body["attempts"]
                or not (
                    row["status"] == "failed" or (uncertain and body.get("ack") is True)
                )
            ):
                raise RuntimeError("retry refused")
        else:
            if team_info:
                if not team_info["ready"] and not team_info.get("can_decide"):
                    if was_paused:
                        flow.set_paused(path, False)
                        return 200, dict(paused=False)
                    raise RuntimeError("team has no authorized work")
            elif not any(
                rows[t["id"]]["status"] == "pending"
                and all(rows[n]["status"] == "done" for n in t["needs"])
                for t in plan["tasks"]
            ):
                if was_paused:
                    flow.set_paused(path, False)
                    return 200, dict(paused=False)
                raise RuntimeError("nothing ready")
            flow.set_paused(path, False)
        try:
            pid = launch(path, held, target, uncertain)
        except (OSError, ValueError):
            if was_paused:
                flow.set_paused(path, True)
            raise
        print(f"run={name} action={action} pid={pid}", flush=True)
        return 202, dict(pid=pid, action=action)


def dispatch(name, fd, target, flag):
    if not re.fullmatch("[0-9a-f]{32}", name):
        raise ValueError("bad run")
    path = RUNS / name
    with os.fdopen(int(fd), "a") as inherited:
        if not os.path.samestat(os.fstat(inherited.fileno()), (path / ".lock").stat()):
            raise RuntimeError("run lock mismatch")
        fcntl.flock(inherited, fcntl.LOCK_EX | fcntl.LOCK_NB)
        flow.run_locked(path, retry_uncertain=flag == "1", only=target)
        print(json.dumps(flow.summary(path)), flush=True)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        return

    def reply(self, code, data, mime="application/json"):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        encodings = self.headers.get("Accept-Encoding", "").lower().split(",")
        compress = code == 200 and len(data) >= 1024 and any(
            item.strip() == "gzip" for item in encodings
        )
        if compress:
            data = gzip.compress(data, compresslevel=2)
        self.send_response(code)
        if compress:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Vary", "Accept-Encoding")
        for key, value in [
            ("Content-Type", mime if mime.startswith("font/") else mime + "; charset=utf-8"),
            ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff"),
            (
                "Content-Security-Policy",
                "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'none'",
            ),
            ("Referrer-Policy", "no-referrer"),
            ("Content-Length", str(len(data))),
        ]:
            self.send_header(key, value)
        try:
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError) as exc:
            self.close_connection = True
            print(
                f"client closed before response: {type(exc).__name__}",
                file=sys.stderr,
                flush=True,
            )

    def do_POST(self):
        self.close_connection = True
        if (
            not local_request(self.headers)
            or not self.headers.get("Origin")
            or self.headers.get("X-Tal-Swarm") != "2"
            or self.headers.get_content_type() != "application/json"
            or self.headers.get("Transfer-Encoding")
            or any(
                len(self.headers.get_all(field, [])) != 1
                for field in ("Origin", "Host", "Content-Length", "X-Tal-Swarm")
            )
        ):
            return self.reply(403, dict(error="请从当前本机看板操作"))
        match = re.fullmatch(r"/api/run/([0-9a-f]{32})/(pause|resume|retry)", self.path)
        if not match:
            return self.reply(404, dict(error="操作不存在"))
        try:
            length = int(self.headers["Content-Length"])
            if not 2 <= length <= 512:
                raise ValueError("bad length")
            self.connection.settimeout(3)
            body = json.loads(self.rfile.read(length))
            status, data = control(match[1], match[2], body)
        except (ValueError, KeyError, TypeError) as err:
            print(f"control {type(err).__name__}", file=sys.stderr, flush=True)
            return self.reply(400, dict(error="操作参数或运行记录无效"))
        except RuntimeError as err:
            print(f"control {type(err).__name__}: {err}", file=sys.stderr, flush=True)
            return self.reply(409, dict(error="状态已变化或仍在执行，请刷新后再试"))
        except OSError as err:
            print(f"control {type(err).__name__}", file=sys.stderr, flush=True)
            return self.reply(503, dict(error="操作未确认，请核对最新进度"))
        return self.reply(status, data)

    def do_GET(self):
        if self.path in STATIC and loopback_host(self.headers.get("Host")):
            name, mime = STATIC[self.path]
            return self.reply(200, (WEB / name).read_bytes(), mime)
        if not local_request(self.headers):
            return self.reply(403, {"error": "denied"})
        if self.path == "/api/health":
            return self.reply(
                200,
                dict(
                    pid=os.getpid(),
                    board="tal-swarm",
                    version=4,
                    teams=True,
                    team_max_seconds=flow.project.MAX_SECONDS,
                    auto_decide=True,
                    astra_lead=True,
                    astra_lead_chat=True,
                    persistent_agents=True,
                    study_reports=True,
                    research_branches=True,
                    research_inquiry=True,
                    tal_sol_lead=True,
                    shared_findings=True,
                    dynamic_roster=True,
                    sandbox_slots=flow.sandbox.capacity(),
                    project_max_seconds=flow.project.MAX_SECONDS,
                ),
            )
        if self.path == "/api/projects":
            return self.reply(200, listing(cards=True))
        if re.fullmatch("/api/workspace/[0-9a-f]{32}", self.path):
            import workspace
            import workflow

            run = self.path.rsplit("/", 1)[-1]
            try:
                cwd = Path(flow.payload_for(RUNS / run)["cwd"])
                entries = [entry for versions in workspace.read(cwd).values()
                           for entry in versions]
                return self.reply(200, dict(project=cwd.name, items=entries,
                                            workflows=workflow.workflows(cwd)))
            except (OSError, KeyError, ValueError, TypeError) as err:
                print(f"workspace {type(err).__name__}: {run}", file=sys.stderr, flush=True)
                return self.reply(404, {"error": "unavailable"})
        if re.fullmatch("/api/scene/[0-9a-f]{32}", self.path):
            name = self.path.rsplit("/", 1)[-1]
            try:
                view = detail(name, scene=True)
                revision = flow.digest(view)
                if revision == self.headers.get("X-Scene-Revision"):
                    return self.reply(200, {"unchanged": True})
                view["revision"] = revision
                if self.headers.get("X-Scene-Preview") == "1":
                    view = board_scene.initial(view)
                data = board_scene.encode(view, self.headers.get("X-Mail-Cursor"))
            except (OSError, KeyError, ValueError, TypeError) as err:
                print(
                    f"scene {type(err).__name__}: {name}", file=sys.stderr, flush=True
                )
                return self.reply(404, {"error": "unavailable"})
            return self.reply(200, data)
        if self.path == "/api/runs":
            return self.reply(200, listing())
        if re.fullmatch("/api/lead-chat/[0-9a-f]{32}", self.path):
            path = RUNS / self.path.rsplit("/", 1)[-1]
            try:
                plan = flow.payload_for(path)["plan"]
                chat = flow.lead_chat.for_run(flow, path, plan)
                if chat and (peer := chat.peer()):
                    return self.reply(200, chat.dialogue())
            except (OSError, KeyError, ValueError, TypeError) as err:
                print(
                    f"Astra dialogue {type(err).__name__}: {path.name}", file=sys.stderr
                )
            return self.reply(404, {"error": "unavailable"})
        if re.fullmatch("/api/run/[0-9a-f]{32}", self.path):
            try:
                record = detail(self.path.rsplit("/", 1)[-1])
            except (OSError, KeyError, ValueError, TypeError) as err:
                print(f"board detail {type(err).__name__}", file=sys.stderr, flush=True)
                return self.reply(404, {"error": "unavailable"})
            return self.reply(200, record)
        self.reply(404, {"error": "not found"})


def serve():
    with ThreadingHTTPServer((HOST, PORT), Handler) as server:
        server.timeout = 1
        # This optional helper is private to the configured workspace.
        registry = BASE.parent.parent / ".agents/tools/ports/ports"
        if registry.is_file():
            try:
                subprocess.run([str(registry), "add", "--pid", str(os.getpid()), str(PORT)],
                               timeout=5, check=True)
            except (OSError, subprocess.SubprocessError) as exc:
                print(f"dashboard port registration failed: {exc}", file=sys.stderr, flush=True)
        print(f"board listening on {URL} pid={os.getpid()}", flush=True)
        while time.time() - (STATE / "lease").stat().st_mtime < WEEK:
            server.handle_request()


def alive():
    conn = http.client.HTTPConnection(HOST, PORT, timeout=1)
    try:
        conn.request("GET", "/api/health")
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"port {PORT} is occupied")
        info = json.loads(response.read())
        if info["board"] != "tal-swarm":
            raise RuntimeError("unexpected local service")
        return info["pid"]
    finally:
        conn.close()


def ensure():
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STATE / "startup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        (STATE / "lease").touch()
        log = STATE / "board.log"
        child = None
        for _ in range(50):
            try:
                pid = alive()
                return dict(url=URL, pid=pid, log=str(log))
            except ConnectionRefusedError as err:
                if child is None:
                    print(
                        f"{type(err).__name__}: starting local board", file=sys.stderr
                    )
                    with log.open("ab") as out:
                        child = subprocess.Popen(
                            [
                                "nohup",
                                sys.executable,
                                "-B",
                                str(Path(__file__).resolve()),
                                "--serve",
                            ],
                            stdin=subprocess.DEVNULL,
                            stdout=out,
                            stderr=out,
                            start_new_session=True,
                            cwd=STATE,
                        )
                elif child.poll() is not None:
                    raise RuntimeError(f"board start failed, check {log}") from err
                time.sleep(0.1)
        raise RuntimeError(f"board unavailable, check {log}")


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv) == 6 and sys.argv[1] == "--dispatch":
        dispatch(*sys.argv[2:])
    elif sys.argv[1:] == ["--serve"]:
        serve()
    elif not sys.argv[1:]:
        print(json.dumps(ensure()))
    else:
        sys.exit("Run board.py without arguments to open the local board.")
