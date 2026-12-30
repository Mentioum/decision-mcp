# Decision MCP reference

[Overview](../README.md) · [Setup guide](../INSTALL.md) · [MCP tools](#mcp-tools) · [REST API](#rest-api) · [Rubrics](#rubrics) · [Configuration](#configuration) · [Optional access controls](#optional-access-controls)

## MCP tools

| Tool | Use | Inputs |
| --- | --- | --- |
| `decide` | Ask several named questions | `state`, `questions` |
| `classify` | Apply a versioned rubric | `state`, `rubric`, optional `threshold` |
| `evaluate` | Test yes/no conditions | `state`, `conditions` mapping names to questions, optional `threshold` |
| `score` | Rate one question | `state`, `question`, `levels` ordered low to high |
| `batch_decide` | Run decisions sequentially (1–16 by default) | `requests` array |
| `list_rubrics` | List rubric IDs, descriptions, sizes, thresholds and active tool names | None |
| `get_rubric` | Read a complete definition | `rubric` as `name@version` |
| `create_rubric` | Publish a new definition and, by default, a [direct tool](#rubric-to-tool) | `name`, `version`, `description`, `questions`, optional `threshold`, `expose_as_tool` |
| `edit_rubric` | Publish a copy at a higher version | `rubric`, `version`, optional `description`, `questions`, `threshold`, `expose_as_tool` |
| `set_rubric_tool` | Show or hide a direct tool without creating a version | `rubric` as `name@version`, `expose_as_tool` boolean |
| `<rubric name>` | Apply the exposed version | `state`, optional `model`, `threshold` |
| `delete_rubric` | Remove one version | `rubric` as `name@version` |
| `list_models` | List configured model IDs, default first | None |
| `add_model` | Register an ID served by the backend | `model` |
| `set_default_model` | Select a configured ID for requests that omit the model | `model` |
| `remove_model` | Remove a non-default ID | `model` |
| `status` | Check effective limits and queue usage | None |

Single-decision tools take an optional `model`. The batch accepts a model per item. Results are available as MCP structured content and JSON text.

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
- `POST /v1/decisions/batch` takes a nonempty array of requests (up to 16 by default). All are validated before inference. Results appear in order under `results`. A backend error stops the batch. Earlier calls may already have run.
- `GET /v1/models`, `GET /v1/rubrics` and `GET /health` return metadata.

The MCP `status` tool and `GET /health` report the same data without contacting the model. The `limits` object contains the six [configurable limits](#configuration) and `timeout_ms`, using flag names with underscores. `running` counts decisions holding inference slots and `waiting` counts those waiting for one. `pending` is their sum. `available` is the remaining queue capacity.

REST errors include 401 for invalid credentials when enabled, 403 for a disallowed host, browser origin or identity, 413 for oversize bodies, 415 for unsupported content type, 422 for invalid requests, 502 for backend failures, 503 for a full queue and 504 for a timeout.

## Rubrics

Copy the [sample rubric](../examples/support-v1.json) to a private directory outside the checkout and pass its directory to `--rubrics`. Each JSON file has a name, a positive integer version, a description, a questions map and an optional binary threshold (default 0.5). Files load at startup. Duplicate `name@version` IDs stop startup. Keep old files and increment the version when a definition changes.

Choose thresholds against a separate validation set. Check permissions and required inputs in your own application before acting on an answer. The gateway never executes decisions.

## Rubric to tool

### Create a spam email checker

Ask an agent connected to `decision_mcp` to set up a reusable check.

> Create a tool called `check_email_spam` using the seven questions below. Score each signal separately and flag any that reach 85% probability. I want to distinguish newsletters I signed up for from unsolicited sales pitches.

| Signal | Question |
| --- | --- |
| `spam` | Is this unsolicited or unwanted promotional content? |
| `phishing` | Does it attempt to obtain sensitive information through deception? |
| `scam` | Does it contain a fraudulent or misleading offer? |
| `advertising` | Is its primary purpose commercial promotion? |
| `automation` | Does it appear to be mass-generated outreach? |
| `manipulation` | Does it use artificial urgency or emotional pressure? |
| `legitimate` | Is this a genuine, relevant communication? |

The agent calls `create_rubric` once. **`expose_as_tool` defaults to `true`**, so the rubric name becomes a callable tool. Pass `false` to keep a draft available through `classify` alone.

<details>
<summary>Show the JSON arguments for <code>create_rubric</code></summary>

```json
{
  "name": "check_email_spam",
  "version": 1,
  "description": "Assess seven email signals, including spam, phishing and legitimacy. Include the sender, subject, body and any known subscription history.",
  "threshold": 0.85,
  "questions": {
    "spam": {
      "type": "noul",
      "instructions": "Is this unsolicited or unwanted promotional content?"
    },
    "phishing": {
      "type": "noul",
      "instructions": "Does it attempt to obtain sensitive information through deception?"
    },
    "scam": {
      "type": "noul",
      "instructions": "Does it contain a fraudulent or misleading offer?"
    },
    "advertising": {
      "type": "noul",
      "instructions": "Is its primary purpose commercial promotion?"
    },
    "automation": {
      "type": "noul",
      "instructions": "Does it appear to be mass-generated outreach?"
    },
    "manipulation": {
      "type": "noul",
      "instructions": "Does it use artificial urgency or emotional pressure?"
    },
    "legitimate": {
      "type": "noul",
      "instructions": "Is this a genuine, relevant communication?"
    }
  }
}
```

</details>

### Check an email

Any connected agent can now call `check_email_spam` with just the email and relevant context. Clients may display the tool as `decision_mcp.check_email_spam`.

```json
{
  "state": {
    "from": "Alex <sales@lead-depot.example>",
    "subject": "10,000 new customers by Friday",
    "body": "Buy our exclusive list of 10,000 verified contacts for £49. Reply YES for a free sample.",
    "subscribed": false
  }
}
```

Each `noul` value is the probability of a “yes” answer. Several signals can apply to one message, as in this shortened illustrative result.

```json
{
  "rubric": "check_email_spam@1",
  "answers": {
    "spam": {"type": "noul", "noul": 0.97},
    "phishing": {"type": "noul", "noul": 0.06},
    "scam": {"type": "noul", "noul": 0.72},
    "advertising": {"type": "noul", "noul": 0.99},
    "automation": {"type": "noul", "noul": 0.91},
    "manipulation": {"type": "noul", "noul": 0.38},
    "legitimate": {"type": "noul", "noul": 0.04}
  },
  "threshold": 0.85,
  "selected": ["spam", "advertising", "automation"]
}
```

Here, `spam`, `advertising` and `automation` reach the 0.85 threshold. A newsletter the recipient requested could score highly on `advertising`, `automation` and `legitimate` while scoring low on `spam`. Use the individual signals when deciding which messages to review. The checker leaves the email in place.

The result matches `classify` with `rubric: "check_email_spam@1"`. The caller can override `model` and `threshold` for an individual check.

### Manage the tool

To hide the tool, call `set_rubric_tool` with the following arguments. Change `false` to `true` to bring it back.

```json
{"rubric": "check_email_spam@1", "expose_as_tool": false}
```

- Each name exposes one version at a time. Enabling a different version switches the tool to it. Disabling or deleting the active version removes the tool. Older versions remain available by ID through `classify`.
- `edit_rubric` inherits the source version's current setting. Pass `expose_as_tool: false` to try a new version while leaving the current tool in place.
- `list_rubrics` and `GET /v1/rubrics` show a `tool` field on the active version. Changes persist across restarts and appear on the next `tools/list`. Refresh or reconnect clients that cache tools.
- Existing saved versions and JSON files without this setting stay unexposed. To expose a file-backed rubric, add `"expose_as_tool": true` to the file before startup or use `set_rubric_tool` at runtime. Saved settings override the file. Startup rejects multiple exposed versions of the same name. Built-in tool names are reserved for direct calls.

All clients with management access can change the tools and descriptions other agents see. Only grant access to trusted clients. Hiding a tool does not restrict access to the underlying rubric.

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
| `--queue-capacity` | `DECISION_QUEUE_CAPACITY` | `4` | Running and waiting decisions combined |
| `--max-concurrency` | `DECISION_MAX_CONCURRENCY` | `1` | Simultaneous calls to the backend |
| `--max-request-mib` | `DECISION_MAX_REQUEST_MIB` | `1` | Entire HTTP body in MiB, including the MCP envelope or a whole batch |
| `--max-batch-size` | `DECISION_MAX_BATCH_SIZE` | `16` | Decisions per batch |
| `--max-questions` | `DECISION_MAX_QUESTIONS` | `128` | Questions per decision or rubric, including `evaluate` conditions |
| `--max-text-length` | `DECISION_MAX_TEXT_LENGTH` | `16000` | Unicode characters per validated text field |
| `--public-host` | `DECISION_PUBLIC_HOST` | None | Additional accepted Host header, including a nonstandard port |
| `--token-file` | `DECISION_TOKEN_FILE` | None | Require a bearer token on every route |
| `--tailscale-user` | `DECISION_TAILSCALE_USER` | None | Require an exact Tailscale Serve login on a loopback deployment |

All six limits must be positive integers. Concurrency cannot exceed queue capacity. Each running or waiting decision occupies an HTTP worker, so the gateway reserves at least one additional worker for MCP discovery. If capacity is too large, startup reports the host’s worker limit. The JSON-RPC parser supports messages below 2 GiB, so both APIs accept a configured maximum of 2,047 whole MiB per request. Lowering this limit does not shrink the response limit for saved rubrics.

The text limit applies to string states, string instructions, criteria labels, score questions and levels, condition descriptions and rubric descriptions. Structured states and instruction objects are subject to the HTTP body limit without a separate length check on each nested string. The gateway checks active rubric versions at startup after applying saved changes and advertises the configured input limits in MCP tool schemas.

### Sizing for bursts

This example accepts a burst of 12 decisions, runs two at a time and enables larger batches.

```sh
./decision-mcp --queue-capacity 12 --max-concurrency 2 --max-batch-size 32 --max-request-mib 4
```

- **Queue capacity** absorbs short bursts. In this example, two decisions can run while ten wait. At five seconds per decision with two parallel calls, the last pair finishes after about 30 seconds. Allow for variations in inference time and cold starts when setting `--timeout-ms`. A full queue rejects new decisions immediately.
- **Concurrency** helps only if the backend can process more calls in parallel. Start at one, then measure latency, throughput and memory use as you raise it. Each active call can require additional model context and GPU memory. Larger queues and bodies also consume more gateway RAM because it buffers requests and validates whole batches.
- **Batches** run sequentially in input order even with higher concurrency. Each item enters the shared queue separately and gets its own timeout (300 seconds by default), including time waiting for inference. Other requests may run between items. Set client and proxy timeouts long enough for the entire batch.
- **Input size** has two separate constraints. Raising the HTTP limit can fit more decisions in a single request. Each decision, including the resolved questions, must still fit the model’s token budget. With Clef 2, the encoded decision must fit in a physical batch. Size `--ctx-size`, `--batch-size` and `--ubatch-size` together on the backend.

## Optional access controls

A trusted network can use just the URL. For a private HTTPS proxy, leave the listener on loopback, configure `--public-host` with the proxy hostname and port, and point [Tailscale Serve](https://tailscale.com/kb/1312/serve) at the gateway. For example, `tailscale serve --bg --https=8443 http://127.0.0.1:8188` serves a private HTTPS URL. Append `/mcp` to that URL. Avoid Funnel. Restrict access with tailnet grants.

`--tailscale-user` works with a trusted proxy that sets `Tailscale-User-Login` and strips any client-supplied value. A local process can supply that header directly. If local processes are untrusted, add `--token-file` pointing to a private file containing a long random printable ASCII token. Set `Authorization: Bearer <token>` in the client's secret store. Both checks apply when both options are set.

The gateway refuses browser Origin headers and checks the HTTP Host. It sends model input only to the configured loopback port, closes the upstream connection after each decision and follows no redirects. It sets `Cache-Control: no-store` and does not log requests or answers. The client, proxy and model server have separate logging policies. A remote agent may send tool arguments and results to its own model provider.
