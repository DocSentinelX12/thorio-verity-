# Desktop application implementation

## First native shell

The first desktop shell is Tauri 2.13.1 with a static local frontend and a
Python engine packaged as a platform-specific PyInstaller executable. It
contains the dashboard, Scenario Lab, customer MCP Connections, integrated
workflow editor, evidence history, and offline report screens.

The frontend communicates with the Rust host through allowlisted IPC commands
for local engine requests and native file dialogs. Rust starts one fixed engine
executable for each engine request, sends one bounded JSON-lines request,
closes stdin, reads a bounded response, enforces a per-action process limit
with a short shutdown grace period, and exits. The frontend cannot supply an
executable path or shell command. The optional
`THORIO_VERITY_ENGINE` override is for developer builds only and must be set
outside the application by the developer.

## Shared local browser access

The development branch adds a packaged `verity-browser` process alongside the existing engine executable. The desktop Overview can start and stop this service and open the shared interface in the default browser. The service serves the same `apps/desktop/ui` files and routes API actions directly through the existing `verity_engine.bridge.dispatch` function. It therefore uses the same workflow engine, MCP authorization, evidence database, and report/passport generation rather than a second implementation.

The browser host binds only to `127.0.0.1`, validates the Host and Origin headers plus a random per-process session token, exposes only fixed static assets and one engine API route, and bounds request, upload, and download sizes. It supports browser file upload/download for the shared import/export actions. Browser mode uses temporary API keys only; saved operating-system credentials remain in the desktop shell.

This is local browser access only. Remote network binding, multi-user accounts, agency/client isolation, role-based access, and client portals are not implemented. The service refuses non-loopback binding. See [customer browser deployment](browser-deployment.md). The browser service is not part of the published v0.2.0 release until this branch passes acceptance and platform packaging checks and a new permanent release is deliberately published.

## Current implementation and limitations

- Scenario Lab remains a deterministic one-prompt/one-response test path.
  It compares the returned text with explicit checks.
- The current main branch also includes an integrated bounded workflow
  editor and execution engine. Workflows connect agent steps, conditional
  branches, output passing, explicit MCP steps, and recovery paths. Agent
  steps can use OpenAI-compatible function calling to request only the MCP
  tools explicitly allowlisted for that step. The model receives tool results
  and can continue the same conversation. Explicit MCP steps and
  model-selected calls share one persistent stdio session.
- Each tool-enabled agent step is limited to five model tool rounds and ten
  total tool calls. Tool calls are sequential, schema-validated, explicitly
  allowlisted, and never automatically retried. A failed or timed-out action
  can have changed a real external system; inspect its state before retrying.
- The workflow engine records one sanitized evidence timeline for the run.
  Reports and Evidence Passports include workflow steps, branch decisions,
  and tool names/outcomes, but never raw tool arguments or returned data.
  Evidence hashes detect modification; they are not digital signatures or
  independent proof of authorship.
- Model-selected tool calling is limited to OpenAI-compatible chat-completion
  endpoints that implement the standard function-calling format. It does not
  inspect hidden internal agent actions or provide universal integrations for
  every agent framework.
- The standalone Connections screen still supports one explicitly confirmed
  MCP tool call for direct testing. Workflow execution is the connected
  multi-step path.
