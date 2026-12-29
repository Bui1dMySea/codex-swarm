"""Agents SDK adapter for role-scoped TAL Responses sessions, never the desktop client."""

import asyncio
import fcntl
import ipaddress
import json
import subprocess
import sys
import time
import tomllib
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import swarm_sessions
import public_api

from swarm_paths import BASE, settings
LIB = BASE / "tal-swarm-runtime/sdk-0.30.0"
if (LIB / "agents").is_dir():
    sys.path.insert(0, str(LIB))
else:
    from importlib.metadata import version
    if version("openai-agents") != "0.30.0" or version("openai") != "3.76.1":
        raise RuntimeError("Install the pinned requirements-sdk.txt dependencies")
import httpx2
from agents import (
    Agent,
    ModelSettings,
    OpenAIResponsesModel,
    RunConfig,
    Runner,
    SQLiteSession,
)
from agents import Model, ModelResponse, Usage
from openai.types.responses import ResponseOutputMessage, ResponseOutputText
from agents.agent_output import AgentOutputSchemaBase
from openai import AsyncOpenAI
from openai.types.shared import Reasoning

HOST = settings.get("tal_direct_host", "unconfigured.invalid")
URL = "http://" + HOST + "/token-plan/v1"
RUNTIME = "agents-sdk-0.30"
WINDOW = 128000


def address():
    for ns in settings.get("tal_nameservers", []):
        proc = subprocess.run(
            [
                "/usr/bin/dig",
                "+tcp",
                "+time=2",
                "+tries=1",
                "+short",
                "@" + ns,
                HOST + ".",
                "A",
            ],
            capture_output=True,
            text=True,
            timeout=6,
        )
        for line in proc.stdout.splitlines():
            if (
                proc.returncode == 0
                and line.startswith("10.")
                and ipaddress.ip_address(line).is_private
            ):
                return line
    raise ConnectionError("No direct TAL cluster address")


class Direct(httpx2.AsyncHTTPTransport):
    async def handle_async_request(self, request):
        if request.method != "POST" or str(request.url) != URL + "/responses":
            raise ValueError("TAL endpoint mismatch")
        request.url = request.url.copy_with(host=await asyncio.to_thread(address))
        return await super().handle_async_request(request)


class CheckedResponses(OpenAIResponsesModel):
    async def _fetch_response(self, *args, **kwargs):
        response = await super()._fetch_response(*args, **kwargs)
        if response.model.replace(".", "-") != self.model.replace(".", "-"):
            raise RuntimeError("Responses model mismatch")
        self.counts = response.usage
        return response


class Wire(AgentOutputSchemaBase):
    """Pass the existing per-action schema through to Responses. Validate actions in owner."""

    def __init__(self, schema):
        self.schema = schema

    def is_plain_text(self):
        return False

    def name(self):
        return "decision"

    def json_schema(self):
        return self.schema

    def is_strict_json_schema(self):
        return True

    def validate_json(self, json_str):
        if not isinstance(json.loads(json_str), dict):
            raise ValueError("expected a decision object")
        return json_str


def connection(source):
    if source == public_api.SOURCE:
        return public_api.BASE_URL, public_api.key(), httpx2.AsyncHTTPTransport(trust_env=False)
    if source != "tal":
        raise ValueError("unsupported Responses transport")
    config = tomllib.loads((BASE.parent / "config.toml").read_text())[
        "model_providers"
    ]["tal"]
    auth = config["auth"]
    if config["base_url"] != URL or auth["command"] != "echo" or len(auth["args"]) != 1:
        raise ValueError("unexpected TAL configuration")
    return URL, auth["args"][0].strip(), Direct()


