"""Failure injection for installs in temporary profiles and projects."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SPEC = importlib.util.spec_from_file_location("installer", Path(__file__).resolve().parents[1] / "install.py")
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)


class RollbackTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.enterContext(patch.dict(os.environ, {"CODEX_HOME": "", "CLAUDE_CONFIG_DIR": ""}))

    def fail_replace(self, changes, target, before_failure=None):
        replace = os.replace

        def inject(source, destination):
            if destination == target:
                if before_failure:
                    before_failure()
                raise PermissionError("simulated hook write failure")
            replace(source, destination)

        with patch.object(os, "replace", inject):
            with self.assertRaisesRegex(PermissionError, "simulated hook write failure"):
                installer.apply(changes)

    def test_failed_first_install_allows_retry(self):
        skill, config = installer.locations("codex", None)
        changes = installer.plan("codex", None, False)
        self.fail_replace(changes, config)
        self.assertFalse(skill.exists())
        self.assertFalse(config.parent.exists())
        installer.apply(installer.plan("codex", None, False))
        self.assertTrue(config.is_file())
        self.assertEqual(installer.plan("codex", None, False), {})

    def test_rollback_of_both_clients_preserves_existing_settings_and_dirs(self):
        project = self.home / "project"
        codex, config = installer.locations("codex", project)
        claude, settings = installer.locations("claude", project)
        codex.parent.mkdir(parents=True)
        config.parent.mkdir()
        original = b'{"existing": true}\n'
        config.write_bytes(original)
        changes = installer.plan("codex", project, False) | installer.plan("claude", project, False)
        self.fail_replace(changes, settings)
        self.assertEqual(config.read_bytes(), original)
        self.assertTrue(codex.parent.is_dir())
        self.assertFalse(codex.exists())
        self.assertFalse(claude.exists())
        self.assertFalse(settings.parent.exists())
        installer.apply(installer.plan("codex", project, False) | installer.plan("claude", project, False))
        self.assertTrue(settings.is_file())

    def test_rollback_keeps_files_created_by_others(self):
        skill, config = installer.locations("claude", None)
        keep = skill / "keep.txt"
        self.fail_replace(installer.plan("claude", None, False), config,
                          lambda: keep.write_bytes(b"concurrent edit"))
        self.assertEqual(keep.read_bytes(), b"concurrent edit")
        self.assertFalse((skill / "scripts").exists())
        with self.assertRaisesRegex(ValueError, "Unmanaged skill exists"):
            installer.plan("claude", None, False)
