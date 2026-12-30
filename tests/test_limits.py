"""Gateway limits across HTTP, MCP schemas, rubric loading and inference."""

import asyncio
import json
import subprocess

import httpx2 as httpx
import pytest
from conftest import environment, free_port

DEFAULTS = {
    "queue_capacity": 4,
    "max_concurrency": 1,
    "max_request_mib": 1,
    "max_batch_size": 16,
    "max_questions": 128,
    "max_text_length": 16000,
    "timeout_ms": 300000,
}
REQUEST = {"state": "refund", "rubric": "support@1"}
QUESTION = {"type": "noul", "instructions": "Yes?"}


def tool_call(tool, **arguments):
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool, "arguments": arguments},
    }


async def rpc(c, message):
    response = await c.post("/mcp", json=message)
    assert response.status_code == 200
    return response.json()["result"]


async def tools(c):
    result = await rpc(c, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    return {tool["name"]: tool for tool in result["tools"]}


async def health(c):
    return (await c.get("/health")).json()


async def wait_pending(c, count):
    async with asyncio.timeout(3):
        while (await health(c))["pending"] != count:
            await asyncio.sleep(0.01)


async def wait_for_calls(backend, count):
    async with asyncio.timeout(2):
        while len(backend.calls) < count:
            await asyncio.sleep(0.01)
        assert len(backend.calls) == count


def check_counts(status, running, waiting, available):
    assert status["running"] == running
    assert status["waiting"] == waiting
    assert status["pending"] == running + waiting
    assert status["available"] == available
    assert status["limits"]["queue_capacity"] == running + waiting + available


async def test_default_limits(url):
    async with httpx.AsyncClient(base_url=url, trust_env=False) as c:
        status = await health(c)
        assert status["limits"] == DEFAULTS
        check_counts(status, 0, 0, 4)


async def test_cli_overrides_environment(start):
    overrides = {
        "queue_capacity": 9,
        "max_concurrency": 2,
        "max_request_mib": 2047,
        "max_batch_size": 17,
        "max_questions": 150,
        "max_text_length": 20000,
        "timeout_ms": 12000,
    }
    args = [arg for k, v in overrides.items() for arg in ("--" + k.replace("_", "-"), str(v))]
    url = start(*args, **{k.upper(): 0 for k in overrides})
    async with httpx.AsyncClient(base_url=url, trust_env=False) as c:
        assert (await health(c))["limits"] == overrides


def startup_error(binary, backend, **options):
    result = subprocess.run(
        [binary],
        env=environment(backend, free_port(), **options),
        timeout=3,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    return result.stderr.lower()


@pytest.mark.parametrize(
    "key,value",
    [
        *((key, 0) for key in DEFAULTS if key != "timeout_ms"),
        ("max_concurrency", 5),
        ("queue_capacity", 2**64 - 1),
        ("max_request_mib", 2048),
        ("max_request_mib", 2**44),
        ("max_questions", 2**64),
        ("max_batch_size", -1),
        ("max_text_length", "many"),
    ],
)
def test_invalid_limit(binary, backend, key, value):
    message = startup_error(binary, backend, **{key.upper(): value})
    assert key in message.replace("-", "_")


def test_rubric_tool_name_conflicts(binary, backend, tmp_path):
    rubric = {
        "name": "review",
        "version": 1,
        "description": "Review",
        "questions": {"a": QUESTION},
        "expose_as_tool": True,
    }
    first = tmp_path / "first.json"
    first.write_text(json.dumps({**rubric, "name": "classify"}))
    assert "built-in tool classify" in startup_error(binary, backend, RUBRICS=tmp_path)
    first.write_text(json.dumps(rubric))
    (tmp_path / "second.json").write_text(json.dumps({**rubric, "version": 2}))
    assert "multiple versions exposed as review" in startup_error(binary, backend, RUBRICS=tmp_path)


def test_rubric_limits(binary, backend, tmp_path, start):
    path = tmp_path / "test.json"
    rubric = {"name": "r", "version": 1, "description": "Test", "questions": {"a": QUESTION}}
    options = {"MAX_QUESTIONS": 1, "MAX_TEXT_LENGTH": 4, "RUBRICS": tmp_path}
    for change in [
        {"description": "Tests"},
        {"questions": {"a": QUESTION, "b": QUESTION}},
        {"questions": {"a": {**QUESTION, "instructions": "Hello"}}},
    ]:
        path.write_text(json.dumps({**rubric, **change}))
        assert "rubric" in startup_error(binary, backend, **options)
    path.write_text(json.dumps(rubric))
    url = start(**options)
    with httpx.Client(base_url=url, trust_env=False) as c:
        assert c.post("/v1/decisions", json={"state": "test", "rubric": "r@1"}).status_code == 200


async def test_deleted_rubric_does_not_block_tighter_limits(start, tmp_path):
    rubric = {
        "name": "r",
        "version": 1,
        "description": "Test",
        "questions": dict.fromkeys("ab", QUESTION),
    }
    (tmp_path / "seed.json").write_text(json.dumps(rubric))
    async with httpx.AsyncClient(base_url=start(RUBRICS=tmp_path), trust_env=False) as c:
        assert not (await rpc(c, tool_call("delete_rubric", rubric="r@1")))["isError"]
    url = start(RUBRICS=tmp_path, MAX_QUESTIONS=1)
    async with httpx.AsyncClient(base_url=url, trust_env=False) as c:
        assert (await c.get("/v1/rubrics")).json() == {"rubrics": []}


async def test_live_schemas_and_validation(start, backend, tmp_path):
    url = start(RUBRICS=tmp_path, MAX_TEXT_LENGTH=4, MAX_QUESTIONS=2, MAX_BATCH_SIZE=3)
    async with httpx.AsyncClient(base_url=url, trust_env=False) as c:
        catalog = await tools(c)
        props = {k: v["inputSchema"]["properties"] for k, v in catalog.items()}
        for name in ("decide", "classify", "evaluate", "score"):
            assert props[name]["state"]["anyOf"][0]["maxLength"] == 4
        questions = props["decide"]["questions"]
        assert questions["maxProperties"] == 2
        for name in ("create_rubric", "edit_rubric"):
            assert props[name]["questions"] == questions
            assert props[name]["description"]["maxLength"] == 4
        fields = questions["additionalProperties"]["properties"]
        assert fields["instructions"]["anyOf"][0]["maxLength"] == 4
        choice, score, _ = fields["criteria"]["anyOf"]
        assert choice["maxProperties"] == 128 and choice["additionalProperties"]["maxLength"] == 4
        assert score["maxItems"] == 10 and score["items"]["maxLength"] == 4
        assert props["evaluate"]["conditions"]["maxProperties"] == 2
        assert props["evaluate"]["conditions"]["additionalProperties"]["maxLength"] == 4
        assert props["score"]["question"]["maxLength"] == 4
        assert props["score"]["levels"]["items"]["maxLength"] == 4
        batch = props["batch_decide"]["requests"]
        assert batch["maxItems"] == 3 and "3" in catalog["batch_decide"]["description"]
        assert "2" in catalog["evaluate"]["description"] and "2" in catalog["decide"]["description"]
        assert batch["items"]["properties"]["questions"] == questions
        assert batch["items"]["properties"]["state"] == props["decide"]["state"]

        state = "🚤" * 4
        good = {"state": state, "questions": {"a": QUESTION, "b": QUESTION}}
        for bad in [
            {**good, "state": state + "!"},
            {**good, "questions": dict.fromkeys("abc", QUESTION)},
            {**good, "questions": {"a": {**QUESTION, "instructions": "long!"}}},
            {
                **good,
                "questions": {"a": {**QUESTION, "criteria": {"true": "long!", "false": "no"}}},
            },
        ]:
            assert (await c.post("/v1/decisions", json=bad)).status_code == 422
            assert (await rpc(c, tool_call("decide", **bad)))["isError"]
        for message in [
            tool_call("evaluate", state=state, conditions=dict.fromkeys("abc", "yes")),
            tool_call("score", state=state, question="ok", levels=["low", "long!"]),
            tool_call("batch_decide", requests=[good] * 4),
        ]:
            assert (await rpc(c, message))["isError"]
        assert (await c.post("/v1/decisions/batch", json=[good] * 4)).status_code == 422
        assert not backend.calls
        assert not (await rpc(c, tool_call("batch_decide", requests=[good] * 3)))["isError"]
        assert (await c.post("/v1/decisions/batch", json=[good] * 3)).status_code == 200
        assert len(backend.calls) == 6


async def test_limits_on_managed_versions(start, binary, backend, tmp_path):
    options = {"RUBRICS": tmp_path, "MAX_QUESTIONS": 2, "MAX_TEXT_LENGTH": 4}
    url = start(**options)
    args = {"name": "r", "version": 1, "questions": dict.fromkeys("ab", QUESTION)}
    async with httpx.AsyncClient(base_url=url, trust_env=False) as c:
        assert (await rpc(c, tool_call("create_rubric", **args, description="long!")))["isError"]
        assert not (await rpc(c, tool_call("create_rubric", **args, description="test")))["isError"]
        edit = tool_call(
            "edit_rubric", rubric="r@1", version=2, questions=dict.fromkeys("abc", QUESTION)
        )
        assert (await rpc(c, edit))["isError"]
    options["MAX_QUESTIONS"] = 1
    assert "decision_max_questions" in startup_error(binary, backend, **options)


async def test_larger_limits_and_whole_body_boundary(start, backend):
    url = start(MAX_REQUEST_MIB=17, MAX_BATCH_SIZE=17, MAX_QUESTIONS=129, MAX_TEXT_LENGTH=16001)
    requests = [
        {"state": "x" * 16001, "questions": {f"q{i}": QUESTION for i in range(129)}},
        *([REQUEST] * 16),
    ]
    async with httpx.AsyncClient(base_url=url, trust_env=False) as c:
        for path, data in [
            ("/v1/decisions/batch", requests),
            ("/mcp", tool_call("batch_decide", requests=requests)),
        ]:
            body = json.dumps(data).encode().ljust(17 * 2**20)
            headers = {"Content-Type": "application/json"}
            response = await c.post(path, content=body, headers=headers)
            assert response.status_code == 200
            assert (await c.post(path, content=body + b" ", headers=headers)).status_code == 413
        assert len(backend.calls) == 34


async def test_large_rubric_reply_reaches_client(start, tmp_path):
    url = start(RUBRICS=tmp_path, MAX_REQUEST_MIB=10)
    # MCP returns both JSON and text, exceeding the default 16 MiB worker reply limit.
    question = {**QUESTION, "instructions": {"context": "x" * (9 * 2**20)}}
    args = {"name": "large", "version": 1, "description": "Test", "questions": {"q": question}}
    async with httpx.AsyncClient(base_url=url, trust_env=False) as c:
        result = await rpc(c, tool_call("create_rubric", **args))
        assert result["structuredContent"]["questions"] == args["questions"]
    # Reading or publishing a copy must still work under the default 1 MiB request cap.
    async with httpx.AsyncClient(base_url=start(RUBRICS=tmp_path), trust_env=False) as c:
        for message in [
            tool_call("get_rubric", rubric="large@1"),
            tool_call("edit_rubric", rubric="large@1", version=2),
        ]:
            result = await rpc(c, message)
            assert result["structuredContent"]["questions"] == args["questions"]


async def test_full_queue_keeps_discovery_responsive(start, backend):
    capacity = 36
    url = start(QUEUE_CAPACITY=capacity, MAX_CONCURRENCY=2)
    backend.gate.clear()
    async with httpx.AsyncClient(base_url=url, trust_env=False, timeout=8) as c:
        tasks = [
            asyncio.create_task(c.post("/v1/decisions", json=REQUEST)) for _ in range(capacity)
        ]
        try:
            await wait_pending(c, capacity)
            async with asyncio.timeout(2):
                assert "decide" in await tools(c)
                status = (await rpc(c, tool_call("status")))["structuredContent"]
                assert status == await health(c)
                check_counts(status, 2, capacity - 2, 0)
                assert (await c.post("/v1/decisions", json=REQUEST)).status_code == 503
                assert (await rpc(c, tool_call("classify", **REQUEST)))["isError"]
                await wait_for_calls(backend, 2)
        finally:
            backend.gate.set()
            replies = await asyncio.gather(*tasks)
        assert all(r.status_code == 200 for r in replies)
        check_counts(await health(c), 0, 0, capacity)


async def test_batch_takes_one_slot_even_with_concurrency(start, backend):
    url = start(QUEUE_CAPACITY=2, MAX_CONCURRENCY=2)
    batch = [{**REQUEST, "state": str(i), "threshold": i / 10} for i in range(3)]
    backend.gate.clear()
    async with httpx.AsyncClient(base_url=url, trust_env=False) as c:
        task = asyncio.create_task(c.post("/v1/decisions/batch", json=batch))
        try:
            await wait_for_calls(backend, 1)
            check_counts(await health(c), 1, 0, 1)
            other = asyncio.create_task(rpc(c, tool_call("classify", **REQUEST)))
            await wait_for_calls(backend, 2)
            check_counts(await health(c), 2, 0, 0)
        finally:
            backend.gate.set()
            result = await task
        assert not (await other)["isError"]
        assert [r["threshold"] for r in result.json()["results"]] == [0, 0.1, 0.2]
        states = [call[2]["state"] for call in backend.calls]
        assert states == ["0", "refund", "1", "2"]


async def test_queue_time_counts_toward_timeout(start, backend):
    url = start(QUEUE_CAPACITY=2, MAX_CONCURRENCY=1, TIMEOUT_MS=500)
    backend.gate.clear()
    async with httpx.AsyncClient(base_url=url, trust_env=False) as c:
        tasks = [asyncio.create_task(c.post("/v1/decisions", json=REQUEST)) for _ in range(2)]
        await wait_pending(c, 2)
        check_counts(await health(c), 1, 1, 0)
        async with asyncio.timeout(0.8):
            replies = await asyncio.gather(*tasks)
        assert [r.status_code for r in replies] == [504, 504]
        check_counts(await health(c), 0, 0, 2)
        backend.gate.set()
        assert (await c.post("/v1/decisions", json=REQUEST)).status_code == 200
