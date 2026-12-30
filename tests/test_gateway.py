"""Public contract tests, using independent Python MCP clients and real HTTP."""

import asyncio
import json
import os
import secrets
import subprocess
import tomllib

import httpx2 as httpx
from conftest import ROOT, answers, environment, free_port
from mcp import Client, ClientSession
from mcp.client.streamable_http import streamable_http_client

REQUEST = {"state": "Please refund my last payment", "rubric": "support@1"}
WRITE_TOOLS = {
    "create_rubric",
    "edit_rubric",
    "delete_rubric",
    "add_model",
    "remove_model",
    "set_default_model",
}
EXPECTED_TOOLS = WRITE_TOOLS | {
    "get_rubric",
    "list_models",
    "list_rubrics",
    "status",
    "decide",
    "evaluate",
    "classify",
    "score",
    "batch_decide",
}
CHOICE = {"type": "choice", "instructions": "Approved?", "criteria": {"yes": "Yes", "no": "No"}}
SCORE = {"type": "score", "instructions": "Urgency?", "criteria": ["low", "high"]}
QUESTIONS = {
    "approved": CHOICE,
    "rating": SCORE,
    "billing": {"type": "noul", "instructions": "Refund?"},
}
DIRECT = {"state": {"ticket": "refund"}, "questions": QUESTIONS}


def test_version(binary):
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    assert subprocess.check_output([binary, "--version"], text=True).strip() == version
    assert f'version: "{version}"' in (ROOT / "gateway/package.blood").read_text()


async def test_url_only_discovery(url, backend):
    async with Client(url + "/mcp", read_timeout_seconds=4) as client:
        assert client.protocol_version == "2026-07-28"
        tools = (await client.list_tools()).tools
        assert {t.name for t in tools} == EXPECTED_TOOLS
        assert {t.name for t in tools if not t.annotations.read_only_hint} == WRITE_TOOLS
        assert {t.name for t in tools if t.annotations.destructive_hint} == {
            "delete_rubric",
            "remove_model",
        }
        for name in ("list_models", "list_rubrics", "status"):
            result = await client.call_tool(name, {})
            assert result.structured_content and not result.is_error
            assert json.loads(result.content[0].text) == result.structured_content
        assert not backend.calls
        result = await client.call_tool("classify", REQUEST)
        assert result.structured_content["selected"] == ["billing"]
        assert (await client.call_tool("classify", {**REQUEST, "rubric": "bad"})).is_error


async def test_handshake_and_rest_parity(url, backend):
    async with (
        httpx.AsyncClient(base_url=url, trust_env=False) as c,
        streamable_http_client(url + "/mcp", http_client=c) as streams,
        ClientSession(streams[0], streams[1], read_timeout_seconds=5) as session,
    ):
        await session.initialize()
        tools = await session.list_tools()
        assert {tool.name for tool in tools.tools} == EXPECTED_TOOLS

        async def call(name, **params):
            result = await session.call_tool(name, params)
            assert not result.is_error, result
            return result.structured_content

        for name, path in (
            ("list_models", "/v1/models"),
            ("list_rubrics", "/v1/rubrics"),
            ("status", "/health"),
        ):
            assert await call(name) == (await c.get(path)).json()
        assert not backend.calls
        direct = await call("decide", **DIRECT, model="alternate")
        assert direct["model"] == "alternate"
        assert direct["answers"]["approved"]["choice"] == "yes"
        assert direct["answers"]["rating"]["legend"] == {"0": "low", "1": "high"}
        assert "private" not in str(direct)
        assert direct["usage"] == {"input_tokens": 55}
        result = await call("classify", **REQUEST)
        assert result == (await c.post("/v1/decisions", json=REQUEST)).json()
        assert result["selected"] == ["billing"]
        assert (await call("evaluate", state=["refund"], conditions={"billing": "Refund?"}))[
            "selected"
        ] == ["billing"]
        score = await call("score", state="report", question="Urgency?", levels=["low", "high"])
        assert score["answers"]["score"]["score"] == 0.5
        payloads = [REQUEST, {**REQUEST, "threshold": 0.35}]
        batch = await call("batch_decide", requests=payloads)
        assert batch == (await c.post("/v1/decisions/batch", json=payloads)).json()
        assert [r["selected"] for r in batch["results"]] == [["billing"], ["billing", "outage"]]
        for path, headers, body in backend.calls:
            assert path == "/v1/systemone"
            assert "Authorization" not in headers
            assert headers["Connection"].lower() == "close"
            assert set(body) == {"model", "questions", "state"}


