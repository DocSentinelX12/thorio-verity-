# Desktop application implementation

## First native shell

The first desktop shell is Tauri 2.13.1 with a static local frontend and a
Python engine packaged as a platform-specific PyInstaller executable. It
contains overview, scenario validation, MCP discovery and one-call tool
authorization, evidence history, and offline report screens.

The frontend communicates with the Rust host through allowlisted IPC commands
for local engine requests and native file dialogs. Rust starts one fixed engine
executable for each engine request, sends one bounded JSON-lines request,
closes stdin, reads a bounded response, enforces a per-action process limit
with a short shutdown grace period, and exits. The frontend cannot supply an
executable path or shell command. The optional
`THORIO_VERITY_ENGINE` override is for developer builds only and must be set
outside the application by the developer.

## Current limitations

- The scenario UI can send one prompt to a customer-controlled
  OpenAI-compatible chat-completion endpoint and compare the text response
  against deterministic checks. It does not yet run multi-turn conversations,
  orchestrate agent tool cycles, or inspect all internal agent actions.
- MCP tools can be called one at a time only after explicit confirmation and
  input-schema validation. This is direct tool testing, not an AI-agent
  conversation or a complete end-to-end agent test.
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
- GitHub Actions run [#27](https://github.com/DocSentinelX12/thorio-verity-/actions/runs/52931928126)
  completed successfully on December 31, 2026. All five jobs passed:
  the consolidated product acceptance gate, Windows x64 packaging and
  install/launch/uninstall smoke check, Apple Silicon macOS packaging and
  install/launch smoke check, Intel macOS packaging and install/launch smoke
  check, and Linux x64 DEB packaging and install/launch/uninstall smoke check.
  The workflow now uploads each platform installer directly to a versioned GitHub Release and publishes that release only after every platform job succeeds. The first permanent release has not yet been published. Actions artifacts are not the customer download channel.
- The workflow's successful checks ran on GitHub-hosted machines. They do not
  replace installation and first-use verification on independent customer
  devices. The installers are unsigned and may display operating-system
  publisher or security warnings.
- Windows relies on the supported operating-system WebView2 Runtime; the
  installer does not bundle a separate runtime. Linux saved credentials
  require an available Secret Service implementation.

These limitations are explicit. The repository is not yet a commercial
release.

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

This is a single prompt/response test adapter. It is not yet a complete
multi-turn agent runtime or a certification of the endpoint's internal tools.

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
