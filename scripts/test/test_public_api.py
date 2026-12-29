"""Run the real SDK and scheduler with a local Responses transport, no API charge."""
import json
from pathlib import Path
from uuid import uuid4

import pytest
import board
import flow
import pool
import public_api
import sdk_worker as sdk


def plan():
    raw = json.loads((Path(__file__).resolve().parents[2] / "examples/openai.json").read_text())
    raw["leads"] = raw["leads"][:1]
    return raw


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(flow, "RUNS", tmp_path / "tal-swarm-runs")
    monkeypatch.setattr(board, "RUNS", flow.RUNS)
    monkeypatch.setattr(sdk, "BASE", tmp_path)
    monkeypatch.setattr(board, "ensure", lambda: None)
    monkeypatch.setattr(public_api, "_key", None)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(pool.astra, "invoke", lambda *a, **kw: pytest.fail("desktop"))
    monkeypatch.setattr(pool.swarm, "conversation", lambda *a, **kw: pytest.fail("TAL"))
    return Path.cwd()


def test_no_ambient_switch_or_missing_key_mutation(isolated, monkeypatch):
    raw = plan()
    assert pool.command(isolated, raw, action="dry")["member"].startswith("openai_api/")
    with pytest.raises(ValueError, match="API Key"):
        pool.command(isolated, raw)
    assert not flow.RUNS.exists()
    key = pool.command(isolated, raw, action="pause")["id"]
    with pytest.raises(ValueError, match="API Key"):
        pool.command(isolated, key=key, action="resume")
    assert pool.read(flow.RUNS / key)["paused"]
    tal = dict(raw["leads"][0], source="tal", model="flash", id="other", name="乙")
    raw["leads"].append(tal)
    with pytest.raises(ValueError, match="cannot mix"):
        pool.validate(raw)
    raw["leads"] = [tal]
    monkeypatch.setenv("OPENAI_API_KEY", "unused")
    assert pool.command(isolated, raw, action="dry")["member"] == "tal/flash/max"


def test_public_team(isolated, monkeypatch, capsys):
    sent = []
    secret = "fixture-" + uuid4().hex
    monkeypatch.setenv("OPENAI_API_KEY", secret)
    monkeypatch.setenv("OPENAI_BASE_URL", "https://untrusted.invalid/v1")
    monkeypatch.setattr(pool.native, "run", lambda *a, **kw: pytest.fail("host execution"))

    def respond(req):
        assert str(req.url) == "https://api.openai.com/v1/responses"
        assert req.headers["authorization"] == "Bearer " + secret
        data = json.loads(req.content)
        assert data["model"] == public_api.MODEL and data["store"] is False
        assert secret not in str(data)
        sent.append(data)
        actor = json.loads(data["input"][1]["content"])
        member = actor["you"] == "helper"
        if member:
            text = "/done 可用随机分组。"
        elif len(sent) == 1:
            text = '{"action":"hire","to":"helper","text":"【晴天】设计分组"}'
        elif len(sent) == 2 or not any('可用随机分组' in str(m) for m in data["input"]):
            text = '{"action":"wait","to":"helper","text":"等待分组建议"}'
        else:
            text = "/done 采用随机分组。"
        return sdk.httpx2.Response(200, json=dict(
            id="resp_" + uuid4().hex, object="response", status="completed",
            model=public_api.MODEL, created_at=1, output=[dict(
                type="message", role="assistant", id="msg_" + uuid4().hex, status="completed",
                content=[dict(type="output_text", text=text, annotations=[])])],
            usage=dict(input_tokens=100, output_tokens=10, total_tokens=110,
                       input_tokens_details=dict(cached_tokens=50),
                       output_tokens_details=dict(reasoning_tokens=0))))

    monkeypatch.setattr(sdk.httpx2, "AsyncHTTPTransport",
                        lambda **kw: sdk.httpx2.MockTransport(respond))
    result = pool.command(isolated, plan())
    assert result["handoff"], (result["agents"], len(sent))
    assert result["agents"]["helper"]["owner"] == "river"
    assert set(result["sessions"]) == {"helper", "river"}
    for stats in result["sessions"].values():
        assert stats["provider"] == "openai_api" and stats["usage"]["cachedInputTokens"] > 0
    assert len({s["prompt_cache_key"] for s in sent}) == 2
    assert result["sessions"]["river"]["resumes"] > 0
    assert board.detail(result["id"], scene=True)["agents"]["river"]["result"] == "采用随机分组。"
    assert secret not in str(capsys.readouterr())
    assert secret not in json.dumps(result)
    for file in (flow.RUNS / result["id"]).rglob("*"):
        if file.is_file():
            assert secret.encode() not in file.read_bytes()


def test_api_failure_never_logs_key_or_retries(isolated, monkeypatch, capsys, caplog):
    secret = "fixture-" + uuid4().hex
    seen = []
    public_api.configure(secret)

    def deny(req):
        seen.append(req.url)
        return sdk.httpx2.Response(401, json={"error": {"message": "bad auth " + secret}})

    monkeypatch.setattr(sdk.httpx2, "AsyncHTTPTransport",
                        lambda **kw: sdk.httpx2.MockTransport(deny))
    result = pool.command(isolated, plan())
    assert len(seen) == 1
    assert not result["handoff"] and result["agents"]["river"]["state"] == "uncertain"
    assert secret not in caplog.text + str(capsys.readouterr()) + json.dumps(result)


def test_public_never_executes_code(isolated, monkeypatch):
    from contextlib import contextmanager
    from types import SimpleNamespace

    @contextmanager
    def fake(*args, **kwargs):
        def turn(*args, **kwargs):
            return dict(provider=public_api.SOURCE, model=public_api.MODEL,
                        reasoning_effort="low", thread="fixed",
                        answer='{"action":"experiment","to":"","text":"print(1)"}')
        turn.prepare = lambda: None
        turn.session = SimpleNamespace(tid="fixed", evidence=lambda p: (dict(mode="snapshot"), {}))
        yield turn

    monkeypatch.setattr(sdk, "conversation", fake)
    monkeypatch.setattr(pool.native, "run", lambda *a, **kw: pytest.fail("host execution"))
    key = pool.command(isolated, plan(), action="pause")["id"]
    path = flow.RUNS / key
    _, result = pool.ask(path, flow.payload_for(path)["plan"], pool.read(path), "river")
    assert result["ok"] is False and "未执行" in result["output"]


def test_fresh_checkout_board_creates_state(tmp_path, monkeypatch):
    state = tmp_path / ".codex" / "dual-source" / "tal-swarm-board"
    monkeypatch.setattr(board, "STATE", state)
    monkeypatch.setattr(board, "alive", lambda: 42)
    assert board.ensure()["pid"] == 42
    assert (state / "lease").is_file()
