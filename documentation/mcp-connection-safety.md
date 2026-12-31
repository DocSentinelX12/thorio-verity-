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

The repository implements local stdio discovery, a standalone explicitly
authorized one-shot tool-call path, and a persistent stdio session used by
the integrated workflow engine for bounded sequential tool calls. It does not
implement Streamable HTTP or a general-purpose network client.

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

Discovery does not call `tools/call`, read arbitrary resources, fetch prompts,
or perform any business action. Discovery is not permission to execute tools.

### Stage 2: explicitly approved one-shot tool execution

The local stdio client now supports one selected tool call only when:
- The user selects the exact advertised tool.
- The tool is included in an explicit per-call allowlist.
- The user confirms that individual call after reviewing its arguments.
- The arguments pass the discovered input schema using the bounded validator.
- Incomplete schema validation requires a separate explicit override.
- The client sends exactly one `tools/call` request and never retries it.
- The result is returned to the local UI but is not persisted by default.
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
- Treat only a JSON-RPC method-not-found response as a legacy compatibility
  signal; timeouts, closed pipes, malformed JSON, and other errors fail closed.
- Implement the legacy `initialize` handshake only in a separate, explicitly
  versioned compatibility module.
- Keep modern and legacy message builders separate and test both with protocol
  fixtures.
- Do not treat a self-reported server name or version as a security identity.
- Do not add a third-party MCP SDK until its maintenance, supported protocol
  revisions, dependency tree, license, and offline installation story have
  been reviewed.


## Implemented local stdio discovery and one-shot tool execution

The current code includes a one-shot `StdioMCPClient` that supports the
modern `2026-07-28` lifecycle and the legacy handshake lifecycle (through
`2025-11-25` and earlier supported revisions). Discovery:

1. Construction validates a customer-supplied absolute executable path and
   argument array. It does not start the process.
2. Calling `discover()` starts that process with `shell=False`, an explicit
   environment mapping (no inherited ambient environment), and bounded
   response size and timeout.
3. The client probes with `server/discover`. A recognized modern
   unsupported-version error fails closed. Only a JSON-RPC method-not-found
   response triggers a fresh process for the legacy `initialize` handshake.
   Timeouts, closed pipes, malformed responses, and all other errors fail
   closed without protocol downgrade.
4. For modern servers, the client sends `tools/list` with per-request
   metadata. For legacy servers, it sends the required
   `notifications/initialized` notification and then `tools/list` using
   handshake-era framing.
5. Tool names, descriptions and input schemas are bounded and validated.
6. The child process is closed after discovery.

The standalone `call_tool()` path repeats discovery and bounded tool
listing, checks the exact tool against an explicit allowlist, validates
arguments, and requires per-call confirmation before sending one
`tools/call` request. It supports bounded pagination, does not auto-retry,
and closes the process after the response. Timeouts and arbitrary process
failures do not trigger a legacy downgrade. Only a JSON-RPC method-not-found
response triggers the legacy handshake path.

The integrated workflow engine can instead open one persistent stdio session,
discover the tools once, and reuse that same child process across sequential
explicit MCP steps and model-selected function calls. The workflow closes the
session in a `finally` cleanup path after success or failure. Model-selected
tools are limited to exact allowlists, compatible function names, supported
input schemas, five model tool rounds, and ten total tool calls per agent
step. Tool calls are not automatically retried.

Tool definitions and results are untrusted server-supplied data. The client
does not read arbitrary resources or retrieve prompts. It does not implement
Streamable HTTP. Unsupported modern protocol versions fail closed.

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
Known argument failures cannot be overridden. The current desktop UI does not
expose the incomplete-schema override; it fails closed for unsupported schema
constraints.

The pure builders construct messages only. The standalone Connections
transport sends one `tools/call` request after discovery, schema validation,
explicit allowlisting, and a direct per-call confirmation flag. The desktop UI
displays the discovered schema and arguments and requires a fresh checkbox
confirmation for each standalone call. The selected tool is the only entry
in that call's allowlist.

Workflow execution uses the same request authorization boundary after the
operator explicitly confirms the complete workflow. The workflow's declared
allowlists are visible in its JSON and the desktop helper. A timeout does not
trigger an automatic retry because the server may have performed the action
before the response was lost. Workflow evidence stores only tool names and
outcomes, never raw arguments or results. A workspace allowlist alone is
never sufficient.


## MCP input-schema preflight

A standard-library validator now checks a bounded subset of JSON Schema
2020-12 before a tool invocation. Supported checks include basic JSON
types, required properties, declared properties, additional-property
rejection, enums, constants, string lengths, numeric bounds, array lengths,
and nested item schemas.

It does not claim full JSON Schema conformance. Constraints such as regular
expression patterns, references, composition keywords, and schema-valued
`additionalProperties` are reported as unsupported. In those cases the
validator returns an indeterminate result instead of a pass. The transport
blocks execution when validation is indeterminate unless a separately
authorized override is supplied. The desktop UI currently does not offer that
override.
