# Thorio Verity Desktop

This folder contains the first native desktop shell for Windows, macOS, and
Linux. It uses Tauri 2 with a static local frontend and a packaged Python
engine sidecar. The app does not use a hosted frontend, localhost web server,
or Thorio cloud service. Native open/save dialogs let customers select local
scenario, database, executable, and report files.

## Current desktop screens

- Overview and local engine health.
- Native file open/save dialogs for scenarios, traces, evidence databases,
  MCP executables, and report destinations.
- Create a new local SQLite evidence workspace without overwriting an existing file.
- Scenario JSON validation and one-shot testing through a customer-controlled
  OpenAI-compatible endpoint, with deterministic checks and local evidence.
- Optional local model endpoints that do not require an API key.
- MCP stdio discovery and individually confirmed single-tool execution.
- Local SQLite evidence listing and hash-chain verification.
- Offline HTML evidence report export.

The scenario screen currently validates test definitions. It does not yet
execute a connected AI agent. Live agent execution, native file pickers,
workspace creation, credential vault integration, and installers are future
implementation milestones.

## Development

Install the Rust toolchain, the platform's Tauri prerequisites, and Python.
Build the local engine sidecar from the repository root:

```bash
python -m pip install -r requirements-desktop-build.txt
python packaging/build_sidecar.py
```

The script builds the executable on the current operating system and places it
in the Tauri resource directory. Each target OS needs its own native sidecar.
Generate the platform icon set from the included SVG source, then install the
Tauri CLI and run:

```bash
cargo install tauri-cli --version 2.13.1 --locked
cd apps/desktop/src-tauri
cargo tauri icon ../../../packaging/verity-icon.svg
cargo tauri dev
```

A complete packaged build must include the engine resource. Each operating
system's sidecar must be built natively on that operating system. Do not copy
a Windows binary into a macOS or Linux build.

For Rust-side local development without a packaged sidecar, set
`THORIO_VERITY_ENGINE` to the absolute path of a locally built executable.
The override selects one exact executable path and does not invoke a shell.


## Credential storage

Saved credentials use the native OS credential store through the MIT/Apache
licensed keyring library. Windows uses Credential Manager, macOS uses Keychain,
and Linux uses Secret Service. If the Linux Secret Service is not available,
the save action fails and no plaintext file is created. Customers may use a
temporary API key for a single run instead.
