# Thorio Verity Desktop

New users: start with the [customer Getting Started guide](../../GETTING_STARTED.md).

Thorio Verity is a local-first AI agent assurance desktop application for
Windows, macOS, and Linux. The desktop shell uses Tauri 2, a static local
frontend, and a packaged Python engine sidecar. It does not require a Thorio
hosted service, a hosted frontend, or a localhost web server.

## Implemented desktop capabilities

- **Local workspace and backup:** create and select a SQLite evidence database on the
  customer's device. Creating a new database never overwrites an existing file.
  Create a separate SQLite backup using SQLite's online backup mechanism; an
  existing destination is never overwritten. To recover, browse to the backup file
  in Evidence History and load it as the active evidence database.
- **Scenario Lab:** validate scenario JSON and run individual tests or suites
  of up to 10 scenarios against a customer-controlled OpenAI-compatible chat
  endpoint. Deterministic checks run locally.
- **Captured-response evaluation:** evaluate a previously captured response
  without contacting an AI provider.
- **Agent profiles and regression comparison:** label runs with agent identity
  and version metadata, save suite snapshots, and compare outcomes between
  versions. The metadata is supplied by the operator and does not authenticate
  the actual deployed agent or prove its version.
- **MCP stdio connections:** discover tools and execute an individually
  selected tool only after explicit confirmation and allowlist checks. The
  customer supplies the local executable and its arguments/environment.
- **Trace review:** import OpenTelemetry OTLP JSON files, apply privacy filters,
  and audit observed tool usage against an allowed-tools policy. This is local
  file import, not a live trace collector.
- **Evidence history:** store sanitized run records locally and verify the
  SQLite evidence hash chain.
- **Evidence Passport:** export and verify portable JSON evidence records.
  Integrity hashes detect changes to the exported record; they are not a
  digital signature, proof of authorship, or third-party certification.
- **Reports:** export a standalone HTML report from the local evidence store,
  with configurable branding and Thorio attribution.
- **Credential storage:** save API keys in the operating system credential
  store where supported. A temporary key can be supplied for a single run.
  There is no plaintext-file fallback.

## Connections and scope

The current hosted-provider adapter makes one request per scenario to an
OpenAI-compatible chat-completions endpoint. It is not a general multi-turn
agent runtime and does not independently operate an agent's tools or browser.
MCP stdio is a separate, explicit tool-discovery and single-tool execution
path. Customers remain responsible for the behavior and permissions of the
agents and tools they connect.

The desktop edition is local and single-workspace. The planned Business
Edition capabilities such as multi-client agency workspaces, team roles,
client portals, PostgreSQL service deployment, and customer-hosted Docker
deployment are not included in this desktop build.

## Windows runtime requirement

The Windows installer uses the Microsoft Edge WebView2 Runtime available on
supported Windows 10 and Windows 11 releases. The installer does not bundle or
install a separate WebView2 runtime. A machine where that operating-system
runtime has been removed or disabled must have WebView2 restored by its
administrator before Thorio Verity can launch.

## Build from source

Builds must be performed natively on each target operating system. The engine
sidecar is a platform-specific executable and must not be copied from another
OS.

From the repository root, using Python 3.12:

```bash
python -m pip install --disable-pip-version-check -r requirements-desktop-build.txt
python packaging/build_sidecar.py
```

Then install the Rust toolchain and the prerequisites listed by the Tauri
documentation for the target operating system. Generate the native icon set,
install the pinned Tauri CLI, and run the desktop app:

```bash
cd apps/desktop/src-tauri
cargo install tauri-cli --version 2.13.1 --locked
cargo tauri icon ../../../packaging/verity-icon.svg
cargo tauri dev
```

For Rust-side local development without a packaged sidecar, set
`THORIO_VERITY_ENGINE` to the absolute path of a locally built engine
executable. This override selects one exact executable path and does not invoke
a shell.

## Packaging verification

GitHub Actions run [#27](https://github.com/DocSentinelX12/thorio-verity-/actions/runs/52931928126) completed successfully on December 31, 2026. The consolidated product acceptance gate passed. Windows x64 MSI, Apple Silicon macOS, Intel macOS, and Linux x64 DEB jobs all built and completed their configured native install/launch smoke checks; Windows and Linux also completed uninstall checks.

Customer installers are configured to upload directly to a versioned GitHub Release. The release is published only after all four platform jobs succeed. Actions artifacts are not used as the customer download channel. The first permanent release has not yet been published.

This verifies automated checks on GitHub-hosted machines only. It does not establish compatibility with every customer device or operating-system configuration. Installers are unsigned and may trigger operating-system security warnings. Windows requires the supported system WebView2 Runtime. Linux saved-credential support requires an available Secret Service implementation. This is not yet a fully production-ready commercial release.
