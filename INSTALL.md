# Decision MCP setup guide

Start with the [quick install](README.md#install-the-gateway) or [connect to an existing gateway](README.md#connect-an-agent). Use this guide for verification, model setup, source builds and running at login.

| What you want | What you need |
| --- | --- |
| Use an existing server | A Streamable HTTP client and the operator's `/mcp` URL |
| List tools or rubrics locally | The [gateway](README.md#by-hand-on-linux) on port 8188 |
| Make decisions locally | The gateway **and** a [System One model server](#install-llama-server) on port 8080 |
| Build a different MCP server in Blood | The [`mcp.http` package](https://github.com/Mentioum/decision-mcp/tree/main/pkg/mcp.http) |

## Verify MCP

Use an existing gateway URL if you have one. Otherwise start the [verified Linux release](README.md#by-hand-on-linux) or [build from source](#build-from-source). Keep the gateway running in a separate process. Leave it on loopback unless you want to share it.

Use the client's `status` tool or send this request with curl 7.82+. Replace the URL for a remote gateway.

```sh
curl --fail-with-body http://127.0.0.1:8188/mcp \
  -H 'Accept: application/json, text/event-stream' \
  --json '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"status","arguments":{}}}'
```

1. Check that `result.isError` is `false` and `result.structuredContent.status` is `"ok"`. HTTP 200 alone can also carry a tool error.
2. Call `list_rubrics` with `{}`. Expect `support@1` on the sample installation. An existing gateway may have different rubrics or none.
3. If a model is available, [run a sample decision](README.md#try-a-decision). On a gateway without the sample rubric, call `evaluate` with the following arguments instead.

```json
{
  "state": "I was charged twice for one order.",
  "conditions": {"billing": "Is the sender asking about a charge?"}
}
```

A successful decision includes `answers.billing.noul`, a probability between 0 and 1. Report the URL, how the gateway was started, and which checks passed. If you only checked `status` or listed tools, report inference as untested.

## Install llama-server

Skip this section on client machines. On the gateway host, use [llama.cpp v1.2.0](https://github.com/ggml-org/llama.cpp/releases/tag/v1.2.0) or a compatible build with Clef 2 and `POST /v1/systemone` support. A chat-only server cannot answer these requests.

For **Ubuntu x86-64**, the following downloads and verifies the CPU build for that release. Run it in a fresh directory in the terminal where you will start the model.

```sh
(
  set -eu
  curl -fsSLO https://github.com/ggml-org/llama.cpp/releases/download/b13368/llama-b13368-bin-ubuntu-x64.tar.gz
  echo '20bc773e5520fd593df1cd7f51d9845f4b7e565296fbda940db739727358ba83  llama-b13368-bin-ubuntu-x64.tar.gz' | sha256sum -c -
  tar -xzf llama-b13368-bin-ubuntu-x64.tar.gz
)
```

After the checksum passes, add the extracted directory to this terminal's PATH.

```sh
export PATH="$PWD/llama-b13368:$PATH"
llama-server --version
```

Expect build 13368. Keep the directory with its shared libraries together. In a new terminal, repeat the `export` from the same location. Now [start Clef 2](README.md#run-a-model) or use the files below.

### Use local model files

If you already have the [Q4_K_M model and Q8_0 projector](https://huggingface.co/ggml-org/Clef-2-GGUF/tree/main), run this from the directory containing both files. This starts the server offline.

```sh
llama-server --host 127.0.0.1 --port 8080 --alias clef-2 \
  --model Clef-2-Q4_K_M.gguf --mmproj mmproj-Clef-2-Q8_0.gguf \
  --ctx-size 4096 --batch-size 4096 --ubatch-size 4096 \
  --parallel 1 --sleep-idle-seconds 60 --no-ui --offline
```

Leave the model server running and [try a decision](README.md#try-a-decision). The first request after an idle period can take longer while weights reload. For another compatible model, match the server's alias to `--models` on the gateway. Set `--backend-port` if it uses a different local port.

## Build from source

Install [Blood](https://github.com/anomalyco/blood/blob/v0.0.26/README.md#get-started), Git and Clang 16+. This workspace pins Blood 0.0.26. For the released version, start in a directory without an existing checkout.

```sh
git clone --depth 1 --branch v0.2.0 https://github.com/Mentioum/decision-mcp.git
cd decision-mcp
blood pkg fetch
blood build --frozen --release decision.main -o ./decision-mcp
./decision-mcp --rubrics examples
```

If you already have a checkout, start at `blood pkg fetch` in the repository root. On older CPUs, prefix the build command with `BLOOD_CPU=generic`. [Verify MCP](#verify-mcp) from another terminal.

## Run at login

On Linux with a systemd user session, stop the foreground gateway with Ctrl+C. From the directory containing the executable and `examples/`, install the [user service](examples/decision-mcp.service). These commands are for a new installation. Back up any existing service and configuration before upgrading.

```sh
(
  set -eu
  install -Dm755 decision-mcp "$HOME/.local/bin/decision-mcp"
  install -Dm600 examples/support-v1.json "$HOME/.config/decision-mcp/rubrics/support-v1.json"
  install -Dm644 examples/decision-mcp.service "$HOME/.config/systemd/user/decision-mcp.service"
  systemctl --user daemon-reload
  systemctl --user enable --now decision-mcp
  systemctl --user is-active decision-mcp
)
```

Expect `active`, then [verify MCP](#verify-mcp). The model server runs separately. Put optional [settings](docs/reference.md#configuration) in `~/.config/decision-mcp/service.env`, one `NAME=value` per line. Run `systemctl --user restart decision-mcp` after changing settings or rubrics. To stop the gateway and disable automatic startup, run `systemctl --user disable --now decision-mcp`.

## Upgrade from 0.1

The Blood executable keeps the Python service's routes, tool names and rubric format. Keep the old launcher and unit until you verify the replacement. **The sample unit disables bearer authentication by default.** To retain it, set `DECISION_TOKEN_FILE` to your existing token file's absolute path in `service.env` before starting the replacement. Preserve your bind address, proxy settings and rubric directory. Restart the service and verify the client connection.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| `GLIBC_2.34` missing or illegal instruction | Check `uname -m` and `getconf GNU_LIBC_VERSION`. [Build locally](#build-from-source) on a supported host. |
| Cannot bind | Check for an existing gateway first. Use `--port 8189` for a second instance and change the client URL to match. |
| Connection refused from another computer | Use the [gateway machine's private address](README.md#share-on-a-private-network). On a client, `127.0.0.1` points back to the client itself. |
| HTTP 405 on `/mcp` | A browser sends GET. Use a Streamable HTTP client or the [POST check](#verify-mcp). |
| HTTP 401 or 403 | Check any required token or proxy identity. Use the printed hostname and port. For a DNS alias set `--public-host`, for example `my-server:8188`. Requests with an Origin header are rejected. |
| Unknown rubric | Start the sample with `--rubrics examples` in the install directory and check `list_rubrics`. |
| Health works but decisions return 502 | Check the model process, alias, port and System One support. The gateway never loads weights itself. |
| Client times out on the first decision | Allow more time for a cold start. For a single decision, set the client timeout above the gateway's default 300 seconds. |

## Development

From a checkout after `blood pkg fetch`, run the following checks.

```sh
blood check --frozen
blood test --frozen
blood lint
```

The [optional integration tests](https://github.com/Mentioum/decision-mcp/blob/main/tests/test_gateway.py) use a simulated System One endpoint and both generations of the official Python MCP client. Run `uv run --locked pytest -q` with [uv](https://docs.astral.sh/uv/). To test an existing executable, set `TEST_GATEWAY` to its path. No weights or external accounts are needed.

To package an x86-64 Linux build, run `scripts/package-linux.sh` on that platform. It writes the archive and `SHA256SUMS` to `dist/`. Set `BLOOD_TOOLCHAIN_DIR` if the compiler and licence files are outside the standard toolchain directory.
