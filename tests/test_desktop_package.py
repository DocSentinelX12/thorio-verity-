import json
import os
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class DesktopPackageTests(unittest.TestCase):
    def test_packaged_engine_entrypoint_serves_health_request(self):
        entrypoint = ROOT / "packaging" / "engine_entry.py"
        self.assertTrue(entrypoint.is_file(), "PyInstaller entrypoint must exist")
        environment = os.environ.copy()
        environment["PYTHONPATH"] = str(ROOT / "engine")
        result = subprocess.run(
            [sys.executable, str(entrypoint)],
            input='{"id":"desktop-smoke","action":"health"}\n',
            text=True,
            capture_output=True,
            cwd=ROOT,
            env=environment,
            timeout=10,
            check=True,
        )
        response = json.loads(result.stdout)
        self.assertEqual(response["id"], "desktop-smoke")
        self.assertTrue(response["ok"])
        self.assertEqual(response["result"]["transport"], "local-stdin-stdout")
        self.assertEqual(result.stderr, "")

    def test_tauri_configuration_uses_local_assets_and_no_dev_server(self):
        config_path = ROOT / "apps" / "desktop" / "src-tauri" / "tauri.conf.json"
        self.assertTrue(config_path.is_file(), "Tauri config must exist")
        config = json.loads(config_path.read_text(encoding="utf-8"))
        self.assertEqual(config["build"]["frontendDist"], "../ui")
        self.assertNotIn("devUrl", config["build"])
        self.assertTrue(config["app"]["withGlobalTauri"])
        self.assertFalse(config["app"]["windows"][0]["devtools"])
        self.assertEqual(config["bundle"]["resources"], {"resources/": ""})
        self.assertIn("icons/icon.icns", config["bundle"]["icon"])
        self.assertTrue((ROOT / "packaging" / "verity-icon.svg").is_file())
        self.assertTrue((ROOT / "apps" / "desktop" / "src-tauri" / "resources" / "README.md").is_file())

    def test_native_sidecar_build_script_uses_pinned_tool_and_os_executable(self):
        script = ROOT / "packaging" / "build_sidecar.py"
        requirements = ROOT / "requirements-desktop-build.txt"
        self.assertTrue(script.is_file())
        self.assertIn("6.22.3", script.read_text(encoding="utf-8"))
        self.assertIn("pyinstaller==6.22.3", requirements.read_text(encoding="utf-8"))

    def test_manual_package_workflow_covers_all_desktop_platforms(self):
        workflow = ROOT / ".github" / "workflows" / "desktop-package.yml"
        self.assertTrue(workflow.is_file())
        content = workflow.read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", content)
        self.assertIn("windows-latest", content)
        self.assertIn("macos-latest", content)
        self.assertIn("ubuntu-latest", content)
        self.assertIn("python packaging/build_sidecar.py", content)
        self.assertIn("cargo tauri build", content)
        self.assertIn("cargo fmt --all -- --check", content)
        self.assertIn("cargo test", content)

    def test_desktop_frontend_has_core_navigation_and_no_remote_assets(self):
        ui = ROOT / "apps" / "desktop" / "ui"
        html = (ui / "index.html").read_text(encoding="utf-8")
        script = (ui / "app.js").read_text(encoding="utf-8")
        for section in ("dashboard", "scenarios", "evidence", "reports", "connections"):
            self.assertIn(f'data-view="{section}"', html)
        self.assertNotIn('src="https://', html)
        self.assertNotIn('href="https://', html)
        self.assertNotIn("https://", script)

    def test_native_file_dialogs_are_available_without_web_uploads(self):
        cargo = (ROOT / "apps" / "desktop" / "src-tauri" / "Cargo.toml").read_text(encoding="utf-8")
        rust = (ROOT / "apps" / "desktop" / "src-tauri" / "src" / "main.rs").read_text(encoding="utf-8")
        html = (ROOT / "apps" / "desktop" / "ui" / "index.html").read_text(encoding="utf-8")
        script = (ROOT / "apps" / "desktop" / "ui" / "app.js").read_text(encoding="utf-8")
        self.assertIn('rfd = { version = "=0.18.0"', cargo)
        self.assertIn('keyring = { version = "=4.2.0", default-features = false, features = ["v1"] }', cargo)
        self.assertIn('zeroize = "=1.8.2"', cargo)
        self.assertIn("fn pick_open_file", rust)
        self.assertIn("fn pick_save_file", rust)
        self.assertIn("fn save_agent_credential", rust)
        self.assertIn("fn delete_agent_credential", rust)
        self.assertIn("credential_vault::get", rust)
        vault = (ROOT / "apps" / "desktop" / "src-tauri" / "src" / "credential_vault.rs").read_text(encoding="utf-8")
        self.assertIn("fn validate_secret", vault)
        self.assertIn("fn accepts_and_rejects_expected_secret_shapes", vault)
        self.assertIn("pick_open_file", rust)
        self.assertIn("pick_save_file", rust)
        self.assertIn('"run_agent_scenario" => 45.0', rust)
        self.assertIn('Duration::from_secs_f64(requested)', rust)
        self.assertIn('id="browse-scenario"', html)
        self.assertIn('id="browse-database"', html)
        self.assertIn('id="browse-scenario"', html)
        self.assertIn('id="browse-report-database"', html)
        self.assertIn('id="mcp-tool-select"', html)
        self.assertIn('id="mcp-confirm"', html)
        self.assertIn('id="call-mcp-tool"', html)
        self.assertIn('id="agent-base-url"', html)
        self.assertIn('id="agent-model"', html)
        self.assertIn('id="agent-api-key"', html)
        self.assertIn('id="agent-name"', html)
        self.assertIn('id="agent-version"', html)
        self.assertIn('id="agent-credential-id"', html)
        self.assertIn('id="agent-use-saved-key"', html)
        self.assertIn('id="save-agent-key"', html)
        self.assertIn('id="delete-agent-key"', html)
        self.assertIn('save_agent_credential', script)
        self.assertIn('delete_agent_credential', script)
        self.assertIn('requestFields.credential_id', script)
        self.assertIn('id="agent-run-confirm"', html)
        self.assertIn('id="run-agent-scenario"', html)
        self.assertIn('"run_agent_scenario"', (ROOT / "engine" / "verity_engine" / "bridge.py").read_text(encoding="utf-8"))
        self.assertIn('"call_mcp_tool"', script)
        self.assertIn('allowed_tools:[tool_name]', script)
        self.assertIn('id="browse-report"', html)
        self.assertIn('id="browse-mcp"', html)
        self.assertIn('pick_open_file', script)
        self.assertIn('pick_save_file', script)
        self.assertIn("PATH is not inherited", html)
        license_doc = (ROOT / "documentation" / "third-party-licenses.md").read_text(encoding="utf-8")
        self.assertIn("rfd 0.18.0", license_doc)
        self.assertIn("PyInstaller 6.22.3", license_doc)


if __name__ == "__main__":
    unittest.main()
