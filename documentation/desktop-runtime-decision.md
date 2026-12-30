# Desktop runtime decision

## Decision

Use **Tauri 2.13.1** for the Windows, macOS, and Linux desktop shell, with
the existing Python engine packaged as a local **PyInstaller 6.22.3** sidecar.
The frontend will initially be static HTML, CSS, and JavaScript to avoid a
large JavaScript dependency tree or a required frontend hosting server.

This is an architecture decision, not a claim that desktop installers are
already complete.

## Why this fits the product constraints

- Tauri uses the operating system's webview and its custom asset protocol; it
  does not require a localhost HTTP server or a Thorio-hosted service.
- Tauri is licensed under MIT or Apache-2.0.
- PyInstaller packages the Python interpreter and application dependencies so
  customers do not need to install Python separately.
- PyInstaller's GPLv2 license includes an exception that permits bundling
  commercial applications. Its own source modifications would remain subject
  to GPL terms.
- PyInstaller is not a cross-compiler. A Windows sidecar must be built on
  Windows, a macOS sidecar on macOS, and a Linux sidecar on Linux.
- The Python engine currently uses the standard library only, minimizing
  runtime package dependencies.

## Platform requirements

Tauri's current platform documentation identifies these development/runtime
requirements:

- Windows: Rust and Microsoft C++ Build Tools for development; WebView2 for
  rendering. WebView2 is already present on modern Windows 10 and Windows 11
  installations.
- macOS: Rust and Xcode Command Line Tools for desktop builds; the OS
  WKWebView is used at runtime.
- Linux: Rust and WebKitGTK 4.1 (2.40 or newer) for the supported desktop
  targets.

These are platform prerequisites, not paid Thorio services. Some Linux
distributions may need the WebKitGTK runtime packages installed.

## Sidecar packaging

The desktop build will bundle a target-specific executable produced from
`python -m verity_engine.bridge`. Tauri's `bundle.resources` mechanism includes the generated executable from
`src-tauri/resources/`. The resource directory is mapped to the bundle resource
root, and Rust resolves `verity-engine` or `verity-engine.exe` there. The build
pipeline must create a separate native executable on Windows, macOS, and Linux.

The desktop app will communicate with the sidecar over stdin/stdout using the
local JSON-line bridge. No local network listener will be opened. The bridge
already enforces bounded JSON messages and a fixed allowlist of local actions.

## Commercial and security checks before release

- Pin Tauri, PyInstaller, Rust crates, and all transitive dependencies.
- Generate and commit `Cargo.lock` and a fully pinned, preferably hash-checked
  Python build dependency lock before release. The current repository pins
  direct build dependencies but does not yet contain those complete lockfiles.
- Generate an SBOM and review every license and known vulnerability.
- Keep the PyInstaller build environment isolated and reproducible.
- Keep sidecar permissions limited to the app's required local files.
- Do not expose arbitrary shell execution from the webview.
- Do not enable automatic updates or online licensing in the initial release.
- Unsigned builds may trigger operating-system warnings. Paid code-signing
  certificates are not assumed or required for development builds; signing
  and notarization options must be evaluated before broad commercial release.
- Verify installers and offline startup on each target OS before claiming
  release readiness.
- Exercise credential save, retrieval, and deletion against the native
  credential store on Windows, macOS, and supported Linux desktop sessions.

## Official references

- Tauri release and platform/license metadata:
  https://github.com/tauri-apps/tauri/blob/dev/publiccode.yml
- Tauri architecture and local asset protocol:
  https://github.com/tauri-apps/tauri/blob/dev/ARCHITECTURE.md
- Tauri prerequisites:
  https://v2.tauri.app/start/prerequisites/
- Tauri external sidecars:
  https://v2.tauri.app/develop/sidecar/
- PyInstaller 6.22.3 license exception:
  https://pyinstaller.org/en/stable/license.html
- PyInstaller platform/build behavior:
  https://pyinstaller.org/en/stable/index.html