async def test_optional_access_controls(start, backend, tmp_path):
    token = secrets.token_urlsafe(32)
    path = tmp_path / "token"
    path.write_text(token + "\n")
    url = start(TOKEN_FILE=path, PUBLIC_HOST="gateway.test:8443", TAILSCALE_USER="tester")
    async with httpx.AsyncClient(base_url=url, trust_env=False) as c:
        assert (await c.get("/health")).status_code == 403
        c.headers["Tailscale-User-Login"] = "tester"
        for route in ["/health", "/v1/models", "/v1/rubrics", "/mcp", "/v1/decisions"]:
            assert (await c.get(route)).status_code == 401
        c.headers["Authorization"] = "Bearer " + token
        assert (await c.get("/health", headers={"Host": "gateway.test:8443"})).status_code == 200
        assert (
            await c.get("/health", headers={"Origin": "https://example.org"})
        ).status_code == 403
        assert (await c.get("/health", headers={"Host": "example.org"})).status_code == 403
        assert not backend.calls
        assert (await c.post("/v1/decisions", json=REQUEST)).status_code == 200
        assert "Authorization" not in backend.calls[0][1]
        assert "Tailscale-User-Login" not in backend.calls[0][1]


async def test_request_limits_and_defaults(url, backend):
    async with httpx.AsyncClient(base_url=url, trust_env=False) as c:
        assert (await c.get("/mcp")).status_code == 405
        assert (await c.get("/health")).headers["cache-control"] == "no-store"
        assert (await c.get("/health", headers={"Host": "evil.test"})).status_code == 403
        assert (await c.get("/health", headers={"Origin": "null"})).status_code == 403
        assert (await c.post("/mcp", content=b"data")).status_code == 415
        assert (await c.post("/v1/decisions", json={"state": "x" * 2**20})).status_code == 413
        for payload in [
            {},
            {"state": "hello"},
            {**REQUEST, "threshold": 1.1},
            {**REQUEST, "threshold": True},
            {**REQUEST, "model": "unknown"},
            {**REQUEST, "rubric": "support@99"},
            {**REQUEST, "state": []},
            {**REQUEST, "state": {}},
            {**REQUEST, "state": ""},
            {**REQUEST, "state": "x" * 16001},
            {**REQUEST, "questions": QUESTIONS},
            {**DIRECT, "questions": {}},
            {**DIRECT, "questions": {".bad": CHOICE}},
            {**DIRECT, "questions": {"x": {**CHOICE, "criteria": ["a", "b"]}}},
            {**DIRECT, "questions": {"x": {**SCORE, "criteria": ["one"]}}},
            {
                **DIRECT,
                "questions": {
                    "x": {"type": "noul", "instructions": "ok", "criteria": {"yes": "y", "no": "n"}}
                },
            },
            {**REQUEST, "endpoint": "http://example.org"},
        ]:
            assert (await c.post("/v1/decisions", json=payload)).status_code == 422, payload
        for batch in ([], [REQUEST] * 17, [REQUEST, {**REQUEST, "model": "bad"}]):
            assert (await c.post("/v1/decisions/batch", json=batch)).status_code == 422
        assert not backend.calls


async def test_bad_backend_data_never_leaks(url, backend):
    async with httpx.AsyncClient(base_url=url, trust_env=False) as c:
        for status, expected in [
            (302, 502),
            (400, 422),
            (413, 422),
            (422, 422),
            (500, 502),
            (200, 502),
        ]:
            backend.reply = lambda body, status=status: (status, b"private input")
            r = await c.post("/v1/decisions", json=REQUEST)
            assert r.status_code == expected and "private input" not in r.text
        for key, change in (
            ("approved", {"choice": "other"}),
            ("approved", {"probabilities": {"yes": 1}}),
            ("approved", {"confidence": 1.1}),
            ("billing", {"noul": -0.2}),
            ("billing", {"noul": True}),
            ("billing", {"type": "choice"}),
            ("rating", {"probabilities": {"0": 0.1, "1": 0.2}}),
            ("rating", {"score": 2}),
        ):

            def invalid(body, key=key, change=change):
                reply = answers(body)
                reply["answers"][key].update(change)
                return 200, reply

            backend.reply = invalid
            assert (await c.post("/v1/decisions", json=DIRECT)).status_code == 502


