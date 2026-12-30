# Desktop application implementation

## First native shell

The first desktop shell is Tauri 2.13.1 with a static local frontend and a
Python engine packaged as a platform-specific PyInstaller executable. It
contains overview, scenario validation, MCP discovery, evidence history, and
offline report screens.

The frontend communicates with the Rust host through one allowlisted command,
`engine_request`. Rust starts one fixed engine executable, sends one bounded
JSON-lines request, closes stdin, reads a bounded response, and exits. The
frontend cannot supply an executable path or shell command. The optional
`THORIO_VERITY_ENGINE` override is for developer builds only and must be set
outside the application by the developer.

## Current limitations

- The scenario UI validates definitions but does not execute a live agent.
- MCP discovery does not execute tools.
- The initial evidence screens require an existing local database path.
- File selection is manual until the native file picker is implemented.
- The sidecar resource must be built separately for each target OS.
- Installers have not yet been produced or tested.

These limitations are explicit. The repository is not yet a commercial
release.
