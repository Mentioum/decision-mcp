# Decision MCP reference

[Overview](../README.md) · [Setup guide](../INSTALL.md) · [MCP tools](#mcp-tools) · [REST API](#rest-api) · [Rubrics](#rubrics) · [Configuration](#configuration) · [Optional access controls](#optional-access-controls)

## MCP tools

| Tool | Use | Inputs |
| --- | --- | --- |
| `decide` | Ask several named questions | `state`, `questions` |
| `classify` | Apply a versioned rubric | `state`, `rubric`, optional `threshold` |
| `evaluate` | Test yes/no conditions | `state`, `conditions` mapping names to questions, optional `threshold` |
| `score` | Rate one question | `state`, `question`, `levels` ordered low to high |
| `batch_decide` | Run 1–16 decisions sequentially | `requests` array |
| `list_rubrics` | List rubric IDs, descriptions, sizes and thresholds | None |
| `get_rubric` | Read a complete definition | `rubric` as `name@version` |
| `create_rubric` | Publish a new definition | `name`, `version`, `description`, `questions`, optional `threshold` |
| `edit_rubric` | Publish a copy at a higher version | `rubric`, `version`, optional `description`, `questions`, `threshold` |
| `delete_rubric` | Remove one version | `rubric` as `name@version` |
| `list_models` | List configured model IDs, default first | None |
| `add_model` | Register an ID served by the backend | `model` |
| `set_default_model` | Select a configured ID for requests that omit the model | `model` |
| `remove_model` | Remove a non-default ID | `model` |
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

Copy the [sample rubric](../examples/support-v1.json) to a private directory outside the checkout and pass its directory to `--rubrics`. Each JSON file has a name, a positive integer version, a description, a questions map and an optional binary threshold (default 0.5). Files load at startup. Duplicate `name@version` IDs stop startup. Keep old files and increment the version when a definition changes.

Choose thresholds against a separate validation set. Check permissions and required inputs in your own application before acting on an answer. The gateway never executes decisions.

## Managing rubrics and models

Every client with gateway access can use the management tools. Changes take effect immediately for new MCP and REST requests. A batch keeps the versions and models it resolved before inference.

For example, call `get_rubric` with `{"rubric":"support@1"}`, then call `edit_rubric` with the following arguments.

```json
{"rubric":"support@1","version":2,"threshold":0.8}
```

This publishes `support@2` and keeps `support@1` available. Omitted fields carry over. Supplying `questions` replaces the entire question map. Both create and edit return the complete definition and reject duplicate versions. Delete a version with `delete_rubric` and its exact ID.

Model tools only change the gateway's list. Set up the model on the backend first, then call `add_model` and `set_default_model` with the same arguments, such as `{"model":"clef-2-local"}`. Select another default before removing the current one. Each change returns the updated list, default first.

The gateway loads the startup configuration, then applies saved changes. Deleting a file-backed rubric hides that version and leaves its source file intact. After the first model change, the saved list takes precedence over `--models`. Use a separate state file per gateway. Its parent directory must exist and be writable for changes to succeed. The gateway replaces the file atomically before applying a change in memory. Back it up along with your rubrics. To reset all MCP changes, stop the service, move the state file aside and restart.

## Configuration

Flags override the corresponding environment variables. Run `./decision-mcp --help` for the full list.

| Flag | Environment | Default | Purpose |
| --- | --- | --- | --- |
| `--bind` | `DECISION_BIND` | `127.0.0.1` | Specific loopback, RFC 1918 or tailnet (100.64.0.0/10) IPv4 address |
| `--port` | `DECISION_PORT` | `8188` | MCP and REST listener |
| `--backend-port` | `DECISION_BACKEND_PORT` | `8080` | System One port on 127.0.0.1 |
| `--models` | `DECISION_MODELS` | `clef-2` | Comma-separated model IDs, first is default |
| `--rubrics` | `DECISION_RUBRICS` | None | Directory of JSON rubric files |
| `--state-file` | `DECISION_STATE_FILE` | `.decision-mcp.state` in the rubrics directory or, if unset, the working directory | JSON file for MCP changes, created on first write |
| `--timeout-ms` | `DECISION_TIMEOUT_MS` | `300000` | Per-decision budget including queue time |
| `--public-host` | `DECISION_PUBLIC_HOST` | None | Additional accepted Host header, including a nonstandard port |
| `--token-file` | `DECISION_TOKEN_FILE` | None | Require a bearer token on every route |
| `--tailscale-user` | `DECISION_TAILSCALE_USER` | None | Require an exact Tailscale Serve login on a loopback deployment |

## Optional access controls

A trusted network can use just the URL. For a private HTTPS proxy, leave the listener on loopback, configure `--public-host` with the proxy hostname and port, and point [Tailscale Serve](https://tailscale.com/kb/1312/serve) at the gateway. For example, `tailscale serve --bg --https=8443 http://127.0.0.1:8188` serves a private HTTPS URL. Append `/mcp` to that URL. Avoid Funnel. Restrict access with tailnet grants.

`--tailscale-user` works with a trusted proxy that sets `Tailscale-User-Login` and strips any client-supplied value. A local process can supply that header directly. If local processes are untrusted, add `--token-file` pointing to a private file containing a long random printable ASCII token. Set `Authorization: Bearer <token>` in the client's secret store. Both checks apply when both options are set.

The gateway refuses browser Origin headers and checks the HTTP Host. It sends model input only to the configured loopback port, closes the upstream connection after each decision and follows no redirects. It sets `Cache-Control: no-store` and does not log requests or answers. The client, proxy and model server have separate logging policies. A remote agent may send tool arguments and results to its own model provider.
