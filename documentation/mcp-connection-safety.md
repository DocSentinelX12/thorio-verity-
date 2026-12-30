# MCP connection design and safety boundaries

## Protocol target

The protocol target is Model Context Protocol revision `2026-07-28`.
That revision uses a stateless request model: protocol version, client
identity, and client capabilities travel in each request's
`params._meta`. The legacy `initialize` / `notifications/initialized`
handshake belongs to earlier protocol revisions (through `2025-11-25`).

The current specification defines newline-delimited JSON-RPC over stdio and
Streamable HTTP. A modern server MUST implement `server/discover`; clients
MAY call it before other methods to learn supported versions, capabilities,
and server identity. For stdio backward compatibility, a client supporting
legacy servers should probe discovery and follow the specification's fallback
behavior when the method is unknown or the server is legacy. Version
negotiation must use versions actually advertised by the server, not assume
every deployment supports the newest revision.

The repository currently implements only pure request construction and
response validation for the modern discovery message. It does not yet launch
a process, open a socket, negotiate a live server, or enumerate tools.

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
- Probe modern stdio servers with `server/discover` when supporting both
  current and legacy protocol revisions.
- Treat an unknown-method response as a legacy compatibility signal; do not
  interpret arbitrary process errors or malformed JSON as permission to
  downgrade.
- Implement the legacy `initialize` handshake only in a separate, explicitly
  versioned compatibility module.
- Keep modern and legacy message builders separate and test both with protocol
  fixtures.
- Do not treat a self-reported server name or version as a security identity.
- Do not add a third-party MCP SDK until its maintenance, supported protocol
  revisions, dependency tree, license, and offline installation story have
  been reviewed.


## Implemented local stdio discovery

The current code includes a one-shot `StdioMCPClient` that detects both the
modern `2026-07-28` lifecycle and the legacy handshake lifecycle (through
`2025-11-25` and earlier supported revisions). It is deliberately limited to
discovery:

1. Construction validates a customer-supplied absolute executable path and
   argument array. It does not start the process.
2. Calling `discover()` starts that process with `shell=False`, an explicit
   environment mapping (no inherited ambient environment), and bounded
   response size and timeout.
3. The client probes with `server/discover`. A recognized modern
   `UnsupportedProtocolVersionError` fails closed; other probe errors or a
   timeout trigger a fresh process for the legacy `initialize` handshake.
4. For modern servers, the client sends `tools/list` with per-request
   metadata. For legacy servers, it sends the required
   `notifications/initialized` notification and then `tools/list` using
   handshake-era framing.
5. Tool names, descriptions and input schemas are bounded and validated.
6. The child process is closed after the discovery exchange.

Tool definitions are returned as untrusted server-supplied data. The client
does not execute tools, read resources, retrieve prompts, or make network
requests. Only one tools/list page is currently returned; a next-page cursor
is surfaced for a future explicit pagination action.

The transport does not yet implement Streamable HTTP, tool execution, or
interactive long-lived server sessions. Unsupported modern protocol versions
fail closed.

## Local process trust boundary

An MCP stdio server is executable customer-supplied software. Starting it runs
that program with the operating-system permissions of the Verity process.
`shell=False` prevents shell-string interpretation; it does not sandbox the
program or make it trustworthy.

Before connecting an executable, the customer must verify its source and
publisher. For sensitive environments, run the server under a dedicated
least-privilege operating-system account or customer-managed container with
only the files, network access, and credentials it needs. Verity does not
currently create or enforce OS-level sandboxes. Never pass production secrets
to a server merely because it advertises a tool as read-only. Tool descriptions,
schemas, and server identity are untrusted input and must be displayed as
plain text, not interpreted as instructions or trusted metadata.


## Approved tool-call request construction

The protocol module now includes pure builders for modern and legacy
`tools/call` messages. They require all of the following before constructing
a message:

- The exact tool name is present in an explicit allowlist.
- The caller passes `user_confirmed=True` for that individual call.
- Arguments pass the discovered tool's input schema using the bounded
  validator.
- Arguments are a JSON object and remain within a 64 KiB limit.
- The request identifier and tool name are valid.

If a schema uses unsupported validation keywords, construction is blocked
unless the caller separately sets `allow_incomplete_schema_validation=True`.
Known argument failures cannot be overridden. The eventual UI must show the
schema limitation and exact arguments before allowing this separate override.

These functions only construct a request object. The stdio transport does not
send `tools/call`, and no remote tool is executed by this feature. The
`user_confirmed` flag is a boundary for the future UI/runtime integration,
not a substitute for a real confirmation screen. The eventual UI must display
the exact tool name and arguments and require the customer's direct approval
before any live execution. A workspace allowlist alone is never sufficient.


## MCP input-schema preflight

A standard-library validator now checks a bounded subset of JSON Schema
2020-12 before a future tool invocation. Supported checks include basic JSON
types, required properties, declared properties, additional-property
rejection, enums, constants, string lengths, numeric bounds, array lengths,
and nested item schemas.

It does not claim full JSON Schema conformance. Constraints such as regular
expression patterns, references, composition keywords, and schema-valued
`additionalProperties` are reported as unsupported. In those cases the
validator returns an indeterminate result instead of a pass. This validator
does not invoke tools or change the transport's discovery-only behavior.
