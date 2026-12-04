"""Tests for the Codex installer (install.py)."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import tomllib
import unittest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from metahuman_mcp.install import _has_server_entry, _remove_server_entry, run_install

SAMPLE_CONFIG = """\
model = "gpt-6"

[mcp_servers.node_repl]
command = "node_repl.exe"
args = []

[mcp_servers.unreal-mcp]
url = "http://127.0.0.1:8000/mcp"

[mcp_servers.wolfbook]
command = "node.exe"
args = ["stdio-bridge.js"]
"""


class TestInstaller(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.config_path = Path(self.tmp) / "config.toml"
        self.config_path.write_text(SAMPLE_CONFIG, encoding="utf-8")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_has_server_entry_false(self):
        self.assertFalse(_has_server_entry(SAMPLE_CONFIG, "metahuman-mcp"))

    def test_has_server_entry_true(self):
        text = SAMPLE_CONFIG + '\n[mcp_servers."metahuman-mcp"]\ncommand = "python.exe"\n'
        self.assertTrue(_has_server_entry(text, "metahuman-mcp"))

    def test_dry_run_does_not_modify(self):
        rc = run_install(
            config_path=self.config_path,
            py_exe="python.exe",
            workspace=r"D:\work\metahuman",
            dry_run=True,
            uninstall=False,
        )
        self.assertEqual(rc, 0)
        # File should be unchanged
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), SAMPLE_CONFIG)

    def test_apply_adds_entry_and_creates_backup(self):
        rc = run_install(
            config_path=self.config_path,
            py_exe="python.exe",
            workspace=r"D:\work\metahuman",
            dry_run=False,
            uninstall=False,
        )
        self.assertEqual(rc, 0)
        new_text = self.config_path.read_text(encoding="utf-8")
        parsed = tomllib.loads(new_text)
        self.assertIn("metahuman-mcp", parsed["mcp_servers"])
        self.assertNotIn("type", parsed["mcp_servers"]["metahuman-mcp"])
        # Backup should exist
        backups = list(Path(self.tmp).glob("*.backup-*.toml"))
        self.assertGreater(len(backups), 0)

    def test_apply_force_produces_valid_toml_without_leftovers(self):
        run_install(
            config_path=self.config_path,
            py_exe="python.exe",
            workspace=r"D:\work\metahuman",
            dry_run=False,
            uninstall=False,
        )
        rc = run_install(
            config_path=self.config_path,
            py_exe="python3.exe",
            workspace=r"D:\work\metahuman",
            dry_run=False,
            uninstall=False,
            force=True,
        )
        self.assertEqual(rc, 0)
        parsed = tomllib.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(parsed["mcp_servers"]["metahuman-mcp"]["command"], "python3.exe")
        self.assertEqual(parsed["mcp_servers"]["metahuman-mcp"]["args"], ["-m", "metahuman_mcp"])
        self.assertIn("unreal-mcp", parsed["mcp_servers"])

    def test_apply_preserves_existing_servers(self):
        run_install(
            config_path=self.config_path,
            py_exe="python.exe",
            workspace=r"D:\work\metahuman",
            dry_run=False,
            uninstall=False,
        )
        new_text = self.config_path.read_text(encoding="utf-8")
        # All original servers must still be present
        self.assertIn("unreal-mcp", new_text)
        self.assertIn("wolfbook", new_text)
        self.assertIn("node_repl", new_text)
        # Original settings preserved
        self.assertIn('url = "http://127.0.0.1:8000/mcp"', new_text)

    def test_apply_already_present_no_force(self):
        # First install
        run_install(
            config_path=self.config_path,
            py_exe="python.exe",
            workspace=r"D:\work\metahuman",
            dry_run=False,
            uninstall=False,
        )
        # Second install without --force should be a no-op
        backup_count_before = len(list(Path(self.tmp).glob("*.backup-*.toml")))
        rc = run_install(
            config_path=self.config_path,
            py_exe="python.exe",
            workspace=r"D:\work\metahuman",
            dry_run=False,
            uninstall=False,
        )
        self.assertEqual(rc, 0)
        # No new backup created for the no-op
        backup_count_after = len(list(Path(self.tmp).glob("*.backup-*.toml")))
        self.assertEqual(backup_count_before, backup_count_after)

    def test_uninstall_removes_entry(self):
        # Install first
        run_install(
            config_path=self.config_path,
            py_exe="python.exe",
            workspace=r"D:\work\metahuman",
            dry_run=False,
            uninstall=False,
        )
        # Uninstall
        rc = run_install(
            config_path=self.config_path,
            py_exe="python.exe",
            workspace=r"D:\work\metahuman",
            dry_run=False,
            uninstall=True,
        )
        self.assertEqual(rc, 0)
        new_text = self.config_path.read_text(encoding="utf-8")
        parsed = tomllib.loads(new_text)
        self.assertNotIn("metahuman-mcp", parsed["mcp_servers"])
        self.assertNotIn("metahuman_mcp", new_text)
        # Other servers still present
        self.assertIn("unreal-mcp", parsed["mcp_servers"])

    def test_uninstall_when_not_present(self):
        rc = run_install(
            config_path=self.config_path,
            py_exe="python.exe",
            workspace=r"D:\work\metahuman",
            dry_run=False,
            uninstall=True,
        )
        self.assertEqual(rc, 0)

    def test_remove_server_entry_utility(self):
        text = SAMPLE_CONFIG + '\n[mcp_servers."metahuman-mcp"]\ncommand = "python.exe"\n'
        result = _remove_server_entry(text, "metahuman-mcp")
        self.assertNotIn("metahuman-mcp", result)
        self.assertIn("unreal-mcp", result)


if __name__ == "__main__":
    unittest.main()
