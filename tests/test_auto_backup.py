"""Regression tests for the automatic backup's test gate."""

from __future__ import annotations

import contextlib
import io
import subprocess
import unittest
from unittest.mock import patch

from tools import auto_backup
from tools.test_suite import IGNORED_TEST_MODULES, pytest_command, pytest_environment


# Keep the post-build runner aligned with the visible, supported pytest gate.
class AutoBackupTestGate(unittest.TestCase):
    """The backup gate must use the quality suite and make failures observable."""

    def test_run_tests_uses_the_shared_pytest_command_and_environment(self):
        # Sharing the command prevents the backup hook from running excluded GUI tests in bulk.
        completed = subprocess.CompletedProcess(args=[], returncode=0)
        with patch("tools.auto_backup.subprocess.run", return_value=completed) as run:
            self.assertTrue(auto_backup.run_tests())

        command_args, kwargs = run.call_args
        self.assertEqual(command_args[0], pytest_command(auto_backup.ROOT / "runtime" / "python.exe"))
        self.assertEqual(kwargs["cwd"], auto_backup.ROOT)
        self.assertEqual(kwargs["env"], pytest_environment(auto_backup.ROOT))
        self.assertEqual(kwargs["timeout"], auto_backup.TEST_TIMEOUT_SECONDS)
        self.assertNotIn("capture_output", kwargs)
        self.assertIn("test_empty_tags_row_is_suppressed.py", IGNORED_TEST_MODULES)

    def test_nonzero_pytest_exit_aborts_backup(self):
        completed = subprocess.CompletedProcess(args=[], returncode=1)
        error = io.StringIO()
        with patch("tools.auto_backup.subprocess.run", return_value=completed), contextlib.redirect_stderr(error):
            self.assertFalse(auto_backup.run_tests())
        self.assertIn("pytest suite failed with exit code 1", error.getvalue())

    def test_timeout_aborts_backup_with_a_specific_message(self):
        error = io.StringIO()
        with patch(
            "tools.auto_backup.subprocess.run",
            side_effect=subprocess.TimeoutExpired("pytest", auto_backup.TEST_TIMEOUT_SECONDS),
        ), contextlib.redirect_stderr(error):
            self.assertFalse(auto_backup.run_tests())
        self.assertIn("timed out after 900s", error.getvalue())


if __name__ == "__main__":
    unittest.main()