async def test_queue_and_recovery(url, backend):
    backend.gate.clear()
    async with httpx.AsyncClient(base_url=url, timeout=8, trust_env=False) as c:
        tasks = [asyncio.create_task(c.post("/v1/decisions", json=REQUEST)) for _ in range(4)]
        try:
            async with asyncio.timeout(3):
                while (await c.get("/health")).json()["pending"] < 4:
                    await asyncio.sleep(0.01)
            assert len(backend.calls) == 1
            assert (await c.post("/v1/decisions", json=REQUEST)).status_code == 503
            async with Client(url + "/mcp", read_timeout_seconds=1) as client:
                assert (await client.call_tool("status", {})).structured_content["pending"] == 4
        finally:
            backend.gate.set()
            replies = await asyncio.gather(*tasks)
        assert all(r.status_code == 200 for r in replies)
        assert (await c.get("/health")).json()["pending"] == 0


async def test_timeout_releases_slot(start, backend):
    url = start(TIMEOUT_MS=150)
    async with httpx.AsyncClient(base_url=url, timeout=3, trust_env=False) as c:
        backend.gate.clear()
        assert (await c.post("/v1/decisions", json=REQUEST)).status_code == 504
        backend.gate.set()
        assert (await c.get("/health")).json()["pending"] == 0
        assert (await c.post("/v1/decisions", json=REQUEST)).status_code == 200


def test_startup_errors(binary, backend, tmp_path):
    for name in ("one", "two"):
        (tmp_path / f"{name}.json").write_bytes(
            (ROOT / "examples" / "support-v1.json").read_bytes()
        )
    for options, expected in [
        ({"RUBRICS": tmp_path}, "Duplicate"),
        ({"BIND": "0.0.0.0"}, "DECISION_BIND"),
        ({"BIND": "8.8.8.8"}, "DECISION_BIND"),
        ({"TOKEN_FILE": tmp_path / "missing"}, "DECISION_TOKEN_FILE"),
        ({"MODELS": "invalid model"}, "DECISION_MODELS"),
        ({"TIMEOUT_MS": 0}, "timeout"),
    ]:
        proc = subprocess.run(
            [binary],
            check=False,
            capture_output=True,
            text=True,
            timeout=3,
            env=environment(backend, free_port(), **options),
        )
        assert proc.returncode == 1 and expected in proc.stderr


async def test_cli_and_private_proxy_without_token(start, backend):
    url = start(
        "--bind",
        "127.0.0.1",
        "--models",
        "demo",
        "--public-host",
        "gateway.test",
        "--tailscale-user",
        "tester",
        BIND="0.0.0.0",
    )
    async with httpx.AsyncClient(base_url=url, trust_env=False) as c:
        c.headers["Host"] = "gateway.test"
        assert (await c.get("/v1/models")).status_code == 403
        c.headers["Tailscale-User-Login"] = "tester"
        assert (await c.get("/v1/models")).json() == {"models": ["demo"]}
        r = await c.post("/mcp", json={"jsonrpc": "2.0", "id": 0, "method": "tools/list"})
        assert {t["name"] for t in r.json()["result"]["tools"]} == EXPECTED_TOOLS
        assert not backend.calls


async def test_chunked_requests_and_unicode(url, backend):
    async def chunked(data):
        for i in range(0, len(data), 16384):
            yield data[i : i + 16384]

    headers = {"Content-Type": "application/json; charset=utf-8"}
    async with httpx.AsyncClient(base_url=url, trust_env=False) as c:
        request = {**REQUEST, "state": "🚤" * 16000}
        body = json.dumps(request, ensure_ascii=False).encode()
        result = await c.post("/v1/decisions", content=chunked(body), headers=headers)
        assert result.status_code == 200 and backend.calls[0][2]["state"] == request["state"]
        huge = chunked(b" " * (2**20 + 1))
        assert (await c.post("/v1/decisions", content=huge, headers=headers)).status_code == 413
        assert len(backend.calls) == 1


