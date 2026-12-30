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

    def test_desktop_frontend_has_core_navigation_and_no_remote_assets(self):
        ui = ROOT / "apps" / "desktop" / "ui"
        html = (ui / "index.html").read_text(encoding="utf-8")
        script = (ui / "app.js").read_text(encoding="utf-8")
        for section in ("dashboard", "scenarios", "evidence", "reports", "connections"):
            self.assertIn(f'data-view="{section}"', html)
        self.assertNotIn("https://", html)
        self.assertNotIn("https://", script)


if __name__ == "__main__":
    unittest.main()