async def request(session, instructions, text, schema):
    model = session.data["scope"]["model"]
    segment = session.data.get("segment", session.tid)
    if len(segment) != 32 or not segment.isalnum():
        raise ValueError("invalid segment")
    db = session.cwd / ("history-" + segment + ".sqlite")
    if db.is_symlink() or (session.data.get("history_items") and not db.is_file()):
        raise ValueError("SDK history unavailable")
    memory = SQLiteSession(session.tid, str(db))
    try:
        url, secret, transport = connection(session.data["scope"]["modelProvider"])
        async with AsyncOpenAI(
            base_url=url,
            api_key=secret,
            max_retries=0,
            http_client=httpx2.AsyncClient(
                transport=transport,
                trust_env=False,
                follow_redirects=False,
                timeout=None,
            ),
        ) as client:
            # GPT-6.2 top-level instructions sit AFTER the eligible prefix.
            # Keep role policy at the front; append changes only when necessary.
            prompt = []
            if session.data.get("rules_digest") != swarm_sessions.digest(instructions):
                prompt.append(dict(role="developer", content=instructions))
            prompt.append(dict(role="user", content=text))
            provider = CheckedResponses(model, client)
            body = {"prompt_cache_key": session.tid}
            if session.data.get("json_actions") and not schema:
                body["text"] = {"format": {"type": "json_object"}}
            answer = await run_turn(
                session,
                prompt,
                provider,
                schema,
                memory,
                ModelSettings(
                    store=False,
                    reasoning=Reasoning(
                        effort=session.data["scope"]["reasoningEffort"]
                    ),
                    extra_body=body,
                    response_include=["reasoning.encrypted_content"],
                ),
            )
            u = provider.counts
            if not isinstance(answer, str) or not answer.strip():
                raise RuntimeError("empty Responses answer")
            sample = None
            if (
                u
                and u.input_tokens_details
                and u.input_tokens_details.cached_tokens is not None
            ):
                sample = dict(
                    inputTokens=u.input_tokens,
                    outputTokens=u.output_tokens,
                    totalTokens=u.total_tokens,
                    cachedInputTokens=u.input_tokens_details.cached_tokens,
                )
            return answer, sample, len(await memory.get_items())
    finally:
        memory.close()


