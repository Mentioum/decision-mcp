"""Run the real gateway on loopback with a controllable System One stub."""

import contextlib
import json
import os
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="session")
def binary():
    if path := os.environ.get("TEST_GATEWAY"):
        return Path(path).resolve(strict=True)
    out = ROOT / "build" / ("decision-mcp.exe" if os.name == "nt" else "decision-mcp")
    out.parent.mkdir(exist_ok=True)
    subprocess.run(
        ["blood", "build", "--frozen", "--dev", "decision.main", "-o", str(out)],
        check=True,
        cwd=ROOT,
    )
    return out


def answers(body):
    result = {}
    for name, q in body["questions"].items():
        kind = q["type"]
        if kind == "noul":
            answer = {"noul": 0.65 if name == "billing" else 0.35}
        else:
            labels = q["criteria"]
            keys = list(labels) if kind == "choice" else list(map(str, range(len(labels))))
            answer = {
                "probabilities": dict.fromkeys(keys, 1 / len(keys)),
                "confidence": 0.8,
            }
            answer[kind] = keys[0] if kind == "choice" else 0.5
        result[name] = {"type": kind, **answer, "private": "must be discarded"}
    return {"answers": result, "usage": {"input_tokens": 55, "private": 123}}


class Backend(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.calls = []
        self.gate = threading.Event()
        self.gate.set()
        self.reply = lambda body: (200, answers(body))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((self.path, self.headers, body))
        self.server.gate.wait(5)
        status, reply = self.server.reply(body)
        data = reply if isinstance(reply, bytes) else json.dumps(reply).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            self.wfile.write(data)


@pytest.fixture
def backend():
    with Backend() as stub:
        thread = threading.Thread(target=stub.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield stub
        finally:
            stub.gate.set()
            stub.shutdown()
            thread.join()


def environment(backend, port, **options):
    return {
        **{k: v for k, v in os.environ.items() if not k.startswith("DECISION_")},
        "DECISION_PORT": str(port),
        "DECISION_BACKEND_PORT": str(backend.server_port),
        "DECISION_MODELS": "local,alternate",
        "DECISION_RUBRICS": os.environ.get("TEST_RUBRICS", str(ROOT / "examples")),
        **{f"DECISION_{k}": str(v) for k, v in options.items()},
    }


@pytest.fixture
def start(binary, backend):
    with contextlib.ExitStack() as stack:

        def launch(*args, **options):
            port = free_port()
            process = stack.enter_context(
                subprocess.Popen(
                    [binary, *args],
                    env=environment(backend, port, **options),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
            )

            def stop():
                assert process.poll() is None, "Gateway exited before shutdown"
                process.terminate()
                stdout, stderr = process.communicate(timeout=8)
                # Popen.terminate uses TerminateProcess(..., 1) on Windows.
                assert process.returncode == (1 if os.name == "nt" else 0), (stdout, stderr)
                assert b"private input" not in stdout + stderr

            stack.callback(stop)
            for _ in range(250):
                if process.poll() is not None:
                    pytest.fail("Gateway exited during startup")
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                        return f"http://127.0.0.1:{port}"
                except OSError:
                    time.sleep(0.01)
            pytest.fail("Gateway did not listen")

        yield launch


@pytest.fixture
def url(start):
    return start()
