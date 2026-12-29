# Extra setup & troubleshooting

Start with the [3-step setup in README.md](README.md). This page covers optional extras: building from source, running in the background, Tailscale Serve HTTPS, and troubleshooting.

> **Tip:** You don't have to wire these up by hand—ask your coding agent to adapt any of these for your OS, GPU, or init system.

## Build from source

For macOS, ARM, or older x86-64 CPUs, install [Blood 0.0.26](https://github.com/anomalyco/blood/blob/v0.0.26/README.md#get-started), Git, and Clang 16+:

```sh
git clone --depth 1 --branch v0.2.0 https://github.com/Mentioum/decision-mcp.git
cd decision-mcp
blood pkg fetch
blood build --frozen --release decision.main -o ./decision-mcp
```

*(Prefix `blood build` with `BLOOD_CPU=generic` on older x86-64 CPUs.)*

## Run in the background (Linux)

From your `decision-mcp` directory, install the binary and [systemd user unit](examples/decision-mcp.service):

```sh
install -Dm755 decision-mcp "$HOME/.local/bin/decision-mcp"
install -Dm600 examples/support-v1.json "$HOME/.config/decision-mcp/rubrics/support-v1.json"
install -Dm644 examples/decision-mcp.service "$HOME/.config/systemd/user/decision-mcp.service"
systemctl --user daemon-reload
systemctl --user enable --now decision-mcp
```

Put optional settings in `~/.config/decision-mcp/service.env` (for example `DECISION_BIND=100.x.y.z` — see [all options](docs/reference.md#configuration)), then run `systemctl --user restart decision-mcp`.

For `llama-server` itself, you can run it in a background service with `--sleep-idle-seconds 60` (or ask your agent to set up systemd socket activation / `launchd` so Clef 2 loads on demand and unloads when idle).

## Private HTTPS with Tailscale Serve

If you prefer HTTPS instead of binding directly to your Tailscale IP, leave Decision MCP on `127.0.0.1:8188`, pass `--public-host <machine>.<tailnet>.ts.net:8443` (or `DECISION_PUBLIC_HOST`), and run:

```sh
tailscale serve --bg --https=8443 http://127.0.0.1:8188
```

Connect clients to `https://<machine>.<tailnet>.ts.net:8443/mcp`. Do not enable Tailscale Funnel. For optional bearer tokens or Tailscale login checks, see [docs/reference.md](docs/reference.md#optional-access-controls).

## Quick terminal test

```sh
# Check the gateway (does not load the model)
curl -fsS http://127.0.0.1:8188/health

# Run a sample decision
curl --fail-with-body --json '{
  "state": "I was charged twice for the same order. Can you refund one payment?",
  "rubric": "support@1"
}' http://127.0.0.1:8188/v1/decisions
```

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Connection refused from another machine | Bind `decision-mcp` to your Tailscale/LAN IP (`--bind "$(tailscale ip -4)"`), not `127.0.0.1`. |
| `status` works, decisions return `502` | Make sure `llama-server` is running on `127.0.0.1:8080` with `--alias clef-2` and a build supporting `/v1/systemone`. |
| Timeout on the first decision | Cold-loading Clef 2 takes extra time; raise your MCP client's tool timeout (gateway default is 300s). |
| `403` behind Tailscale Serve / DNS name | Set `--public-host <host>:<port>` to match the URL clients use. |
| Large inputs fail in `llama-server` | Increase `--ctx-size`, `--batch-size`, and `--ubatch-size` equally (e.g. `12288`). |
| `GLIBC_2.34` missing / illegal instruction | [Build from source](#build-from-source) on that host. |

## Development

```sh
blood check --frozen && blood test --frozen && blood lint
uv run --locked pytest -q
```
