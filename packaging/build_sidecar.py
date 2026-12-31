"""Build the native PyInstaller engine executable for the current OS."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTRYPOINT = ROOT / "packaging" / "engine_entry.py"
RESOURCE_DIR = ROOT / "apps" / "desktop" / "src-tauri" / "resources"
EXPECTED_PYINSTALLER = "6.22.3"


def main() -> int:
    if sys.version_info < (3, 10):
        raise SystemExit("Thorio Verity desktop packaging requires Python 3.10 or newer.")
    if not ENTRYPOINT.is_file():
        raise SystemExit("The PyInstaller engine entrypoint is missing.")

    version = subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--version"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    if version != EXPECTED_PYINSTALLER:
        raise SystemExit(
            f"Expected PyInstaller {EXPECTED_PYINSTALLER}, found {version}. "
            "Install the pinned desktop build requirements first."
        )

    with tempfile.TemporaryDirectory(prefix="thorio-verity-build-") as temporary:
        build_root = Path(temporary)
        (build_root / "spec").mkdir(parents=True, exist_ok=True)
        suffix = ".exe" if os.name == "nt" else ""
        RESOURCE_DIR.mkdir(parents=True, exist_ok=True)

        entrypoints = [
            ("verity-engine", ENTRYPOINT),
            ("verity-browser", ROOT / "packaging" / "browser_entry.py"),
        ]
        for executable_name, entrypoint in entrypoints:
            if not entrypoint.is_file():
                raise SystemExit(f"Required Python entrypoint is missing: {entrypoint}")
            command = [
                sys.executable,
                "-m",
                "PyInstaller",
                "--clean",
                "--noconfirm",
                "--onefile",
                "--console",
                "--name",
                executable_name,
                "--paths",
                str(ROOT / "engine"),
                "--distpath",
                str(build_root / "dist"),
                "--workpath",
                str(build_root / "work" / executable_name),
                "--specpath",
                str(build_root / "spec"),
                str(entrypoint),
            ]
            if executable_name == "verity-browser":
                command.extend([
                    "--add-data",
                    f"{ROOT / 'apps' / 'desktop' / 'ui'}{os.pathsep}apps/desktop/ui",
                ])
            subprocess.run(command, cwd=ROOT, check=True)
            built = build_root / "dist" / f"{executable_name}{suffix}"
            if not built.is_file():
                raise SystemExit(
                    f"PyInstaller completed without producing {executable_name}{suffix}."
                )
            target = RESOURCE_DIR / f"{executable_name}{suffix}"
            shutil.copy2(built, target)
            if os.name != "nt":
                target.chmod(target.stat().st_mode | 0o111)
            print(f"Built native Thorio Verity component: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
