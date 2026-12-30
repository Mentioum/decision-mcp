# ![Decision MCP](docs/banner.png)

**Want to host a local decision model on your own network so all your agents can use it as an MCP tool?**

- Host a decision model on **one machine** (like [Clef 2](https://huggingface.co/ggml-org/Clef-2-GGUF) with [llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/docs/install.md)).
- Put **Decision MCP** in front of it on your private network (we recommend [Tailscale](https://tailscale.com)).
- Connect all your agents across your machines ([T3 Code](#t3-code), [Codex](#codex), [Claude](#claude), [Pi](#pi), etc.) to that one MCP server.

```text
Your agents (T3 Code, Codex, Claude, Pi) ──► Decision MCP (:8188) ──► llama.cpp + Clef 2 (:8080)
```

[Useful for](#useful-for) · [Set up Clef 2](#1-run-clef-2-with-llamacpp) · [Install Decision MCP](#2-run-decision-mcp) · [Connect your agents](#3-connect-your-agents) · [Extra setup](INSTALL.md) · [API & tools](docs/reference.md)

## Useful for

Decision models take a state (text or JSON) and typed questions (`noul` yes/no, `choice`, or `score`) and return calibrated probabilities in a single pass—no prose parsing. Useful for:

- **Classifiers & routing** — triaging tickets, emails, issues, PRs, or logs into categories and owners.
- **Tool-use decisions** — deciding whether an agent should call a tool, ask for more info, or abstain without burning frontier-model tokens.
- **Guardrails & checks** — testing yes/no conditions (secrets/PII, risky actions, policy checks) with configurable thresholds.
- **Scoring & prioritization** — rating urgency, quality, relevance, or severity on an ordered scale.
- **Consistent rubrics** — saving rules as versioned JSON rubrics so every agent applies the exact same criteria privately on your hardware.
- **[Rubric to tool](#turn-a-rubric-into-an-mcp-tool)** — ask an agent to create a spam checker once. Any connected agent can then call `check_email_spam` to assess seven signals in one pass, including whether the email looks legitimate.

> **Don't know how to do a step on your machine?**
> Just ask your coding agent something specific—for example: *"Check my RAM and GPU, pick a Clef 2 quant, and run it with llama.cpp"*, *"Run Decision MCP at login on my Tailscale IP"*, or *"Connect this client to `http://<tailscale-ip>:8188/mcp`."*

---

## 1. Run Clef 2 with llama.cpp

Only the machine hosting the model needs `llama.cpp` and weights. Already have a Decision MCP URL? [Connect your agents](#3-connect-your-agents).

1. **Install `llama.cpp`** — follow the [llama.cpp install guide](https://github.com/ggml-org/llama.cpp/blob/master/docs/install.md) (Homebrew, Nix, Winget, conda-forge) or download a binary from [llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases). You need a recent build with `/v1/systemone` support (`b13298`+).
2. **Pick a Clef 2 quant for your RAM** (from [`ggml-org/Clef-2-GGUF`](https://huggingface.co/ggml-org/Clef-2-GGUF), Apache 2.0):

| Quant | Size | RAM / VRAM needed | Recommendation |
| --- | --- | --- | --- |
| **`Q4_K_M`** | ~34 GB | **40–48 GB+** | **Best default.** Keeps the decision head at `Q8_0`, so accuracy matches `Q8_0` with ~15 GB less memory. |
| **`Q8_0`** | ~50 GB | **64 GB+** | Great on 64–96 GB machines if you have memory to spare. |
| **`BF16`** | ~112 GB | **128 GB+** | Full precision for large workstations/servers. |

*Less than 40 GB RAM?* Clef 2 is a 56B (35B MoE, 3B active) model and won't fit comfortably in 16–32 GB. Ask your agent for a smaller `/v1/systemone` model (like Clef-Flash 9B or Clef 27B) instead.

3. **Start `llama-server`** (loopback only—it auto-downloads the model + projector and sleeps when idle):

```sh
llama-server --host 127.0.0.1 --port 8080 --alias clef-2 -hf ggml-org/Clef-2-GGUF:Q4_K_M --sleep-idle-seconds 60 --no-ui
```

Swap `Q4_K_M` for `Q8_0` if you want the larger quant. If you want GPU tuning, larger context (`--ctx-size`/`--batch-size`/`--ubatch-size` set equally), or a background service, ask your agent to tune it for your hardware.

---

## 2. Run Decision MCP

Install [Decision MCP v0.4.0](https://github.com/Mentioum/decision-mcp/releases/tag/v0.4.0) on the **same machine as `llama-server`**. No Blood compiler, Python or admin access is needed. The installers verify the download and create `decision-mcp-0.4.0` in the current directory.

### Linux and macOS

One command picks the right build for Linux x86-64, Linux ARM64 or Apple Silicon.

```sh
curl -fsSL https://github.com/Mentioum/decision-mcp/releases/download/v0.4.0/install.sh | sh
```

Start the gateway on your **[Tailscale](https://tailscale.com)** IP so your other devices can reach it privately.

```sh
cd decision-mcp-0.4.0
./decision-mcp --bind "$(tailscale ip -4)" --rubrics examples
```

### Windows x64 preview

Download the [Windows ZIP](https://github.com/Mentioum/decision-mcp/releases/download/v0.4.0/decision-mcp-windows-x86_64.zip) and choose **Extract All**, or use the [PowerShell installer](INSTALL.md#windows-x64-preview). Open PowerShell in the folder containing `decision-mcp.exe`.

```powershell
.\decision-mcp.exe --bind (tailscale ip -4) --rubrics examples
```

The gateway prints your MCP URL, such as `http://<tailscale-ip>:8188/mcp`. Leave it running. To restart, repeat the start command from the same folder.

**By default, anyone who can reach the gateway can change rubrics and model settings.** Keep it private and [restrict access](docs/reference.md#optional-access-controls) to trusted clients.

- **No Tailscale?** Use `--bind 127.0.0.1` for local-only access or the server's private LAN address, for example `--bind 192.168.1.25`.
- [Direct downloads, requirements and checksums](INSTALL.md#downloads) · [Build from source](INSTALL.md#build-from-source) · [Run at login](INSTALL.md#run-in-the-background-linux) · [Private HTTPS](INSTALL.md#private-https-with-tailscale-serve)

---

## 3. Connect your agents

Choose **Streamable HTTP** and paste the URL printed by the gateway. Replace `<tailscale-ip>` below with the server’s Tailscale IP. For a local-only gateway use `http://127.0.0.1:8188/mcp`. Leave authentication empty unless you enabled it.

### T3 Code

Ask your agent:
> *"Add `http://<tailscale-ip>:8188/mcp` as an MCP server named `decisions`."*

### Codex

```sh
codex mcp add decisions --url "http://<tailscale-ip>:8188/mcp"
```

### Claude

For **Claude Code**:
```sh
claude mcp add --transport http decisions "http://<tailscale-ip>:8188/mcp"
```

For **Claude Desktop**, use a local bridge because [cloud connectors can't reach your tailnet](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp). Install [Node.js LTS](https://nodejs.org/), open **Settings → Developer → Edit Config**, and merge `decisions` into `claude_desktop_config.json`. Restart Claude Desktop.

```json
{
  "mcpServers": {
    "decisions": {
      "command": "npx",
      "args": ["-y", "mcp-remote@0.21.0", "http://<tailscale-ip>:8188/mcp", "--allow-http", "--protocol", "auto"]
    }
  }
}
```

Use `--allow-http` only on a trusted private network. Clients with native Streamable HTTP support can use the URL directly.

### Pi

```sh
pi mcp add decisions --url "http://<tailscale-ip>:8188/mcp"
```

### Test it

Start a new session and ask your agent to call **`status`** on `decisions` (checks the connection without loading the model), then try **`evaluate`** or **`classify`** (with the sample `support@1` rubric).

---

## Turn a rubric into an MCP tool

![Decision MCP 0.4.0. One prompt. A new MCP tool. Seven email checks become check_email_spam.](docs/rubric-to-tool.png)

A rubric is a set of questions your agent can reuse. Once your agent is connected to Decision MCP, paste this prompt to create a spam checker and publish it in one call.

> Use Decision MCP’s `create_rubric` to create `check_email_spam` version 1. Describe it as “Check an email for spam and phishing using the sender, subject, body and subscription history.” Set `expose_as_tool` to true and the threshold to 0.85. Write one yes/no (`noul`) question for each signal — spam, phishing, scam, advertising, automation, manipulation and legitimate. Distinguish requested newsletters from unwanted promotions.

Any connected agent can now call `check_email_spam` with the email in `state`. All seven scores come back in one pass. If the tool list is cached, refresh it or reconnect.

[See the exact questions, example email and result](docs/reference.md#rubric-to-tool)

## More documentation

- [Changelog](CHANGELOG.md) — release history and upgrade notes.
- [Extra setup & troubleshooting (`INSTALL.md`)](INSTALL.md) — building from source, running at login, Tailscale Serve HTTPS, and common fixes.
- [Tools, REST API & config (`docs/reference.md`)](docs/reference.md) — MCP tools, live rubric and model management, flags, and optional bearer-token / Tailscale user auth.
- [`pkg/mcp.http`](https://github.com/Mentioum/decision-mcp/tree/v0.4.0/pkg/mcp.http) — the Blood Streamable HTTP MCP package used by this repo.

## About me

I’m [Jeremy Hindle (Mentioum)](https://mentioum.net/), co-founder and CTPO at Custodian. I also run [Hindle](https://h1nd.com/), an early-stage fund that backs Y Combinator founders.

---

[MIT License](LICENSE) · Clef 2 weights are Apache 2.0.