- The integrated workflow path passed the consolidated acceptance gate in run [#34](https://github.com/DocSentinelX12/thorio-verity-/actions/runs/53042799051) and is included in the published v0.2.0 installers. The earlier v0.1.0 release remains available and unchanged.
- Each agent scenario run requires a selected local evidence database and
  records sanitized outcomes. Raw prompt and response text are not stored. The
  evidence record includes the adapter type, model, and optional user-reported
  agent name/version labels.
- Native file pickers are implemented for scenarios, databases, executables,
  and report destinations. The Evidence History screen can create a separate
  SQLite backup through SQLite's online backup API. Backup creation refuses to
  overwrite an existing file or the currently selected database. A backup can
  be opened later through Browse and Load evidence to use it as the active
  evidence database.
- The sidecar resource must be built separately for each target OS.
- The permanent v0.2.0 customer release was built and published by run [#34](https://github.com/DocSentinelX12/thorio-verity-/actions/runs/53042799051) on December 31, 2026. All seven jobs passed: the consolidated product acceptance gate, Windows x64 packaging and install/launch/uninstall smoke check, Apple Silicon macOS packaging and install/launch smoke check, Intel macOS packaging and install/launch smoke check, Linux x64 DEB packaging and install/launch/uninstall smoke check, release preparation, and final release publishing. The run verified the integrated workflow changes on main. The permanent [v0.2.0 customer release](https://github.com/DocSentinelX12/thorio-verity-/releases/tag/v0.2.0) contains nine package files. The earlier [v0.1.0 release](https://github.com/DocSentinelX12/thorio-verity-/releases/tag/v0.1.0) remains published. Actions artifacts are not the customer download channel.
- The workflow's successful checks ran on GitHub-hosted machines. They do not
  replace installation and first-use verification on independent customer
  devices. The installers are unsigned and may display operating-system
  publisher or security warnings.
- Windows relies on the supported operating-system WebView2 Runtime; the
  installer does not bundle a separate runtime. Linux saved credentials
  require an available Secret Service implementation.

The repository remains under active development and is not yet a complete commercial product. Application, Cargo, and Python engine version metadata are synchronized at 0.2.0. Version 0.2.0 is now a published permanent customer release. The desktop-package workflow supports validation-only runs by default and publishes only when the explicit publish input is enabled. It checks that the release tag, desktop package, and Python engine versions match. No Actions artifact is used as a customer download.

## Native file selection and local workspaces

The app uses the MIT-licensed `rfd` native dialog library for open/save
selection. Dialogs are limited to specific file types and return local paths
to the desktop UI. No file is uploaded.

Users can create a new SQLite evidence workspace through the engine bridge.
Creation uses exclusive file creation and refuses to overwrite an existing
file. The first version still asks the user to choose a local path; the
application does not silently select a location or move customer files.

## Customer-controlled chat-completion adapter

The local engine includes a standard-library OpenAI-compatible chat-completion
adapter. It sends one user prompt to the customer-configured endpoint, checks
the returned text against the scenario's expected conditions, and saves only
the scenario ID, expected check values, pass/fail results, and hash-chained
evidence metadata.

- Remote endpoints must use HTTPS.
- Plain HTTP is accepted only for localhost or loopback addresses, supporting
  local model servers such as Ollama when configured with a compatible API.
- Redirects and ambient system proxy settings are disabled.
- API keys are optional for local models and remain in process memory only.
- Prompts and raw responses are not persisted by the evidence store.
- There are no automatic retries. A timeout may leave the provider's outcome
  uncertain, so the user must inspect the endpoint before retrying.
- Remote provider usage may incur charges. The user must supply and authorize
  the endpoint and any credentials.

This adapter supports both the single prompt/response Scenario Lab
path and a bounded multi-turn function-calling path used by the workflow
engine. The latter is limited to explicitly authorized, locally discovered
MCP tools and compatible provider endpoints. It is not a universal runtime
for arbitrary agent frameworks or a certification of the endpoint's internal
tools.

## OS-native credential vault

Saved agent API keys are stored through the operating-system credential
manager: Windows Credential Manager, macOS Keychain, or Linux Secret Service.
The app does not fall back to plaintext files if the native store is
unavailable. On Linux, a working Secret Service session is required.

The customer can save, select, and delete a credential by label. The secret is
retrieved by the Rust host only for an explicitly confirmed scenario run and
passed to the local engine. The key is not included in evidence, reports,
configuration files, or Thorio-hosted services. Temporary keys can also be
entered for a single run without saving them.

Selected Rust and Python in-memory buffers are cleared after use, but this is
not a guarantee that every copy in the operating system, runtime, or provider
has been erased. Credential storage is local to the customer's device.