@contextmanager
def conversation(folder, model, instructions, timeout, turn_timeout, *, provider="tal", effort="max"):
    if provider == public_api.SOURCE:
        if model != public_api.MODEL or effort not in ("medium", "low"):
            raise ValueError("unsupported OpenAI API route")
    elif (provider, model, effort) != ("tal", "gpt-6.2-sol", "max"):
        raise ValueError("unsupported TAL SDK route")
    deadline = time.monotonic() + timeout
    if folder.resolve() != folder or not folder.is_relative_to(BASE / "tal-swarm-runs"):
        raise ValueError("invalid SDK folder")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (folder / ".sdk.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        s = swarm_sessions.Thread(folder, provider, model, effort)
        if s.tid:
            if (
                s.data.get("runtime") != RUNTIME
                or not s.data["valid"]
                or len(s.tid) != 32
                or not s.tid.isalnum()
            ):
                raise RuntimeError("unconfirmed or incompatible SDK session")
            s.data["resumes"] += 1
        else:
            root = folder.parent if folder.name == ".owner" else folder.parent.parent
            marker = root / ".sdk-sources.json"
            if marker.is_symlink():
                raise ValueError("invalid SDK source binding")
            config = json.loads(marker.read_text()) if marker.is_file() else {}
            context = config.get("responses_context", "full")
            if context not in ("full", "dialogue"):
                raise ValueError("invalid Responses context")
            s.tid = uuid4().hex
            s.data.update(
                runtime=RUNTIME,
                dialogue_only=context == "dialogue",
                thread_id=s.tid,
                json_actions="每轮只输出一个 JSON 对象" in instructions,
            )

        def prepare():
            if s.needs_compact:
                # Preserve the complete previous segment. Existing callers rebuild
                # their authoritative snapshot when incremental is false.
                s.data.setdefault("segments", []).append(s.data.get("segment", s.tid))
                s.data.pop("rules_digest", None)
                s.data.update(
                    segment=uuid4().hex,
                    refresh=True,
                    context=0,
                    history_items=0,
                    compactions=s.data["compactions"] + 1,
                )

        def ask(text, *, output_schema=None, cursor=None):
            remaining = min(deadline - time.monotonic(), turn_timeout or timeout)
            if remaining <= 0:
                raise TimeoutError("Responses SDK budget exhausted")
            turn = uuid4().hex
            start = time.time()
            s.begin()
            try:
                answer, usage, count = asyncio.run(
                    asyncio.wait_for(
                        request(s, instructions, text, output_schema), remaining
                    )
                )
            except Exception as exc:
                raise RuntimeError(
                    f"{provider} SDK unconfirmed turn: " + type(exc).__name__
                ) from None
            s.data.update(history_items=count)
            s.data["rules_digest"] = swarm_sessions.digest(instructions)
            if usage and usage["inputTokens"]:
                s.samples[turn] = dict(last=usage, modelContextWindow=WINDOW)
            s.finish(turn, success=True, delta=ask.delta, cursor=cursor)
            return dict(
                provider=provider,
                model=model,
                thread=s.tid,
                reasoning_effort=effort,
                started=start,
                ended=time.time(),
                answer=answer,
                tokens=usage["totalTokens"] if usage else None,
            )

        ask.session = s
        ask.prepare = prepare
        ask.delta = False
        yield ask


# Codex holds the authoritative history and validates login, sandbox and route.
# Keep exactly one copy. Runner handles the Agent turn and typed final output.


class CodexModel(Model):
    def __init__(self, execute, session):
        self.execute = execute
        self.session = session
        self.called = False

    async def get_response(
        self,
        system_instructions,
        input,
        model_settings,
        tools,
        output_schema,
        handoffs,
        tracing,
        **kwargs,
    ):
        if (
            self.called
            or tools
            or handoffs
            or system_instructions
            or any(
                kwargs.get(k)
                for k in ("previous_response_id", "conversation_id", "prompt")
            )
        ):
            raise RuntimeError("unexpected SDK action on a scoped Codex thread")
        self.called = True
        if not isinstance(input, str):
            if len(input) != 1 or input[0].get("role") != "user":
                raise ValueError("unexpected SDK history")
            input = input[0]["content"]
        if not isinstance(input, str):
            raise ValueError("text required")
        text = await self.execute(input)
        if not isinstance(text, str) or not text.strip():
            raise ValueError("empty Codex reply")
        data = self.session.data
        counts = data.get("last_usage") if data["metered"] == data["turns"] else None
        usage = Usage(requests=1)
        if counts:
            usage.input_tokens = counts["inputTokens"]
            usage.output_tokens = counts["outputTokens"]
            usage.total_tokens = counts["totalTokens"]
            usage.input_tokens_details.cached_tokens = counts["cachedInputTokens"]
        message = ResponseOutputMessage(
            id="msg_" + uuid4().hex,
            type="message",
            role="assistant",
            status="completed",
            content=[ResponseOutputText(type="output_text", text=text, annotations=[])],
        )
        return ModelResponse(output=[message], usage=usage, response_id=None)

    def stream_response(self, *args, **kwargs):
        raise RuntimeError("streaming not enabled for scoped Codex threads")


def dialogue_input(history, incoming):
    """Keep full SQLite receipts. Only trim completed, standalone chat turns on the wire."""
    if (
        not history
        or history[-1].get("role") != "assistant"
        or any(
            item.get("type", "message") not in ("message", "reasoning")
            for item in history + incoming
        )
    ):
        return history + incoming
    return [item for item in history if item.get("type") != "reasoning"] + incoming


async def run_turn(session, prompt, model, schema=None, memory=None, settings=None):
    """One constrained SDK turn for every role. History belongs to one transport."""
    scope = session.data["scope"]
    source = scope["modelProvider"]
    if source not in ("openai", "tal", public_api.SOURCE):
        raise ValueError("unsupported source")
    if isinstance(model, CodexModel):
        if source == public_api.SOURCE or memory is not None or model.session is not session:
            raise ValueError("Codex session mismatch")
        session.data["runtime"] = "agents-sdk-codex-0.30"
    elif source not in ("tal", public_api.SOURCE) or memory is None or not isinstance(model, CheckedResponses):
        raise ValueError("invalid SDK transport")
    agent = Agent(
        name=source,
        model=model,
        output_type=Wire(schema) if schema else None,
        model_settings=settings or ModelSettings(),
    )
    def session_input(history, incoming):
        # Validate the exact history loaded by the SDK before any network call.
        if len(history) != session.data.get("history_items", 0):
            raise ValueError("SDK history inconsistent")
        if session.data.get("dialogue_only"):
            return dialogue_input(history, incoming)
        return history + incoming

    result = await Runner.run(
        agent,
        prompt,
        session=memory,
        max_turns=1,
        run_config=RunConfig(
            tracing_disabled=True,
            session_input_callback=session_input if memory is not None else None,
        ),
    )
    return result.final_output


async def codex_turn(session, text, execute, schema=None):
    return await run_turn(session, text, CodexModel(execute, session), schema)
