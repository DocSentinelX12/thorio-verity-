# Thorio Verity

**Independent AI Agent Assurance**

_Test with confidence. Deliver with evidence._

Thorio Verity is a customer-controlled platform for testing AI agents before deployment and after meaningful changes. It is designed first for AI automation agencies that need repeatable tests, clear failure explanations, regression evidence, and client-ready reports.

## Start here

New users: follow the [Getting Started guide](GETTING_STARTED.md) to download the desktop build, create a local workspace, run a first test, and export a report.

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
- Separate local SQLite evidence backups that preserve the database safely
- Client workspaces and role-based access in the self-hosted edition
- Offline-capable local operation and locally verifiable license files

## Current status

The repository contains the initial product specifications and a local assurance engine: deterministic scenario checks, sanitized SQLite evidence history, portable Evidence Passports, official and white-label offline HTML reports with store-backed hash-chain verification, privacy-filtered OTLP JSON trace import with optional tool-name auditing, agent profiles, regression comparison, repeatable suite execution, modern/legacy local MCP stdio discovery, a local JSON-line bridge, and a Tauri desktop application with offline captured-response evaluation, one-shot customer-controlled agent scenario tests, explicit MCP tool calls, local evidence history, native file dialogs, OS credential storage, and offline report export.

The desktop application is an early product, not a complete commercial release. The current hosted-provider adapter performs one prompt/response request per scenario. MCP is a separate single-tool testing path, not full multi-turn agent orchestration. The Business Self-Hosted edition, team workspaces, licensing, and client portals are planned and are not included in the current desktop build.

## Desktop packaging verification

GitHub Actions run [#27](https://github.com/DocSentinelX12/thorio-verity-/actions/runs/52931928126) completed successfully on December 31, 2026. All five jobs passed: the consolidated product acceptance gate, Windows x64 MSI build and install/launch/uninstall smoke check, Apple Silicon macOS build and install/launch smoke check, Intel macOS build and install/launch smoke check, and Linux x64 DEB build and install/launch/uninstall smoke check. The workflow also uploaded platform build artifacts.

These are automated CI checks on GitHub-hosted machines. They do not replace independent installation tests on customer devices. Installers are unsigned, so operating systems may display publisher or security warnings. Artifacts from run #27 expire January 7, 2027 under the retention setting active when that run started. Future workflow runs will retain artifacts for 30 days. These are build artifacts, not a permanent public release channel. See [desktop application status](documentation/desktop-application.md).

## MCP integration progress

The repository includes a local MCP stdio client for modern protocol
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

## Development and verification

The local SQLite evidence history stores sanitized test outcomes, supports retrieval and newest-first history, and verifies a SHA-256 hash chain. The engine includes an initial privacy-filtered importer for OpenTelemetry OTLP JSON trace exports, immutable agent profile metadata, deterministic comparisons of scenario outcomes across two versions of the same agent, and repeatable suite execution that saves each result with stable agent identity and returns a version-labelled evidence snapshot. The desktop UI can export and reload snapshots for before/after regression comparisons. Portable JSON Evidence Passports can be exported without overwriting existing files and independently checked for accidental modification. Raw agent responses and scenario inputs are excluded from stored records by default.

The deterministic runner supports `equals`, `contains`, `not_contains`, `starts_with`, and `ends_with` checks. It validates complete scenarios before adapter invocation and can import portable UTF-8 JSON scenario files (maximum 1 MiB) without third-party packages. Run the repository's development test suite with `make test` (Python 3.10+; standard library core). The desktop acceptance gate is `tests/test_product_acceptance.py`. A successful CI run is evidence of the tested build, not a declaration of production readiness.

See [product requirements](documentation/product-requirements.md), [architecture decisions](documentation/architecture.md), [hosting and cost boundary](documentation/hosting-and-cost-boundary.md), [scenario format](documentation/scenario-format.md), [evidence reports](documentation/evidence-reports.md), [security scenario starters](documentation/security-scenario-starters.md), [trace import](documentation/trace-import.md), [desktop bridge contract](documentation/desktop-bridge.md), [agent adapter limits](documentation/agent-adapters.md), and [local credential vault](documentation/credential-vault.md).