async def test_mcp_bad_args_and_batch_preflight(url, backend):
    async with Client(url + "/mcp", read_timeout_seconds=3) as client:
        for name, args in [
            ("classify", DIRECT),
            ("decide", REQUEST),
            ("evaluate", {"state": "test", "conditions": {}}),
            ("score", {"state": "test", "question": "Valid?", "levels": ["one"]}),
            ("batch_decide", {"requests": [REQUEST, {**REQUEST, "rubric": "unknown@1"}]}),
        ]:
            assert (await client.call_tool(name, args)).is_error
        assert not backend.calls


async def managed(client, tool, **args):
    result = await client.call_tool(tool, args)
    assert not result.is_error, result
    assert json.loads(result.content[0].text) == result.structured_content
    return result.structured_content


async def test_manage_rubrics_and_models(start, backend, tmp_path):
    state = tmp_path / "gateway.json"
    seed = tmp_path / "support.json"
    seed.write_bytes((ROOT / "examples" / "support-v1.json").read_bytes())
    original = json.loads(seed.read_text())
    new = {"name": "review", "version": 1, "description": "Review", "questions": QUESTIONS}
    url = start(RUBRICS=tmp_path, STATE_FILE=state)
    async with (
        Client(url + "/mcp") as client,
        httpx.AsyncClient(base_url=url, trust_env=False) as c,
    ):
        assert await managed(client, "get_rubric", rubric="support@1") == original
        assert await managed(client, "create_rubric", **new) == {**new, "threshold": 0.5}
        edited = await managed(
            client, "edit_rubric", rubric="support@1", version=2, threshold=0, questions=QUESTIONS
        )
        assert edited == {**original, "version": 2, "threshold": 0, "questions": QUESTIONS}
        assert await managed(client, "get_rubric", rubric="support@1") == original
        await managed(client, "delete_rubric", rubric="support@1")
        await managed(client, "add_model", model="demo")
        await managed(client, "set_default_model", model="demo")
        await managed(client, "remove_model", model="alternate")
        assert not backend.calls
        for name, path in [("list_models", "/v1/models"), ("list_rubrics", "/v1/rubrics")]:
            assert await managed(client, name) == (await c.get(path)).json()
        result = await managed(client, "classify", state="test", rubric="support@2")
        assert result["threshold"] == 0 and result["model"] == "demo"
        assert backend.calls[-1][2]["questions"] == QUESTIONS
        assert (await c.post("/v1/decisions", json=REQUEST)).status_code == 422
        assert (
            await c.post("/v1/decisions", json={**DIRECT, "model": "alternate"})
        ).status_code == 422

    assert json.loads(seed.read_text()) == original
    async with Client(start("--state-file", str(state), RUBRICS=tmp_path) + "/mcp") as client:
        assert await managed(client, "list_models") == {"models": ["demo", "local"]}
        rubrics = (await managed(client, "list_rubrics"))["rubrics"]
        assert {r["id"] for r in rubrics} == {"review@1", "support@2"}
        assert await managed(client, "get_rubric", rubric="support@2") == edited
        await managed(client, "delete_rubric", rubric="review@1")
        assert (await client.call_tool("get_rubric", {"rubric": "review@1"})).is_error


