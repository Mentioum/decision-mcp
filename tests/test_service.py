import asyncio
import json
import secrets
from pathlib import Path

import httpx2 as httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from decision_mcp.app import LIMIT, create_app
from decision_mcp.engine import Decision, DecisionError, Engine, load_rubrics

HOST = "localhost:8188"
URL = f"http://{HOST}"
TOKEN = secrets.token_urlsafe(32)
AUTH = {"Authorization": f"Bearer {TOKEN}"}
REQUEST = {"state": "Please refund my last payment", "rubric": "support@1"}


def make_server(handler, login=None):
    rubrics = load_rubrics(Path(__file__).parents[1] / "examples")
    engine = Engine(8080, ["local"], rubrics, httpx.MockTransport(handler))
    return create_app(engine, TOKEN, [HOST], login)


def reply(request):
    assert str(request.url) == "http://127.0.0.1:8080/v1/systemone"
    assert "authorization" not in request.headers
    assert request.headers["connection"] == "close"
    body = json.loads(request.content)
    assert set(body) == {"model", "questions", "state"}
    assert body["model"] == "local"
    answers = {}
    for name, question in body["questions"].items():
        kind = question["type"]
        if kind == "noul":
            answers[name] = {"type": kind, "noul": 0.65 if name == "billing" else 0.35}
        elif kind == "choice":
            answers[name] = {
                "type": kind,
                "choice": "yes",
                "confidence": 0.8,
                "probabilities": {"yes": 0.9, "no": 0.1},
            }
        else:
            answers[name] = {
                "type": kind,
                "score": 0.5,
                "confidence": 0.1,
                "probabilities": {"0": 0.5, "1": 0.5},
            }
    return httpx.Response(200, json={"answers": answers, "usage": {"input_tokens": 55}})


def client(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url=URL, headers=AUTH)


async def test_auth_and_discovery_never_call_model():
    app = make_server(lambda _: pytest.fail("Unexpected inference"), login="tester")
    async with client(app) as c:
        assert (await c.get("/health")).status_code == 403
        c.headers["Tailscale-User-Login"] = "tester"
        for path in ["/health", "/v1/models", "/v1/rubrics", "/mcp", "/v1/decisions"]:
            assert (await c.get(path, headers={"Authorization": ""})).status_code == 401
        assert (
            await c.get("/health", headers={"Origin": "https://example.org"})
        ).status_code == 403
        assert (await c.get("/health", headers={"Host": "example.org"})).status_code == 403
        assert (await c.get("/health")).json()["pending"] == 0
        assert (await c.get("/v1/models")).json() == {"models": ["local"]}
        assert (await c.get("/v1/rubrics")).json()["rubrics"][0]["id"] == "support@1"
        assert (await c.post("/v1/decisions", json={"state": "x" * LIMIT})).status_code == 413
        assert (await c.post("/mcp", content=b"data")).status_code == 415


async def test_validation_and_batch():
    async with client(make_server(reply)) as c:
        for payload in [
            {},
            {"state": "hello"},
            {**REQUEST, "threshold": 1.1},
            {**REQUEST, "model": "unknown"},
            {**REQUEST, "rubric": "support@99"},
            {**REQUEST, "questions": {}},
            {"state": "x", "questions": {"label": {"type": "choice", "instructions": "pick"}}},
            {**REQUEST, "endpoint": "http://example.org"},
        ]:
            assert (await c.post("/v1/decisions", json=payload)).status_code == 422
        result = await c.post("/v1/decisions/batch", json=[REQUEST, {**REQUEST, "threshold": 0.35}])
        assert [x["selected"] for x in result.json()["results"]] == [
            ["billing"],
            ["billing", "outage"],
        ]
        assert result.headers["cache-control"] == "no-store"
        assert (await c.post("/v1/decisions/batch", json=[REQUEST] * 17)).status_code == 422


@pytest.mark.parametrize("status,code", [(302, 502), (400, 422), (500, 502), (200, 502)])
async def test_no_backend_error_leaks(status, code):
    app = make_server(
        lambda _: httpx.Response(status, json={"answers": {}, "message": "private input"})
    )
    async with client(app) as c:
        r = await c.post("/v1/decisions", json=REQUEST)
        assert r.status_code == code
        assert "private input" not in r.text


async def test_mcp_streamable_http_parity():
    calls = []

    def backend(request):
        calls.append(request)
        return reply(request)

    app = make_server(backend)
    async with (
        app.app.router.lifespan_context(app.app),
        client(app) as c,
        streamable_http_client(URL + "/mcp", http_client=c) as streams,
        ClientSession(streams[0], streams[1], read_timeout_seconds=5) as session,
    ):
        await session.initialize()
        tools = await session.list_tools()
        assert {tool.name for tool in tools.tools} == {
            "list_models",
            "list_rubrics",
            "status",
            "decide",
            "evaluate",
            "classify",
            "score",
            "batch_decide",
        }

        async def call(name, **params):
            result = await session.call_tool(name, params)
            assert not result.is_error, result
            return result.structured_content

        for name in ("list_models", "list_rubrics", "status"):
            assert await call(name)
        assert not calls
        result = await call("classify", **REQUEST)
        assert result == (await c.post("/v1/decisions", json=REQUEST)).json()
        assert result["selected"] == ["billing"]
        assert (
            await call("evaluate", state={"ticket": "refund"}, conditions={"billing": "Refund?"})
        )["selected"] == ["billing"]
        assert (await call("score", state="report", question="Urgency?", levels=["low", "high"]))[
            "answers"
        ]["score"]["score"] == 0.5
        choice = {
            "type": "choice",
            "instructions": "Approved?",
            "criteria": {"yes": "Yes", "no": "No"},
        }
        assert (await call("decide", state="ok", questions={"ok": choice}))["answers"]["ok"][
            "choice"
        ] == "yes"
        assert len((await call("batch_decide", requests=[REQUEST, REQUEST]))["results"]) == 2
        assert (await session.call_tool("classify", {**REQUEST, "rubric": "bad"})).is_error


async def test_queue_limit_and_cleanup():
    gate = asyncio.Event()

    async def wait(request):
        await gate.wait()
        return reply(request)

    engine = Engine(8080, ["local"], load_rubrics(Path("examples")), httpx.MockTransport(wait))
    decision = Decision(**REQUEST)
    running = [asyncio.create_task(engine.decide(decision)) for _ in range(4)]
    await asyncio.sleep(0)
    with pytest.raises(DecisionError, match="queue"):
        await engine.decide(decision)
    gate.set()
    await asyncio.gather(*running)
    assert engine.pending == 0


def test_duplicate_version(tmp_path):
    for name in ("a", "b"):
        (tmp_path / (name + ".json")).write_bytes(Path("examples/support-v1.json").read_bytes())
    with pytest.raises(ValueError, match="Duplicate"):
        load_rubrics(tmp_path)
