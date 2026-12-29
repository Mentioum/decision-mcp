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

> **Don't know how to do a step on your machine?**
> Just ask your coding agent something specific—for example: *"Check my RAM and GPU, pick a Clef 2 quant, and run it with llama.cpp"*, *"Run Decision MCP at login on my Tailscale IP"*, or *"Connect this client to `http://<tailscale-ip>:8188/mcp`."*

---

## 1. Run Clef 2 with llama.cpp

Only the machine hosting the model needs `llama.cpp` and weights.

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
llama-server --host 127.0.0.1 --port 8080 --alias clef-2 \
  -hf ggml-org/Clef-2-GGUF:Q4_K_M \
  --sleep-idle-seconds 60 --no-ui
```

Swap `Q4_K_M` for `Q8_0` if you want the larger quant. If you want GPU tuning, larger context (`--ctx-size`/`--batch-size`/`--ubatch-size` set equally), or a background service, ask your agent to tune it for your hardware.

---

## 2. Run Decision MCP

Run Decision MCP on the same machine as `llama-server`. It's a single binary with no runtime dependencies.

On Linux (x86-64), download the release and bind it to your **[Tailscale](https://tailscale.com)** IP so all your devices can reach it privately:

```sh
mkdir -p decision-mcp && cd decision-mcp
curl -fsSL https://github.com/Mentioum/decision-mcp/releases/download/v0.2.0/decision-mcp-linux-x86_64.tar.gz \
  | tar -xz --strip-components=1
./decision-mcp --bind "$(tailscale ip -4)" --rubrics examples
```

It prints your MCP URL: `http://<tailscale-ip>:8188/mcp`.

- **No Tailscale?** Use `--bind 127.0.0.1` for local-only, or your LAN IP (e.g. `--bind 192.168.1.25`) on a trusted LAN. Never expose it to the public internet.
- **Want macOS/source builds, running at login, or Tailscale Serve HTTPS?** See [INSTALL.md](INSTALL.md) or ask your agent.

---

## 3. Connect your agents

Point any Streamable HTTP MCP client on your tailnet at `http://<tailscale-ip>:8188/mcp` (or `http://127.0.0.1:8188/mcp` on the same machine).

### T3 Code

Ask your agent:
> *"Add `http://<tailscale-ip>:8188/mcp` as an MCP server named `decisions`."*

### Codex

```sh
codex mcp add decisions --url http://<tailscale-ip>:8188/mcp
```

### Claude

For **Claude Code**:
```sh
claude mcp add --transport http decisions http://<tailscale-ip>:8188/mcp
```

For **Claude Desktop** (or other JSON-configured clients), add `decisions` to `mcpServers`:
```json
{
  "mcpServers": {
    "decisions": { "url": "http://<tailscale-ip>:8188/mcp" }
  }
}
```

### Pi

```sh
pi mcp add decisions --url http://<tailscale-ip>:8188/mcp
```

### Test it

Start a new session and ask your agent to call **`status`** on `decisions` (checks the connection without loading the model), then try **`evaluate`** or **`classify`** (with the sample `support@1` rubric).

---

## More documentation

- [Extra setup & troubleshooting (`INSTALL.md`)](INSTALL.md) — building from source, running at login, Tailscale Serve HTTPS, and common fixes.
- [Tools, REST API & config (`docs/reference.md`)](docs/reference.md) — all 8 MCP tools, custom rubrics, flags, and optional bearer-token / Tailscale user auth.
- [`pkg/mcp.http`](pkg/mcp.http/README.md) — the Blood Streamable HTTP MCP package used by this repo.

[MIT License](LICENSE) · Clef 2 weights are Apache 2.0.
