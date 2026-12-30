# Decision MCP changelog

## [0.4.0](https://github.com/Mentioum/decision-mcp/releases/tag/v0.4.0) · 30 December 2026

### [Rubric to tool](docs/reference.md#rubric-to-tool) ([#5](https://github.com/Mentioum/decision-mcp/pull/5))

- `create_rubric` now exposes a read-only MCP tool under the rubric name by default. Pass `expose_as_tool: false` to opt out, including when the name matches a built-in tool.
- Use `set_rubric_tool` to show, hide or switch the active version without restarting. Existing rubrics and files without the setting keep their previous behaviour.
- The server now identifies itself as `decision_mcp` during MCP discovery. Client aliases and the `/mcp` URL stay the same.

[Try the one-prompt spam checker](README.md#turn-a-rubric-into-an-mcp-tool) · [Full diff](https://github.com/Mentioum/decision-mcp/compare/v0.3.0...v0.4.0)

## [0.3.0](https://github.com/Mentioum/decision-mcp/releases/tag/v0.3.0) · 30 December 2026

### Manage rubrics and models without a restart ([#3](https://github.com/Mentioum/decision-mcp/pull/3))

- Read, create, edit and delete rubric versions through MCP. Editing `support@1` publishes a higher version and keeps the original available. Deleting a file-backed version leaves its source file intact.
- Register model IDs, switch the default and remove unused IDs. Configure each model on the backend before adding it to the gateway.
- Changes apply to new MCP and REST requests immediately. A batch already in progress keeps its original rubrics and models.

### Tune capacity and request limits ([#4](https://github.com/Mentioum/decision-mcp/pull/4))

- Set queue capacity, inference concurrency, HTTP body size, batch size, question count and text length with flags or environment variables. MCP advertises the configured input limits.
- Check `status` or `GET /health` for effective limits, running and waiting decisions, and available capacity. MCP discovery remains responsive when the queue fills.
- Read large saved rubrics over MCP even after lowering the request size limit.
- The Blood package `mcp.http` 0.2.0 adds `receive_with_limit` so applications can match the host's HTTP body limit.

### Upgrading from 0.2.1

**Every client with gateway access can now change rubrics and model settings.** Review [access controls](docs/reference.md#optional-access-controls) before upgrading a shared gateway.

Keep your existing rubric directory. The first successful edit creates `.decision-mcp.state` there, or in the working directory if you omit `--rubrics`. Use `--state-file` to choose a writable location and back it up with your rubrics. After the first model change, the saved model list takes precedence over `--models`.

[Management examples](docs/reference.md#managing-rubrics-and-models) · [Configuration and defaults](docs/reference.md#configuration) · [Full diff](https://github.com/Mentioum/decision-mcp/compare/v0.2.1...v0.3.0)

## [0.2.1](https://github.com/Mentioum/decision-mcp/releases/tag/v0.2.1) · 29 December 2026

- Added native archives for Linux ARM64, Apple Silicon and Windows x64 preview. The Linux x86-64 build now runs without AVX2.
- Added shell and PowerShell installers that verify SHA-256 checksums and preserve existing installations.
- Documented the three-step setup and a local Claude Desktop bridge for private networks.

## [0.2.0](https://github.com/Mentioum/decision-mcp/releases/tag/v0.2.0) · 29 December 2026

- Shipped a native Blood gateway for Linux x86-64 with eight MCP tools, REST endpoints and versioned JSON rubrics.
- Published the standalone `mcp.http` 0.1.0 transport and an echo server example.
