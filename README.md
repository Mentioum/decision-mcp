# ![Decision MCP](docs/banner.png)

**Decision MCP** lets agents and applications ask a local model to classify a message, choose an option or score a result. Save a set of questions as a versioned **rubric** to apply the same rules every time.

The gateway is a single [Blood](https://github.com/anomalyco/blood) executable. It serves eight MCP tools and a REST API. On a trusted private network, **the URL is all a client needs**.

[Connect](#connect-an-agent) · [Agent setup](#with-a-coding-agent) · [Linux install](#by-hand-on-linux) · [Run a model](#run-a-model) · [Private networks](#share-on-a-private-network) · [API](docs/reference.md) · [`mcp.http`](https://github.com/Mentioum/decision-mcp/tree/main/pkg/mcp.http)

## Connect an agent

If someone gave you a gateway URL, skip installation. Otherwise, [start the gateway](#install-the-gateway) first.

Choose **Streamable HTTP** in your MCP client, name the server `decisions` and paste the URL ending in `/mcp`. Leave authentication empty unless the operator enabled it. The examples below use a local gateway. Substitute your private URL for a remote one.

**T3 Code** · Ask your agent to add `http://127.0.0.1:8188/mcp` as an MCP server named `decisions` in the current environment.

**Codex**

```sh
codex mcp add decisions --url http://127.0.0.1:8188/mcp
```

**Claude Code**

```sh
claude mcp add --transport http decisions http://127.0.0.1:8188/mcp
```

<details>
<summary>Clients that use a JSON server map</summary>

Merge this entry into your existing configuration. Keep the other servers.

```json
{
  "mcpServers": {
    "decisions": { "url": "http://127.0.0.1:8188/mcp" }
  }
}
```

</details>

Start a new client session and ask it to **call `status` on `decisions`**. A working connection returns `"status":"ok"`. The value `"inference":"not probed"` is expected. This check leaves the model asleep.

## Install the gateway

### With a coding agent

Copy this prompt into your agent. Add your private URL if someone already hosts the gateway.

```text
Set up Decision MCP for this client using
https://raw.githubusercontent.com/Mentioum/decision-mcp/main/README.md
Reuse an existing gateway if available. Otherwise install the verified release
on loopback and load the sample rubric. Preserve my other MCP servers.
Call status and list_rubrics. Report the URL, how to restart the gateway,
and whether a decision actually ran. Skip model downloads unless I ask.
```

### By hand on Linux

The [release](https://github.com/Mentioum/decision-mcp/releases/tag/v0.2.0) runs on x86-64 Linux with glibc 2.34+ and an Intel Haswell, AMD Zen or newer CPU. You need `curl`, `sha256sum` and `tar`. No Python, compiler or root access is required. You can also [build from source](INSTALL.md#build-from-source).

**Terminal 1** · In a writable directory, paste this block once. It creates a fresh folder, checks the download and starts the gateway with the [sample rubric](examples/support-v1.json).

```sh
(
  set -eu
  mkdir decision-mcp-0.2.0
  cd decision-mcp-0.2.0
  release=https://github.com/Mentioum/decision-mcp/releases/download/v0.2.0
  curl -fsSLO "$release/decision-mcp-linux-x86_64.tar.gz"
  curl -fsSLO "$release/SHA256SUMS"
  sha256sum -c SHA256SUMS
  tar -xzf decision-mcp-linux-x86_64.tar.gz --strip-components=1
  exec ./decision-mcp --rubrics examples
)
```

Leave that terminal open. Stop with Ctrl+C. To start it again, run `cd decision-mcp-0.2.0 && ./decision-mcp --rubrics examples` from the parent directory. For automatic startup, see the [Linux user service](INSTALL.md#run-at-login).

**Terminal 2** · Check that the gateway is listening and the sample rubric loaded.

```sh
curl -fsS -w '\n' http://127.0.0.1:8188/health
curl -fsS -w '\n' http://127.0.0.1:8188/v1/rubrics
```

Look for `"status":"ok"` and `support@1`. You can now [connect an agent](#connect-an-agent). These checks and tool discovery work before you install a model.

## Run a model

Only the gateway machine needs a model. If it already serves `clef-2` at `http://127.0.0.1:8080/v1/systemone`, [try a decision](#try-a-decision).

Use a [llama.cpp server with Clef 2 support](INSTALL.md#install-llama-server). The first run downloads about **34 GB** of [Clef 2 weights and a projector](https://huggingface.co/ggml-org/Clef-2-GGUF). Check the model licence and available disk and memory first. [Already have the files?](INSTALL.md#use-local-model-files)

**Terminal 2** · Start the model on the same machine and leave it running.

```sh
llama-server --host 127.0.0.1 --port 8080 --alias clef-2 \
  --hf-repo ggml-org/Clef-2-GGUF:Q4_K_M \
  --ctx-size 4096 --batch-size 4096 --ubatch-size 4096 \
  --parallel 1 --sleep-idle-seconds 60 --no-ui
```

### Try a decision

After the model loads, ask your agent to use `classify` with rubric `support@1` on the message below. Or run the equivalent REST request in **Terminal 3** with curl 7.82+. If your server lacks the sample rubric, [try `evaluate`](INSTALL.md#verify-mcp).

```sh
curl --fail-with-body --json '{
  "state": "I was charged twice for the same order. Can you refund one payment?",
  "rubric": "support@1"
}' http://127.0.0.1:8188/v1/decisions
```

Look for probabilities under `answers.billing.noul` and `answers.outage.noul`. In our Clef 2 run, billing scored 0.993 and outage scored 0.015. Only billing met the rubric's 0.65 threshold, so the result included `"selected":["billing"]`. Scores can vary. The application decides what to do next.

## Share on a private network

The default listener is local to this computer. To share over Tailscale, stop the gateway and run this from its installation directory.

```sh
./decision-mcp --bind "$(tailscale ip -4)" --rubrics examples
```

Paste the printed URL into each client. On a LAN, use the server's own private IPv4 address instead, for example `--bind 192.168.1.25`. Keep the model on loopback.

**Anyone who can reach the gateway can use it by default.** Limit access with network rules. LAN HTTP is unencrypted. Keep the gateway off the public internet. [Private HTTPS and bearer tokens](docs/reference.md#optional-access-controls) are optional. A cloud agent may still send tool inputs and results to its own provider.

## Next steps

- [Explore the eight tools and REST API](docs/reference.md) or [write your own rubric](docs/reference.md#rubrics).
- [Verify MCP from a terminal](INSTALL.md#verify-mcp), [fix a connection](INSTALL.md#troubleshooting) or [upgrade from Python](INSTALL.md#upgrade-from-01).
- Build your own Blood server with [`mcp.http`](https://github.com/Mentioum/decision-mcp/tree/main/pkg/mcp.http). The [echo example](https://github.com/Mentioum/decision-mcp/tree/main/examples/echo) runs without a model.

[MIT licence](LICENSE) · Model weights have separate licences.