async def test_management_rejections_leave_state_intact(start, tmp_path, backend):
    state = tmp_path / "gateway.state"
    async with Client(start(STATE_FILE=state) + "/mcp") as client:
        old = await managed(client, "get_rubric", rubric="support@1")
        await managed(client, "remove_model", model="alternate")
        saved = state.read_bytes()
        if os.name == "posix":
            assert state.stat().st_mode & 0o077 == 0
        for name, args in [
            ("create_rubric", old),
            ("create_rubric", {**old, "version": 0}),
            ("create_rubric", {**old, "name": "../bad"}),
            ("create_rubric", {**old, "version": 2, "questions": {}}),
            *(
                ("edit_rubric", {"rubric": "support@1", "version": 2, key: None})
                for key in ("threshold", "description", "questions")
            ),
            ("edit_rubric", {"rubric": "support@1", "version": 1, "threshold": 0}),
            ("edit_rubric", {"rubric": "support@1", "version": 2, "threshold": -1}),
            ("edit_rubric", {"rubric": "support@1", "version": 2, "questions": {"x": {}}}),
            ("edit_rubric", {"rubric": "unknown@1", "version": 2}),
            ("delete_rubric", {"rubric": "support"}),
            ("add_model", {"model": "local"}),
            ("add_model", {"model": "bad id"}),
            ("remove_model", {"model": "local"}),
            ("remove_model", {"model": "unknown"}),
            ("set_default_model", {"model": "unknown"}),
        ]:
            assert (await client.call_tool(name, args)).is_error, (name, args)
        assert saved == state.read_bytes()
        assert await managed(client, "get_rubric", rubric="support@1") == old
        assert await managed(client, "list_models") == {"models": ["local"]}
        assert not backend.calls


async def test_management_write_failure(start, tmp_path):
    url = start(STATE_FILE=tmp_path / "missing" / "gateway.state")
    async with Client(url + "/mcp") as client:
        assert (await client.call_tool("add_model", {"model": "new"})).is_error
        assert (await client.call_tool("delete_rubric", {"rubric": "support@1"})).is_error
        assert await managed(client, "list_models") == {"models": ["local", "alternate"]}
        assert await managed(client, "get_rubric", rubric="support@1")


async def test_concurrent_management_and_batch_snapshot(start, tmp_path, backend):
    seed = tmp_path / "support.json"
    seed.write_bytes((ROOT / "examples" / "support-v1.json").read_bytes())
    url = start(RUBRICS=tmp_path)
    async with (
        Client(url + "/mcp") as client,
        httpx.AsyncClient(base_url=url, trust_env=False) as c,
    ):
        backend.gate.clear()
        batch = asyncio.create_task(c.post("/v1/decisions/batch", json=[REQUEST, REQUEST]))
        try:
            async with asyncio.timeout(3):
                while not backend.calls:
                    await asyncio.sleep(0.01)
                await asyncio.gather(
                    managed(client, "delete_rubric", rubric="support@1"),
                    managed(client, "set_default_model", model="alternate"),
                    *(managed(client, "add_model", model=f"m{i}") for i in range(4)),
                )
        finally:
            backend.gate.set()
            response = await batch
        assert [r["model"] for r in response.json()["results"]] == ["local", "local"]
        assert (await c.get("/v1/rubrics")).json() == {"rubrics": []}
        models = (await c.get("/v1/models")).json()["models"]
        assert models[0] == "alternate" and set(models[1:]) == {"local", "m0", "m1", "m2", "m3"}
        saved = json.loads((tmp_path / ".decision-mcp.state").read_bytes())
        assert saved["models"] == models and saved["rubrics"] == {"support@1": None}


async def test_management_boundaries(start, tmp_path):
    deep = "x"
    for _ in range(124):
        deep = {"x": deep}
    rubric = {
        "name": "deep",
        "version": 1,
        "description": "Deep instructions",
        "questions": {"q": {"type": "noul", "instructions": deep}},
    }
    (tmp_path / "deep.json").write_text(json.dumps(rubric))
    url = start(RUBRICS=tmp_path, MODELS="local,alternate,local")
    async with Client(url + "/mcp") as client:
        assert await managed(client, "list_models") == {"models": ["local", "alternate"]}
        result = await client.call_tool("edit_rubric", {"rubric": "deep@1", "version": 2})
        assert result.is_error and not (tmp_path / ".decision-mcp.state").exists()
        args = {**rubric, "name": "r" * 96, "version": 2**64 - 1, "questions": QUESTIONS}
        published = await managed(client, "create_rubric", **args)
        key = f"{args['name']}@{args['version']}"
        assert await managed(client, "get_rubric", rubric=key) == published
        schema = next(
            t.input_schema for t in (await client.list_tools()).tools if t.name == "get_rubric"
        )
        assert schema["properties"]["rubric"]["maxLength"] >= len(key)
