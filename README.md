# Decision MCP

Run a local decision model from an MCP client or a REST application. Ask yes/no questions, choose among named options, score on an ordered scale, or reuse a versioned rubric. The gateway is one native [Blood](https://github.com/anomalyco/blood) executable.

**Connect with a URL.** The default endpoint is `http://127.0.0.1:8188/mcp`. No account, API key, or Python installation is needed. To share it, bind to one trusted LAN or tailnet address. Anyone who can reach that listener can use all configured models and rubrics by default.

Building your own Blood tool server? [`mcp.http`](pkg/mcp.http/README.md) is a reusable Streamable HTTP package. The [echo example](examples/echo/main.blood) runs without a model.

## Start the gateway

On x86-64 Linux with a recent glibc, download the [release](https://github.com/Mentioum/decision-mcp/releases/tag/v0.2.0) or run these commands in a new directory.

```sh
release=https://github.com/Mentioum/decision-mcp/releases/download/v0.2.0
curl -fLO "$release/decision-mcp-linux-x86_64.tar.gz"
curl -fLO "$release/SHA256SUMS"
sha256sum -c SHA256SUMS
tar -xzf decision-mcp-linux-x86_64.tar.gz
cd decision-mcp-linux-x86_64
./decision-mcp --rubrics examples
```

To build from the repository instead, install [Blood 0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26), Git and Clang 16 or later. From the repository root run the following.

```sh
blood pkg fetch
blood build --frozen --release decision.main -o ./decision-mcp
./decision-mcp --rubrics examples
```

The gateway can start before the model. Check it from a second terminal with `curl -fsS http://127.0.0.1:8188/health`. Health checks and tool discovery never wake the model.

### Connect an agent

Select Streamable HTTP in your client and paste `http://127.0.0.1:8188/mcp`. For clients that read a JSON server map, a local configuration looks like this.

```json
{
  "mcpServers": {
    "decisions": { "url": "http://127.0.0.1:8188/mcp" }
  }
}
```

To use it from another computer on the same trusted network, restart the gateway with the server's private IP. For example, on a host with Tailscale, run the command below and paste the printed URL into the client.

```sh
./decision-mcp --bind "$(tailscale ip -4)" --rubrics examples
```

On a LAN use the machine's own address, for example `--bind 192.168.1.25`. Use the IP in the client URL or pass `--public-host my-server:8188` to allow a DNS alias. Use network rules to limit who can connect. LAN HTTP is unencrypted. Keep this service off the public internet.

### Start local inference

Decisions require a separate [llama.cpp server](https://github.com/ggml-org/llama.cpp/tree/master/tools/server) with `POST /v1/systemone`. The example uses [Clef 2 GGUF](https://huggingface.co/ggml-org/Clef-2-GGUF). Obtain the weights and vision projector separately and check the model licence. From their directory run a compatible build of `llama-server` on the same machine as the gateway.

```sh
llama-server --host 127.0.0.1 --port 8080 --alias clef-2 \
  --model Clef-2-Q4_K_M.gguf --mmproj mmproj-Clef-2-Q8_0.gguf \
  --ctx-size 4096 --batch-size 4096 --ubatch-size 4096 \
  --parallel 1 --sleep-idle-seconds 60 --no-ui --offline
```

Try the [sample rubric](examples/support-v1.json) with the gateway listening on loopback.

```sh
curl --fail-with-body --json '{
  "state": "I was charged twice for the same order. Can you refund one payment?",
  "rubric": "support@1"
}' http://127.0.0.1:8188/v1/decisions
```

The response includes `answers`, `selected`, `threshold`, `model`, `rubric`, and `usage.input_tokens`. A binary label qualifies when its probability is **at least** the threshold. A decision can select several labels or none. The first request can take longer while weights load.

## MCP tools

| Tool | Use | Inputs |
| --- | --- | --- |
| `decide` | Ask several named questions | `state`, `questions` |
| `classify` | Apply a versioned rubric | `state`, `rubric`, optional `threshold` |
| `evaluate` | Test yes/no conditions | `state`, `conditions` mapping names to questions, optional `threshold` |
| `score` | Rate one question | `state`, `question`, `levels` ordered low to high |
| `batch_decide` | Run 1–16 decisions sequentially | `requests` array |
| `list_rubrics` | List rubric IDs, descriptions, sizes and thresholds | None |
| `list_models` | List the configured model IDs | None |
| `status` | Check availability and queue depth | None |

The four single-decision tools take an optional `model`. The batch accepts a model per item. Results are available as MCP structured content and JSON text.

## REST API

`POST /v1/decisions` takes a nonempty `state` string, object or array and exactly one of `rubric` or `questions`. This example uses all three question types.

```json
{
  "state": {"message": "I have been unable to sign in since this morning."},
  "questions": {
    "urgent": {"type": "noul", "instructions": "Does this block the customer?"},
    "team": {
      "type": "choice",
      "instructions": "Which team owns this issue?",
      "criteria": {"accounts": "Sign-in and access", "payments": "Billing and refunds"}
    },
    "impact": {
      "type": "score",
      "instructions": "How serious is the impact?",
      "criteria": ["Minor inconvenience", "Degraded service", "Blocked"]
    }
  }
}
```

- `noul` returns the probability of true. Optional criteria can describe both `true` and `false`.
- `choice` returns an option ID, probabilities and confidence. Supply 2–128 named options.
- `score` returns an expected zero-based level, legend, probabilities and confidence. Supply 2–10 levels.
- `POST /v1/decisions/batch` takes an array of 1–16 requests. All are validated before inference. Results appear in order under `results`. A backend error stops the batch. Earlier calls may already have run.
- `GET /v1/models`, `GET /v1/rubrics` and `GET /health` return metadata.

Requests are limited to 1 MiB and 128 questions per decision. Text fields are limited to 16,000 characters. With Clef 2 the whole encoded request must fit in a physical batch. Size context, batch and microbatch together. The gateway admits four individual decisions at once and runs one inference at a time. The default per-decision timeout is 300 seconds including queue time. Give serial batches longer client timeouts.

REST errors include 401 for invalid credentials when enabled, 403 for a disallowed host, browser origin or identity, 413 for oversize bodies, 415 for unsupported content type, 422 for invalid requests, 502 for backend failures, 503 for a full queue and 504 for a timeout.

## Rubrics

Copy the example to a private directory outside the checkout and pass its directory to `--rubrics`. Each JSON file has a name, a positive integer version, a description, a questions map and an optional binary threshold (default 0.5). Files load at startup. Duplicate `name@version` IDs stop startup. Keep old files and increment the version when a definition changes.

Choose thresholds against a separate validation set. Check permissions and required inputs in your own application before acting on an answer. The gateway never executes decisions.

## Configuration

Flags override the corresponding environment variables. Run `./decision-mcp --help` for the full list.

| Flag | Environment | Default | Purpose |
| --- | --- | --- | --- |
| `--bind` | `DECISION_BIND` | `127.0.0.1` | Specific loopback, RFC 1918 or tailnet (100.64.0.0/10) IPv4 address |
| `--port` | `DECISION_PORT` | `8188` | MCP and REST listener |
| `--backend-port` | `DECISION_BACKEND_PORT` | `8080` | System One port on 127.0.0.1 |
| `--models` | `DECISION_MODELS` | `clef-2` | Comma-separated model IDs, first is default |
| `--rubrics` | `DECISION_RUBRICS` | None | Directory of JSON rubric files |
| `--timeout-ms` | `DECISION_TIMEOUT_MS` | `300000` | Per-decision budget including queue time |
| `--public-host` | `DECISION_PUBLIC_HOST` | None | Additional accepted Host header, including a nonstandard port |
| `--token-file` | `DECISION_TOKEN_FILE` | None | Require a bearer token on every route |
| `--tailscale-user` | `DECISION_TAILSCALE_USER` | None | Require an exact Tailscale Serve login on a loopback deployment |

### Optional access controls

A trusted network can use just the URL. For a private HTTPS proxy, leave the listener on loopback, configure `--public-host` with the proxy hostname and port, and point [Tailscale Serve](https://tailscale.com/kb/1312/serve) at the gateway. For example, `tailscale serve --bg --https=8443 http://127.0.0.1:8188` serves a private HTTPS URL. Append `/mcp` to that URL. Avoid Funnel. Restrict access with tailnet grants.

`--tailscale-user` works with a trusted proxy that sets `Tailscale-User-Login` and strips any client-supplied value. A local process can supply that header directly. If local processes are untrusted, add `--token-file` pointing to a private file containing a long random printable ASCII token. Set `Authorization: Bearer <token>` in the client's secret store. Both checks apply when both options are set.

The gateway refuses browser Origin headers and checks the HTTP Host. It sends model input only to the configured loopback port, closes the upstream connection after each decision and follows no redirects. It sets `Cache-Control: no-store` and writes no request bodies, answers or access logs. The client, proxy and model server have separate logging policies. A remote agent may send tool arguments and results to its own model provider.

### Linux user service

From the extracted release or a checkout with a built binary, install the [example unit](examples/decision-mcp.service) and sample rubric.

```sh
mkdir -p "$HOME/.local/bin" "$HOME/.config/decision-mcp/rubrics" "$HOME/.config/systemd/user"
install -m 755 decision-mcp "$HOME/.local/bin/decision-mcp"
cp examples/support-v1.json "$HOME/.config/decision-mcp/rubrics/"
cp examples/decision-mcp.service "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable --now decision-mcp
```

Put optional settings in `~/.config/decision-mcp/service.env` as `NAME=value` lines. Restart with `systemctl --user restart decision-mcp` after changes. Keep the backend private. The model server controls its own lifecycle and idle unloading.

**Upgrading from 0.1** keeps the same routes, tool names and rubric files. Replace the Python launcher with the native executable. The new sample unit leaves bearer authentication off. To retain it, set `DECISION_TOKEN_FILE` to the absolute path of your existing token in `service.env` before restarting.

## Development

```sh
blood check --frozen
blood test --frozen
blood lint
blood run echo.main
```

The [optional integration tests](tests/test_gateway.py) run the real executable against a simulated System One endpoint and exercise both generations of the official Python MCP client. Run `uv run --locked pytest -q` with [uv](https://docs.astral.sh/uv/). To test an existing executable, set `TEST_GATEWAY` to its path. No weights or external accounts are needed.

To package an x86-64 Linux build, run `scripts/package-linux.sh` on that platform. It writes the archive and `SHA256SUMS` to `dist/`. Set `BLOOD_TOOLCHAIN_DIR` if the compiler and licence files are outside the standard toolchain directory.

MIT licensed. Model weights and their licences are separate.
