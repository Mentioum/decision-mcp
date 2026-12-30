# mcp.http

A stateless, tools-only Streamable HTTP server for Blood. Mount it inside a Blood HTTP application and implement the tool calls. The package handles JSON-RPC framing, protocol negotiation, discovery, tool listings, and MCP result envelopes. It has no dependency on the decision gateway, an inference engine or Python.

## Run a complete example

With [Blood 0.0.26](https://github.com/anomalyco/blood/blob/v0.0.26/README.md#get-started), Git and Clang 16+, run these commands from the [repository root](../..).

```sh
blood pkg fetch
blood run echo.main
```

Connect a Streamable HTTP client to `http://127.0.0.1:8190/mcp` with no credentials, or send a request from another terminal using curl 7.82+.

```sh
curl --fail-with-body http://127.0.0.1:8190/mcp \
  -H 'Accept: application/json, text/event-stream' \
  --json '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"echo","arguments":{"message":"Hello"}}}'
```

The response carries the same message in `result.structuredContent` and as JSON text in `result.content[0].text`.

## Use it in your own project

Use Blood 0.0.26. In a new directory, save the following as `package.blood` and copy [the echo program](../../examples/echo/main.blood) into `main.blood`. For an existing workspace, merge the dependencies into the member package and the grants into `workspace.blood`.

```blood
Package {
    name: "echo"
    entry: "echo.main"
    toolchain: "0.0.26"
    deps: [
        Dep {
            name: "mcp.http"
            source: .Git {
                url: "https://github.com/Mentioum/decision-mcp.git"
                tag: "v0.3.0"
                path: "pkg/mcp.http"
            }
            caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler]
        }
        Dep { name: "http", source: .Blood, caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler] }
    ]
    grants: [
        Grant { via: ["http", "schedule"], caps: [.Clock] }
        Grant { via: ["http", "tls"], caps: [.Fs] }
        Grant { via: ["http", "tls.io"], caps: [.Fs, .Net] }
    ]
}
```

Run `blood pkg lock`, `blood check --frozen`, and `blood run echo.main`. Commit the generated `package.lock` to pin the source revision and hashes. The grants above are for Blood's HTTP dependency. The MCP adapter itself opens no sockets and reads no configuration.

## API

Create one `mcp.http.Server` at startup. Declare each tool with a name, description and object input schema. For example, derive `std.Json` and `std.JsonSchema` on a `Message` struct and use `Message.json_schema()`. Output schemas and behavioral annotations are optional. Duplicate or invalid names and non-object schemas produce `mcp.http.BadCatalog` at startup.

Call `server.receive(req)` in your handler. It returns one of two outcomes.

```blood
match server.receive(req) {
    .Reply(response) => response
    .Call(call) => {
        let args = call.decode<Message>() ?? return call.error("Supply a message string")
        call.success(args)
    }
}
```

- `.Reply` is a complete `http.Response`. Return it unchanged.
- `.Call` exposes the registered `call.name`, raw JSON object `call.arguments`, and `call.decode<T>()`. Dispatch on the name when serving multiple tools. Your application validates constraints and owns any side effects.
- `call.success(object)` accepts a JSON-encodable object. `call.text(message)` returns plain text. `call.error(message)` reports an application error with `isError: true`. Avoid sending private inputs or backend errors in messages.

## Transport contract

The host chooses the route and listener, validates Host, sets request limits, and applies any access control. The echo example binds only to loopback. To match a custom HTTP body limit, call `server.receive_with_limit(req, max_bytes)` with a byte count up to `mcp.http.MAX_PAYLOAD_BYTES`. The adapter rejects browser Origin headers. Keep slow tool handlers off the HTTP reactor. The [decision gateway](../../gateway/http.blood) uses Blood's worker pool for this.

The adapter uses Blood's `http` and `jsonrpc` packages directly. It owns the `mcp.http` namespace. Blood 0.0.26 refuses a local package nested under a fetched package's name, so this workspace does not import the separate `mcp` core.

- Handshake clients can use `initialize`, `notifications/initialized`, `ping`, `tools/list` and `tools/call`. Supported revisions are 2025-03-26, 2025-06-18 and 2025-11-25.
- The 2026-07-28 revision uses `server/discover`, per-request metadata, and matching `MCP-Protocol-Version`, `MCP-Method` and tool-call `MCP-Name` headers. Discovery and list results use a zero-duration private cache policy.
- One JSON-RPC message per POST. Requests receive JSON responses. Notifications and incoming responses receive HTTP 202. GET and DELETE return 405. No session ID is allocated. JSON-RPC batches, server-initiated messages, SSE streams, progress, resumability, prompts and resources are outside this package's scope.
