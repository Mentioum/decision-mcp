# Extra setup & troubleshooting

Start with the [3-step setup in README.md](README.md). This page covers downloads, building from source, running in the background, Tailscale Serve HTTPS and troubleshooting.

> **Tip:** You don't have to wire these up by hand—ask your coding agent to adapt any of these for your OS, GPU, or init system.

## Downloads

Only the host running `llama-server` needs a download. Other machines [connect with the URL](README.md#3-connect-your-agents).

| Host | v0.2.1 archive | Requirements |
| --- | --- | --- |
| Linux x86-64 | [tar.gz](https://github.com/Mentioum/decision-mcp/releases/download/v0.2.1/decision-mcp-linux-x86_64.tar.gz) | glibc 2.34+, no AVX2 requirement |
| Linux ARM64 | [tar.gz](https://github.com/Mentioum/decision-mcp/releases/download/v0.2.1/decision-mcp-linux-arm64.tar.gz) | glibc 2.34+ |
| Mac with Apple Silicon | [tar.gz](https://github.com/Mentioum/decision-mcp/releases/download/v0.2.1/decision-mcp-macos-arm64.tar.gz) | macOS 15 or later |
| Windows x64 preview | [ZIP](https://github.com/Mentioum/decision-mcp/releases/download/v0.2.1/decision-mcp-windows-x86_64.zip) | Windows 10 or 11, [Visual C++ x64 runtime](https://aka.ms/vs/17/release/vc_redist.x64.exe) |

The [shell installer](https://github.com/Mentioum/decision-mcp/blob/v0.2.1/scripts/install.sh) and [PowerShell installer](https://github.com/Mentioum/decision-mcp/blob/v0.2.1/scripts/install.ps1) check SHA-256 before extraction. They leave PATH, existing installations and services alone. To install by hand, compare the archive's hash with [SHA256SUMS](https://github.com/Mentioum/decision-mcp/releases/download/v0.2.1/SHA256SUMS) using `sha256sum` on Linux, `shasum -a 256` on macOS or `Get-FileHash` on Windows. Extract it and open a terminal in the directory with the executable and `examples`.

The macOS binary has an ad hoc signature and is not Apple-notarized. The Windows preview is unsigned. If your device requires a trusted publisher, [build locally](#build-from-source).

### Windows x64 preview

In a new folder, use Windows PowerShell 5.1 or PowerShell 7 to download and run the installer.

```powershell
Invoke-WebRequest -UseBasicParsing https://github.com/Mentioum/decision-mcp/releases/download/v0.2.1/install.ps1 -OutFile install.ps1
.\install.ps1
Set-Location .\decision-mcp-0.2.1
```

If your execution policy blocks scripts, use the ZIP above. [Start Decision MCP](README.md#windows-x64-preview) from the extracted directory. If `VCRUNTIME140.dll` is missing, install the Visual C++ runtime linked in the table.

## Build from source

Install [Blood 0.0.26](https://github.com/anomalyco/blood/blob/v0.0.26/README.md#get-started), Git and Clang 16+. On macOS use Xcode Command Line Tools. On Windows follow [Blood's Windows prerequisites](https://github.com/anomalyco/blood/blob/v0.0.26/docs/windows-bootstrap.md#what-you-need) and use `-o ./decision-mcp.exe` on the last line.

```sh
git clone --depth 1 --branch v0.2.1 https://github.com/Mentioum/decision-mcp.git
cd decision-mcp
blood pkg fetch
blood build --frozen --release decision.main -o ./decision-mcp
```

*(Prefix `blood build` with `BLOOD_CPU=generic` on older x86-64 CPUs.)*

## Run in the background (Linux)

Stop the foreground gateway first. From the folder with the executable, install the binary and [systemd user unit](examples/decision-mcp.service) for a new user service.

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

Use the host and port from the printed URL. These commands assume a local-only gateway. For a Tailscale listener replace `127.0.0.1` with its Tailscale IP.

**Linux and macOS**

```sh
# Check the gateway (does not load the model)
curl -fsS http://127.0.0.1:8188/health

# Run a sample decision
curl --fail-with-body --json '{
  "state": "I was charged twice for the same order. Can you refund one payment?",
  "rubric": "support@1"
}' http://127.0.0.1:8188/v1/decisions
```

**Windows PowerShell**

```powershell
$base = 'http://127.0.0.1:8188'
Invoke-RestMethod "$base/health"
$body = @{ state = 'I was charged twice for the same order.'; rubric = 'support@1' } | ConvertTo-Json
Invoke-RestMethod "$base/v1/decisions" -Method Post -ContentType 'application/json' -Body $body
```

Health returns `status` of `ok` even when the model is asleep. The sample decision should include probabilities for `billing` and `outage`.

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
