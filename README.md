# Decision MCP

Give an agent a tool for choosing between options, tagging a record or scoring a question. A REST client can run the same request against the same local model.

Decision MCP speaks **Streamable HTTP** at `/mcp` and **JSON over HTTP** at `/v1/decisions`. It forwards inference to a local [System One endpoint](https://github.com/ggml-org/llama.cpp/tree/master/tools/server). It does not train models, execute the decisions, or contact a hosted provider. It requires a separate decision model server.

## Try it

You'll need Python 3.11 or later, [uv](https://docs.astral.sh/uv/), and a recent llama.cpp build that supports your decision model. The instructions below use the [Clef 2 GGUF conversion](https://huggingface.co/ggml-org/Clef-2-GGUF). Download its Q4_K_M weights and Q8_0 vision projector separately. Check the model licence before use.

Start the inference server in one terminal from the directory with the model files.

```sh
llama-server --host 127.0.0.1 --port 8080 --alias clef-2 \
  --model Clef-2-Q4_K_M.gguf --mmproj mmproj-Clef-2-Q8_0.gguf \
  --ctx-size 4096 --batch-size 4096 --ubatch-size 4096 \
  --parallel 1 --sleep-idle-seconds 60 --no-ui --offline
```

In a second terminal, from the repository root, create a private token once and start the gateway.

```sh
uv sync --locked
export DECISION_TOKEN_FILE="$HOME/.config/decision-mcp/token"
export DECISION_RUBRICS="$PWD/examples"
mkdir -p "$(dirname "$DECISION_TOKEN_FILE")"
test -e "$DECISION_TOKEN_FILE" || (umask 077 && python3 -c 'import secrets; print(secrets.token_urlsafe(48))' > "$DECISION_TOKEN_FILE")
uv run --locked decision-mcp
```

In a third terminal, run the [sample rubric](examples/support-v1.json). This passes the bearer token through standard input to curl so the token stays out of the process arguments.

```sh
printf 'Authorization: Bearer %s\n' "$(cat "$HOME/.config/decision-mcp/token")" |
  curl --fail-with-body -H @- --json '{
    "state": "I was charged twice for the same order. Can you refund one payment?",
    "rubric": "support@1"
  }' http://127.0.0.1:8188/v1/decisions
```

The response contains an `answers` map, the `selected` binary labels, the effective `threshold`, the requested `model`, the `rubric` ID and input token usage. A label qualifies when its probability is **at least** the threshold. A model can select multiple labels or none.

## Connect an MCP client

Choose a remote Streamable HTTP server with the URL `http://127.0.0.1:8188/mcp` and an `Authorization` header containing `Bearer ` followed by the token. Use your client's secret store. For another machine, use a private HTTPS proxy as described below. Allow time for the first call to load the model.

| Tool | Use | Inputs |
| --- | --- | --- |
| `decide` | Ask named questions together | `state`, `questions` |
| `classify` | Apply a versioned rubric | `state`, `rubric`, optional `threshold` |
| `evaluate` | Test several yes/no conditions | `state`, `conditions` mapping names to questions, optional `threshold` |
| `score` | Rate one question | `state`, `question`, `levels` ordered from low to high |
| `batch_decide` | Run 1–16 decisions sequentially | `requests` array |
| `list_rubrics` | Discover names, descriptions, versions and thresholds | None |
| `list_models` | List configured model IDs | None |
| `status` | Check service availability and queue depth | None |

The four single-decision tools accept an optional `model`. The batch accepts a model on each item. Discovery, status and health checks do not contact the model server. A healthy gateway does not guarantee a loaded model.

## REST contract

Send a JSON object to `POST /v1/decisions`. Use exactly one of `rubric` or `questions`. The state can be a nonempty string, object or array. The following example covers the three question types.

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

- `noul` returns the probability of true. An optional criteria object can describe both `true` and `false`.
- `choice` returns an option ID, probabilities and confidence. Supply 2–128 named options.
- `score` returns an expected zero-based level, legend, probabilities and confidence. Supply 2–10 levels.
- `POST /v1/decisions/batch` takes an array of 1–16 requests. Results appear in order under `results`. Processing stops on error. Earlier calls may already have run.
- `GET /v1/models`, `GET /v1/rubrics` and `GET /health` return metadata. All paths require authentication.

The gateway accepts up to 1 MiB per request and 128 questions per decision. Backend limits may be lower. With Clef 2 the entire encoded request must fit in a physical batch. Size context, batch and microbatch together. Calls run one at a time. At most four individual decisions may be active or queued. Each has a 300-second limit including queue time. Set longer client timeouts for serial batches.

REST errors include 401 for invalid credentials, 403 for a disallowed host, browser origin or identity, 413 for oversize bodies, 415 for unsupported content type, 422 for invalid requests, 502 for backend failures, 503 for a full queue and 504 for a timeout.

## Version a rubric

Copy the example into a private directory outside the checkout. Give it a name and a positive integer version. Set `DECISION_RUBRICS` to that directory and restart. Each JSON file contains a description, a `questions` map and an optional binary threshold, which defaults to 0.5. The identifier is `name@version`. Duplicate identifiers fail at startup. Keep prior files and increment the version when changing a definition. The server does not maintain a revision history.

Use a separate validation set to choose thresholds for your task. A probability from a decision model can be confidently wrong. Check required inputs and permissions in your own code before acting on an answer.

## Deployment

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `DECISION_TOKEN_FILE` | Required | File containing a random, private token of at least 32 printable non-space ASCII characters |
| `DECISION_PORT` | `8188` | Loopback listener |
| `DECISION_BACKEND_PORT` | `8080` | Loopback server with `POST /v1/systemone` |
| `DECISION_MODELS` | `clef-2` | Comma-separated allowlist of IDs supported by your backend, default first |
| `DECISION_RUBRICS` | Unset | Directory of JSON rubrics read at startup |
| `DECISION_PUBLIC_HOST` | Unset | Additional accepted HTTP Host, including a nonstandard port |
| `DECISION_TAILSCALE_USER` | Unset | Require an exact Tailscale-User-Login header in addition to the token |

The [sample systemd user unit](examples/decision-mcp.service) expects the package in a dedicated virtual environment and configuration under the user's private config directory. Install from the checkout using the following commands after creating the token.

```sh
uv venv "$HOME/.local/share/decision-mcp/venv"
uv pip install --python "$HOME/.local/share/decision-mcp/venv/bin/python" .
mkdir -p "$HOME/.config/decision-mcp/rubrics" "$HOME/.config/systemd/user"
cp examples/support-v1.json "$HOME/.config/decision-mcp/rubrics/"
cp examples/decision-mcp.service "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable --now decision-mcp
```

The gateway is small and remains available while inference sleeps. It closes its upstream HTTP connection after each decision. Use your backend's idle unload feature or systemd socket activation to release model memory. The gateway itself does not manage model processes.

### Private network access

Keep the inference server and gateway bound to loopback. With [Tailscale Serve](https://tailscale.com/kb/1312/serve), set `DECISION_PUBLIC_HOST` to the device's HTTPS hostname with port `8443` and `DECISION_TAILSCALE_USER` to the allowed account login. Put those settings in `~/.config/decision-mcp/service.env` when using the example unit. Restart the gateway and use a free port on your tailnet.

```sh
tailscale serve --bg --https=8443 http://127.0.0.1:8188
```

Use the reported HTTPS URL with the path `/mcp` or `/v1/decisions`. Restrict access using tailnet grants. Trust identity headers only from a proxy that strips client-supplied identity headers and sets its own. A process on the same host can supply these headers directly, so retain the token requirement. Enabling the login check applies to loopback requests too. Do not use Funnel for private data.

### Privacy and limits

The service is stateless. It writes no request bodies, answers or access logs to disk and sets `Cache-Control: no-store`. Model input is sent only to the configured loopback port. Outbound proxy settings are ignored and redirects are not followed. Verify your backend runs locally. Clients, proxies and inference engines have separate logging policies. A remote agent can still send tool arguments and results to its own model provider.

Treat the bearer token as access to every installed rubric and model. Keep it outside source control, protect the file and restart the service after rotating it. The API rejects browser Origin headers. Use a server-side client. This release handles text and JSON only.

## Development

```sh
uv sync --locked
uv run pytest -q
uv run ruff check src tests
uv run ruff format --check src tests
```

The tests exercise Streamable HTTP and REST with a simulated model. No weights or external accounts are required.

MIT licensed. Model weights and their licences are separate.
