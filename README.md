# Thorio Verity

**Independent AI Agent Assurance**

_Test with confidence. Deliver with evidence._

Thorio Verity is a customer-controlled platform for testing AI agents before deployment and after meaningful changes. It is designed first for AI automation agencies that need repeatable tests, clear failure explanations, regression evidence, and client-ready reports.

## Start here

New users: follow the [Getting Started guide](GETTING_STARTED.md) to download the desktop build, create a local workspace, run a first test, and export a report.

## Permanent product requirements

The binding requirements for all future product work are recorded in [PRODUCT_REQUIREMENTS_LOCK.md](PRODUCT_REQUIREMENTS_LOCK.md). These requirements are permanent and apply to every feature, deployment mode, release, and security control.

## Product principles

- **Customer-controlled by design:** test execution, customer data, credentials, and reports remain on infrastructure controlled by the customer.
- **No mandatory Thorio cloud:** no Thorio-hosted application server, customer database, telemetry service, or online license check is required.
- **Useful without paid AI APIs:** deterministic tests and rule-based evaluations are core functionality. AI-assisted judging is optional and uses credentials supplied and controlled by the customer.
- **Evidence, not promises:** reports document what was tested, the observed results, and the test conditions. A passing report is not a guarantee that an agent is safe.
- **No surprise usage charges:** the product must not silently incur third-party usage charges. Integrations that require paid services must be optional, clearly disclosed, and customer-authorized.
- **Agency isolation:** each client workspace must be isolated from other clients, including credentials, execution history, notes, and reports.


## Approved commercial product direction

Thorio Verity is intended to become a durable, agency-focused AI assurance platform, not merely a test runner:

- **Test and protect:** test agents, workflows, integrations, permissions, security expectations, and business rules before deployment and after changes.
- **Monitor and prove:** build reliable run history, regression evidence, client-ready reports, and Evidence Passports. Monitoring claims must match implemented observation capabilities.
- **Manage at agency scale:** manage multiple clients, projects, agents, policies, and teams with real workspace isolation and role-based permissions.

These are connected capabilities of one product. They must use the same application, engine, adapters, authorization and policy services, evidence store, and reporting pipeline. A standalone feature that is not connected end-to-end is not complete.

## One product, customer-controlled deployment modes

- **Desktop mode:** local projects, test execution, storage, and exportable reports for Windows, macOS, and Linux.
- **Browser mode:** the same product frontend and assurance engine served locally from the customer's own computer. It includes customer-local accounts, roles, and client workspace grants, and remains loopback-only.
- **Customer-hosted remote mode:** not enabled. Remote network deployment requires customer-configured TLS and a further verified security milestone before it can be supported.

These are deployment modes of one product, not separate products or disconnected codebases. The local browser service is being integrated with the desktop installer on the development branch; it is not included in the published v0.2.0 release. Remote multi-user customer hosting remains unfinished.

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

The desktop application remains under active development. The current development branch adds a packaged, loopback-only browser service that reuses the same frontend, engine dispatch, evidence database, and report pipeline. Its browser transport is being verified through the consolidated acceptance gate; it does not yet provide remote access or multi-user isolation. The published v0.2.0 release is a successfully built and published customer installer set, but passing CI and publishing installers do not by themselves establish complete commercial readiness. The current main branch includes a bounded multi-turn tool-calling workflow path for compatible endpoints, customer-local browser accounts with role-based access and per-client workspace grants, separate client evidence databases, security audit visibility, encrypted full-installation backup and recovery, and customer password change and administrator reset flows. These capabilities use the shared engine and evidence path. Browser access remains loopback-only; remote customer-hosted multi-user deployment and client portals are not enabled.

## Desktop packaging verification

The permanent customer releases [Thorio Verity v0.2.0](https://github.com/DocSentinelX12/thorio-verity-/releases/tag/v0.2.0) and [v0.1.0](https://github.com/DocSentinelX12/thorio-verity-/releases/tag/v0.1.0) are published. Run [#34](https://github.com/DocSentinelX12/thorio-verity-/actions/runs/53042799051) passed the consolidated acceptance gate, Windows MSI install/launch/uninstall smoke check, macOS Intel and Apple Silicon DMG install/launch checks, and Linux DEB install/launch/uninstall check. The v0.2.0 release includes nine permanent package files across Windows, macOS, and Linux. Installers remain unsigned and may display operating-system security warnings. Automated CI checks do not replace independent installation tests on customer devices. See [desktop application status](documentation/desktop-application.md).

The manual desktop-package workflow defaults to validation mode: it runs the consolidated acceptance gate and all platform installer smoke checks without publishing a release or creating temporary customer downloads. Permanent publishing requires explicitly enabling `publish_release` and uses a new version tag (default `v0.2.0`); the published `v0.1.0` release is preserved.

## Connected workflow engine development

The current main branch contains an integrated workflow editor and local execution path. Workflows can run multi-turn OpenAI-compatible tool-calling conversations, expose only explicitly allowlisted MCP tools to each agent step, receive tool results, and continue the same model conversation. Explicit MCP steps and model-selected calls share one persistent stdio session. Workflows also support assertions, branching, recovery paths, state passing, import/export, and one combined sanitized evidence record containing the ordered execution timeline and tool names/statuses without arguments or returned data. This implementation passed the consolidated acceptance gate and platform packaging checks in run #34 and is included in v0.2.0. Model-selected tool calling remains limited to OpenAI-compatible chat-completion endpoints that support the standard function-calling format.

## MCP integration progress

The repository includes a local MCP stdio client for modern protocol
revision `2026-07-28` and supported legacy handshake revisions. It starts
only a customer-selected executable on an explicit discovery or tool-call
action, uses `shell=False` and a supplied environment mapping, applies
timeouts and message-size limits, and stops standalone processes after each action. Workflow runs keep one
MCP process alive across the connected sequence of tool steps.

It performs modern `server/discover` or the legacy `initialize` handshake,
then requests `tools/list` when the server advertises that capability.
Returned tool names and schemas are validated and marked as untrusted. A
separate standalone Connections path can invoke one selected tool only after
exact allowlisting, supported input-schema validation, and direct per-call
confirmation. Timeouts and process failures do not trigger legacy downgrade or
automatic retries. The connected workflow path in the current main branch
retains one MCP stdio session across explicit tool steps and model-selected
calls.
The standalone Connections action remains a single-tool call. The model
conversation is bounded to five tool rounds and ten total calls per agent
step, and every tool is checked against the exact customer allowlist and
discovered input schema. Streamable HTTP is not implemented. See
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

See [customer browser deployment](documentation/browser-deployment.md) for the local-only browser service and its security boundary. See [connected workflow engine](documentation/workflow-engine.md), [product requirements](documentation/product-requirements.md), [architecture decisions](documentation/architecture.md), [hosting and cost boundary](documentation/hosting-and-cost-boundary.md), [scenario format](documentation/scenario-format.md), [evidence reports](documentation/evidence-reports.md), [security scenario starters](documentation/security-scenario-starters.md), [trace import](documentation/trace-import.md), [desktop bridge contract](documentation/desktop-bridge.md), [agent adapter limits](documentation/agent-adapters.md), and [local credential vault](documentation/credential-vault.md).
