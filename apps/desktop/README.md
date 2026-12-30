# Thorio Verity Desktop

This folder contains the first native desktop shell for Windows, macOS, and
Linux. It uses Tauri 2 with a static local frontend and a packaged Python
engine sidecar. The app does not use a hosted frontend, localhost web server,
or Thorio cloud service.

## Current desktop screens

- Overview and local engine health.
- Scenario JSON validation.
- Explicit MCP stdio discovery (no tool execution).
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
python -m pip install pyinstaller==6.22.3
python -m PyInstaller --clean --noconfirm --onefile --name verity-engine --paths engine packaging/engine_entry.py
```

Copy the generated `dist/verity-engine` executable into
`apps/desktop/src-tauri/resources/verity-engine` (use
`verity-engine.exe` on Windows). Then install the Tauri CLI and run:

```bash
cargo install tauri-cli --version '^2'
cd apps/desktop/src-tauri
tauri dev
```

A complete packaged build must include the engine resource. Each operating
system's sidecar must be built natively on that operating system. Do not copy
a Windows binary into a macOS or Linux build.

For Rust-side local development without a packaged sidecar, set
`THORIO_VERITY_ENGINE` to the absolute path of a locally built executable.
The override selects one exact executable path and does not invoke a shell.
