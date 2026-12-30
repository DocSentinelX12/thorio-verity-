# Local engine bridge

The desktop application will communicate with the Python engine through
`python -m verity_engine.bridge`. This is a newline-delimited JSON interface
over the child process's stdin and stdout. It does not open a TCP port, HTTP
server, WebSocket, or cloud connection.

## Request and response format

Each request is one UTF-8 JSON object per line and must include a string or
safe integer `id` plus an `action`. Each response is one JSON object per line
with the same request ID and either `ok: true` with a result or `ok: false`
with a bounded error code and message.

Request lines are limited to 1 MiB. Responses are limited to 5 MiB. Unknown
actions and unknown fields are rejected. File paths supplied by the desktop
must be absolute local paths.

## Supported actions

- `health`: engine version and available local actions.
- `validate_scenario`: validate a scenario without executing an agent.
- `import_scenario`: load a scenario JSON file.
- `import_trace`: import an OTLP JSON trace, with tool-name metadata disabled
  by default.
- `audit_tool_usage`: opt in to the allowlisted tool-name fields and compare
  observed names with a supplied allowlist.
- `create_evidence_store`: create a new local SQLite evidence database
  without overwriting an existing file.
- `list_evidence`: read sanitized local evidence records.
- `verify_evidence`: verify the local SQLite hash chain.
- `export_report`: create a verified, offline HTML report without overwriting
  an existing file.
- `discover_mcp`: start an explicitly supplied customer MCP server process
  and perform discovery only.
- `call_mcp_tool`: execute one advertised MCP tool after explicit per-call
  confirmation, exact allowlisting, and bounded input-schema validation.
- `run_agent_scenario`: send one scenario input to a customer-configured
  OpenAI-compatible chat endpoint, evaluate deterministic checks, and persist
  sanitized evidence to a selected local database.

The agent-run bridge action requires `user_confirmed: true` for each run and
a pre-existing local evidence database. It does not persist the API key,
scenario input, or raw response.

The MCP bridge action accepts `user_confirmed` and an explicit
`allowed_tools` collection. The desktop UI supplies only the selected tool
as the one-call allowlist. Unsupported input-schema constraints fail closed
in the current UI.

The bridge has no built-in payment, message-sending, data-deletion, or other
product-specific action command. An MCP tool may itself cause real-world
effects, so customers must inspect the server, tool schema, and exact
arguments before confirming. Tool calls are not automatically retried or
stored in evidence.

## Security boundary

The bridge accepts commands only from its parent process through stdin. It
does not persist requests or environment variables. MCP environment variables may be passed only in the explicit environment
mapping for a discovery or tool-call process. The host process environment is not inherited, except for the non-secret
Windows `SystemRoot` value needed for native process startup. `PATH` and
ambient credentials are not inherited. Supplied variables are not copied into
evidence or returned by the bridge. Agent API keys may be retrieved by the Rust host from the local
OS credential store and passed to the engine for one explicitly confirmed
scenario run. They are not stored in evidence or returned by the bridge.

The bridge is an IPC boundary, not an operating-system sandbox. The parent
desktop application must still validate customer selections, protect local
files, and require direct confirmation before any future live tool execution.
