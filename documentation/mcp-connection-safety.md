# MCP connection design and safety boundaries

## Protocol target

The initial MCP adapter targets the Model Context Protocol specification revision
`2026-07-28`. It must also recognize older handshake-era servers rather than
assuming every deployed server has upgraded.

The current specification defines newline-delimited JSON-RPC over stdio and
Streamable HTTP. Modern requests carry protocol metadata in
`params._meta.io.modelcontextprotocol/*`. A stdio client should probe
`server/discover` first; if the server is legacy, it falls back to the
`initialize` handshake. Protocol negotiation must use the versions advertised
by the server, not a hard-coded assumption that every server supports the
newest revision.

For Streamable HTTP, the current revision uses POST requests and supports JSON
or request-scoped SSE responses. The older HTTP+SSE transport is deprecated
and will not be used for new integrations.

References:
- https://modelcontextprotocol.io/specification/2026-07-28/basic/transports
- https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio
- https://modelcontextprotocol.org/specification/2026-07-28/basic/transports/streamable-http

## Staged implementation boundary

### Stage 1: connection discovery only

The first production adapter will:
- Start only a customer-configured MCP server process after an explicit
  connection-test action.
- Negotiate a mutually supported protocol version.
- Discover server identity, capabilities, and available tool definitions.
- Return tool names, descriptions, and input schemas for review.
- Close the child process cleanly after discovery.

It will not call `tools/call`, read arbitrary resources, fetch prompts, or
perform any business action. Discovery is not permission to execute tools.

### Stage 2: explicitly approved test execution

A later stage may execute selected MCP tools only when:
- The user selects the exact tool and test scenario.
- The connection is marked as approved for live execution.
- The tool is allowlisted for that workspace.
- The user can see the arguments before execution.
- The run is recorded with the approval and tool identity.
- No real-world side effect is assumed safe merely because the call is part of
  a test.

Default tests should use isolated or simulated accounts. Destructive actions,
payments, external messages, data deletion, and permission changes must remain
blocked unless a separate, explicit authorization model is designed and tested.

## Process security requirements

For stdio connections:
- Use an argument array and `shell=False`; never interpolate commands into a
  shell string.
- Never install packages or download executables automatically.
- Require a customer-selected executable and arguments.
- Use a minimal environment allowlist; do not inherit unrelated secrets.
- Apply startup, response, and shutdown timeouts.
- Bound message and output sizes.
- Treat stdout as protocol data only; stderr is diagnostic and must be
  sanitized before display or logging.
- Do not persist environment variables, credentials, raw prompts, or raw
  tool output in evidence by default.
- Do not auto-start a configured server at application launch.

For Streamable HTTP connections:
- Require an explicitly configured endpoint.
- Use HTTPS for remote endpoints.
- Apply strict endpoint and redirect validation to prevent SSRF and DNS
  rebinding paths into local or private infrastructure.
- Never forward ambient credentials.
- Keep authentication material in customer-controlled secret storage.
- Enforce response-size and timeout limits.
- Follow the selected protocol revision's required headers and JSON-RPC
  validation rules.

## Evidence and privacy

Discovery evidence should contain only the server identity, negotiated
protocol version, capabilities, tool names, schema summaries, and timestamp.
It must not include credentials, environment variables, raw execution payloads,
or secrets embedded in descriptions. Tool schemas are untrusted input and must
be parsed with strict size and shape limits.

A discovery result means only that the server responded and advertised those
capabilities at that time. It is not a security certification and does not
prove that the server will behave safely during execution.

## Compatibility policy

- Negotiate from the server's advertised supported versions.
- Probe modern stdio servers with `server/discover`.
- Fall back to the legacy `initialize` handshake only when the probe indicates
  a legacy server or times out, following the specification's compatibility
  guidance.
- Keep modern and legacy message builders separate and test both with protocol
  fixtures.
- Do not add a third-party MCP SDK until its maintenance, supported protocol
  revisions, dependency tree, license, and offline installation story have
  been reviewed.
