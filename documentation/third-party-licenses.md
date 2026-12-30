# Third-party software license inventory

This is an initial top-level inventory for the desktop architecture, not a
complete legal review of every transitive dependency. Do not ship a commercial
release until the exact resolved dependency graph has been generated, reviewed,
and archived with the release.

## Direct dependencies

| Component | Pinned version | License information | Product use |
|---|---:|---|---|
| Tauri | 2.13.1 | MIT or Apache-2.0 | Desktop shell and webview host |
| tauri-build | 2.8.1 | MIT or Apache-2.0 | Build-time integration |
| rfd | 0.18.0 | MIT | Native open/save file dialogs |
| serde | Cargo range 1.x | MIT or Apache-2.0 | Rust serialization |
| serde_json | Cargo range 1.x | MIT or Apache-2.0 | JSON IPC |
| PyInstaller | 6.22.3 | GPLv2 with a special exception | Package the Python engine as a customer-local executable |
| keyring | 4.2.0 | MIT or Apache-2.0 | Store API credentials in the OS-native secure credential store |
| zeroize | 1.8.2 | MIT or Apache-2.0 | Clear selected secret buffers in the Rust host |
| Python standard library | Python 3.10+ build interpreter | Python Software Foundation License | Local engine runtime |

The PyInstaller license exception permits bundling a PyInstaller-built
application without making the bundled application's own code subject to
PyInstaller's GPL terms. Modifications to PyInstaller itself remain subject to
its license. Include the required license notices with the distributed build.

The frontend is static HTML, CSS, and JavaScript and currently has no npm
runtime dependencies. The keyring crate's default v1 feature uses macOS
Keychain, Windows Credential Manager, and Linux Secret Service. Linux systems
without an available Secret Service cannot save credentials; the application
fails closed and provides no plaintext fallback.

## Required release checks

1. Generate an SBOM for the exact Rust dependency graph (including optional
   and platform-specific crates) and the PyInstaller/Python build environment.
2. Record each resolved crate and Python package version, license, source, and
   checksum.
3. Review license obligations and known vulnerabilities for all transitive
   dependencies on every target platform.
4. Include required third-party notices in the installer and release archive.
5. Re-run the inventory whenever dependencies or versions change.

## Official license references

- Tauri: https://github.com/tauri-apps/tauri
- rfd: https://crates.io/crates/rfd
- PyInstaller: https://pyinstaller.org/en/stable/license.html
- Serde: https://github.com/serde-rs/serde
- keyring: https://crates.io/crates/keyring
- zeroize: https://crates.io/crates/zeroize
- Python: https://docs.python.org/3/license.html
