"""Loopback-only decision server. Network access belongs to an authenticated reverse proxy."""

import hmac
import logging
import os
from pathlib import Path
from typing import Any

import uvicorn
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import TypeAdapter, ValidationError
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse

from .engine import (
    Batch,
    Decision,
    DecisionError,
    Engine,
    Name,
    Probability,
    Question,
    Questions,
    State,
    Text,
    load_rubrics,
)

LIMIT = 1024 * 1024
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)


class Guard:
    """Authenticate before parsing the body, including on MCP discovery and health."""

    def __init__(self, app, token: str, hosts: list[str], login: str | None):
        if len(token) < 32 or not token.isascii() or not token.isprintable() or " " in token:
            raise ValueError("Use a random token with at least 32 printable ASCII characters")
        self.app = app
        self.expected = ("Bearer " + token).encode()
        self.hosts = hosts
        self.login = login

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def reject(status):
            headers = {"WWW-Authenticate": "Bearer"} if status == 401 else {}
            response = JSONResponse({"error": "Request rejected"}, status, headers=headers)
            await response(scope, receive, send)

        headers = Headers(scope=scope)
        host = headers.get("host", "")
        if host not in self.hosts or "origin" in headers:
            return await reject(403)
        if self.login and headers.get("tailscale-user-login") != self.login:
            return await reject(403)
        if not hmac.compare_digest(headers.get("authorization", "").encode(), self.expected):
            return await reject(401)
        if scope["method"] == "POST":
            if headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
                return await reject(415)
            body = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                body.extend(message.get("body", b""))
                if len(body) > LIMIT:
                    return await reject(413)
                if not message.get("more_body", False):
                    break
            original_receive = receive
            delivered = False

            async def replay():
                nonlocal delivered
                if delivered:
                    return await original_receive()
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}

            receive = replay

        async def no_store(message):
            if message["type"] == "http.response.start":
                message.setdefault("headers", []).append((b"cache-control", b"no-store"))
            await send(message)

        await self.app(scope, receive, no_store)


def create_app(engine: Engine, token: str, hosts: list[str], login: str | None = None):
    server = MCPServer("decision-mcp", log_level="CRITICAL", version="0.1.0")

    async def invoke(function, args):
        try:
            return await function(args)
        except DecisionError as error:
            raise ToolError(str(error)) from None
        except ValidationError:
            raise ToolError("Invalid decision request") from None

    @server.tool(annotations=READ_ONLY)
    async def decide(
        state: State, questions: Questions, model: Name | None = None
    ) -> dict[str, Any]:
        """Answer named binary (noul), choice and score questions together on the supplied state."""
        return await invoke(engine.decide, Decision(state=state, questions=questions, model=model))

    @server.tool(annotations=READ_ONLY)
    async def classify(
        state: State, rubric: str, threshold: Probability | None = None, model: Name | None = None
    ) -> dict[str, Any]:
        """Apply an installed, versioned rubric (name@version). Returns scores and selected labels."""
        return await invoke(
            engine.decide, Decision(state=state, rubric=rubric, threshold=threshold, model=model)
        )

    @server.tool(annotations=READ_ONLY)
    async def evaluate(
        state: State,
        conditions: dict[Name, Text],
        threshold: Probability = 0.5,
        model: Name | None = None,
    ) -> dict[str, Any]:
        """Test named yes/no conditions. Each value is a question or label description."""
        questions = {k: Question(type="noul", instructions=v) for k, v in conditions.items()}
        return await invoke(
            engine.decide,
            Decision(state=state, questions=questions, threshold=threshold, model=model),
        )

    @server.tool(annotations=READ_ONLY)
    async def score(
        state: State, question: Text, levels: list[Text], model: Name | None = None
    ) -> dict[str, Any]:
        """Score a single question using 2–10 ordered levels, lowest first."""
        q = Question(type="score", instructions=question, criteria=levels)
        return await invoke(
            engine.decide, Decision(state=state, questions={"score": q}, model=model)
        )

    @server.tool(annotations=READ_ONLY)
    async def batch_decide(requests: Batch) -> dict[str, Any]:
        """Run up to 16 independent decisions serially in input order. Allow time for each call."""
        return {"results": await invoke(engine.batch, requests)}

    @server.tool(annotations=READ_ONLY)
    def list_models() -> dict[str, Any]:
        """List configured local model IDs without waking a model."""
        return {"models": engine.models}

    @server.tool(annotations=READ_ONLY)
    def list_rubrics() -> dict[str, Any]:
        """Discover installed rubric IDs, versions and default thresholds."""
        return {"rubrics": engine.catalogue()}

    @server.tool(annotations=READ_ONLY)
    def status() -> dict[str, Any]:
        """Check the decision service and queue without contacting the inference backend."""
        return engine.status()

    @server.custom_route("/health", methods=["GET"])
    async def health(request: Request):
        return JSONResponse(engine.status())

    @server.custom_route("/v1/models", methods=["GET"])
    async def models(request: Request):
        return JSONResponse({"models": engine.models})

    @server.custom_route("/v1/rubrics", methods=["GET"])
    async def rubrics(request: Request):
        return JSONResponse({"rubrics": engine.catalogue()})

    batches = TypeAdapter(Batch)

    @server.custom_route("/v1/decisions", methods=["POST"])
    @server.custom_route("/v1/decisions/batch", methods=["POST"])
    async def decisions(request: Request):
        try:
            body = await request.body()
            if request.url.path.endswith("/batch"):
                return JSONResponse({"results": await engine.batch(batches.validate_json(body))})
            return JSONResponse(await engine.decide(Decision.model_validate_json(body)))
        except ValidationError:
            return JSONResponse({"error": "Invalid decision request"}, 422)
        except DecisionError as error:
            return JSONResponse({"error": str(error)}, error.status)

    app = server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        max_request_body_size=LIMIT,
        transport_security=TransportSecuritySettings(allowed_hosts=hosts),
    )
    return Guard(app, token, hosts, login)


def main():
    env = os.environ
    port = int(env.get("DECISION_PORT", "8188"))
    backend = int(env.get("DECISION_BACKEND_PORT", "8080"))
    if port == backend or not all(0 < p < 65536 for p in [port, backend]):
        raise SystemExit("Choose distinct valid ports")
    directory = env.get("DECISION_RUBRICS")
    token_file = env.get("DECISION_TOKEN_FILE")
    if not token_file:
        raise SystemExit("Set DECISION_TOKEN_FILE to a private bearer token file")
    try:
        token = Path(token_file).read_text().strip()
        rubrics = load_rubrics(Path(directory) if directory else None)
        models = TypeAdapter(list[Name]).validate_python(
            env.get("DECISION_MODELS", "clef-2").split(",")
        )
    except (OSError, ValueError):
        raise SystemExit(
            "Check the token file, allowed model names and rubric configuration"
        ) from None
    hosts = [f"127.0.0.1:{port}", f"localhost:{port}"]
    if env.get("DECISION_PUBLIC_HOST"):
        hosts.append(env["DECISION_PUBLIC_HOST"])
    app = create_app(
        Engine(backend, models, rubrics), token, hosts, env.get("DECISION_TAILSCALE_USER")
    )
    # Library logs can carry validation details. Keep request content out of the service journal.
    logging.disable(logging.CRITICAL)
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=port,
        access_log=False,
        proxy_headers=False,
        ws="none",
        lifespan="on",
    )
