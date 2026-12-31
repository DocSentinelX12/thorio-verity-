# Thorio Verity

**Independent AI Agent Assurance**

_Test with confidence. Deliver with evidence._

Thorio Verity is a customer-controlled platform for testing AI agents before deployment and after meaningful changes. It is designed first for AI automation agencies that need repeatable tests, clear failure explanations, regression evidence, and client-ready reports.

## Product principles

- **Customer-controlled by design:** test execution, customer data, credentials, and reports remain on infrastructure controlled by the customer.
- **No mandatory Thorio cloud:** no Thorio-hosted application server, customer database, telemetry service, or online license check is required.
- **Useful without paid AI APIs:** deterministic tests and rule-based evaluations are core functionality. AI-assisted judging is optional and uses credentials supplied and controlled by the customer.
- **Evidence, not promises:** reports document what was tested, the observed results, and the test conditions. A passing report is not a guarantee that an agent is safe.
- **No surprise usage charges:** the product must not silently incur third-party usage charges. Integrations that require paid services must be optional, clearly disclosed, and customer-authorized.
- **Agency isolation:** each client workspace must be isolated from other clients, including credentials, execution history, notes, and reports.

## Planned editions

1. **Desktop Professional** — local projects, local test execution, local storage, and exportable reports for Windows, macOS, and Linux.
2. **Business Self-Hosted** — customer-deployed multi-user edition with isolated client workspaces, team permissions, and client-facing report access.

Both editions are intended to share the same assurance engine. The Business edition is deployed and operated by the customer, not hosted by Thorio.

## Initial capabilities

- Agent profiles and supported connection adapters
- MCP connectivity and supported trace imports
- Scenario-based testing with expected-versus-actual results
- Deterministic business-rule and permission checks
- Security-oriented test scenarios, including prompt-injection and data-exposure checks
- Regression comparisons across agent versions and configurations
- Evidence Passport with test conditions, results, history, and integrity metadata
- Official and agency-branded offline HTML reports with local evidence-chain verification
- Client workspaces and role-based access in the self-hosted edition
- Offline-capable local operation and locally verifiable license files

## Current status

The repository contains the initial product specifications and a growing local assurance engine: deterministic scenario checks, sanitized SQLite evidence history, portable Evidence Passports, official and white-label offline HTML reports with store-backed hash-chain verification, privacy-filtered OTLP JSON trace import with optional tool-name auditing, agent profiles, regression comparison, repeatable suite execution, modern/legacy local MCP stdio discovery, a local JSON-line bridge, and the first Tauri desktop shell with offline dashboard, one-shot customer-controlled agent scenario tests, explicit MCP tool calls, local evidence history, native file dialogs, OS credential storage, and offline report export. The engine currently relies on Python's standard library and does not require paid AI APIs. Its optional OpenAI-compatible adapter uses customer-supplied endpoints and credentials; local model endpoints can be used without an API key. It is still an early development product, not a complete commercial release.

## Desktop application progress

The first cross-platform Tauri desktop shell is in the repository under
`apps/desktop`. Its frontend is static and local. A PyInstaller build script
creates a native engine executable for the current OS; release builds must
produce separate native sidecars for Windows, macOS, and Linux. The desktop
screens currently support scenario validation, offline evaluation of captured responses without provider calls, and one-shot testing through
customer-controlled OpenAI-compatible endpoints, MCP discovery and explicitly
approved single-tool calls, native file pickers, local evidence workspace
creation, evidence listing/verification, and offline HTML report export.
OS-native credential storage is now available. Multi-turn agent orchestration
and verified installers remain under development. See [desktop application status](documentation/desktop-application.md). The latest successful packaging run produced Windows x64 MSI/NSIS, Apple Silicon macOS app/DMG, and Linux x64 DEB/RPM/AppImage artifacts, and the archives were inspected. The workflow now includes an Intel macOS build plus native install/launch/uninstall smoke checks for all target platforms. Those new checks have not run yet. Installers remain unsigned, and successful package creation alone does not establish installation, first-launch, sidecar, or uninstall reliability.

## MCP integration progress

The repository now includes a local MCP stdio client for modern protocol
revision `2026-07-28` and supported legacy handshake revisions. It starts
only a customer-selected executable on an explicit discovery or tool-call
action, uses `shell=False` and a supplied environment mapping, applies
timeouts and message-size limits, and stops the process after each action.

It performs modern `server/discover` or the legacy `initialize` handshake,
then requests `tools/list` when the server advertises that capability.
Returned tool names and schemas are validated and marked as untrusted. A
separate one-call path can invoke one selected tool only after exact
allowlisting, input-schema validation, and direct per-call confirmation.
Timeouts and process failures do not trigger legacy downgrade or automatic
retries. This is direct MCP tool testing, not a complete AI-agent conversation
test. Streamable HTTP is not implemented. See
[MCP connection safety](documentation/mcp-connection-safety.md).

## Non-goals

- A Thorio-hosted SaaS product
- A generic AI-agent proxy or mandatory gateway
- A single opaque “AI safety score”
- Mandatory paid model APIs
- Mandatory third-party free-tier services
- A claim that any finite test suite proves an agent completely safe

## Development status

Early foundation. A local SQLite evidence history now stores sanitized test outcomes, supports retrieval and newest-first history, and verifies a SHA-256 hash chain. The engine also includes an initial privacy-filtered importer for OpenTelemetry OTLP JSON trace exports, immutable agent profile metadata, deterministic comparisons of scenario outcomes across two versions of the same agent, and repeatable suite execution that saves each result with stable agent identity and returns a version-labelled evidence snapshot. The desktop UI can export and reload snapshots for before/after regression comparisons. Portable JSON Evidence Passports can be exported without overwriting existing files and independently checked for accidental modification. Raw agent responses and scenario inputs are excluded from stored records by default. A small execution helper connects scenario runs to evidence persistence.

The deterministic runner currently supports `equals`, `contains`, `not_contains`, `starts_with`, and `ends_with` checks. It validates complete scenarios before adapter invocation and can import portable UTF-8 JSON scenario files (maximum 1 MiB) without third-party packages. It validates the complete scenario, including rejecting unknown fields, before invoking the supplied agent adapter. Portable JSON examples and a v1 JSON Schema are included. Run its tests with `make test` from the repository root (Python 3.10+; standard library only). No production-ready release is available yet. See [the product requirements](documentation/product-requirements.md), [architecture decisions](documentation/architecture.md), [the hosting and cost boundary](documentation/hosting-and-cost-boundary.md), [the initial scenario format](documentation/scenario-format.md), [evidence reports](documentation/evidence-reports.md), [security scenario starters](documentation/security-scenario-starters.md), [trace import](documentation/trace-import.md), and [the desktop bridge contract](documentation/desktop-bridge.md), [agent adapter limits](documentation/agent-adapters.md), and [the local credential vault](documentation/credential-vault.md).
