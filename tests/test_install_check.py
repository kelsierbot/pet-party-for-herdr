"""The release installer check must survive a file lock on its scratch folder after the checks pass."""

import contextlib
import io
import shutil
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from release import install_check

REAL_RMTREE = shutil.rmtree


def locked(times):
    calls = []

    def rmtree(path, *args, **kwargs):
        calls.append(path)
        if len(calls) <= times:
            raise PermissionError(13, "Access is denied", str(Path(path) / "herdr" / "herdr.exe"))
        return REAL_RMTREE(path, *args, **kwargs)

    return rmtree, calls


@contextlib.contextmanager
def fake_isolated(upstream):
    yield None, None, {}


class InstallCheckCleanUp(unittest.TestCase):
    def run_check(self, rmtree, run=None):
        seen = {}

        def herdr(version, folder):
            folder.mkdir(parents=True)
            seen["top"] = folder.parent
            binary = folder / "herdr.exe"
            binary.write_bytes(b"")
            return binary

        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = b"#!/bin/sh\n"
        with patch.object(sys, "argv", ["install_check", "v0.0.0", "owner/repo"]), \
                patch.object(install_check.urllib.request, "urlopen", return_value=response), \
                patch.object(install_check, "install_herdr", side_effect=herdr), \
                patch.object(install_check, "isolated", fake_isolated), \
                patch.object(install_check.subprocess, "run", run or Mock()), \
                patch.object(shutil, "rmtree", rmtree), \
                patch.object(time, "sleep") as sleep, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            install_check.main()
        return seen["top"], sleep, err.getvalue()

    def test_retries_while_windows_still_locks_herdr(self):
        rmtree, calls = locked(2)
        top, sleep, err = self.run_check(rmtree)
        self.assertEqual(len(calls), 3)
        self.assertFalse(top.exists())
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [0.5, 1.0])
        self.assertEqual(err, "")

    def test_lasting_lock_after_passed_checks_only_warns(self):
        rmtree, calls = locked(99)
        top, _, err = self.run_check(rmtree)
        self.assertEqual(len(calls), 6)
        self.assertIn("scratch folder not removed", err)
        REAL_RMTREE(top)

    def test_failed_check_still_fails_and_cleans_up(self):
        rmtree, _ = locked(1)
        run = Mock(side_effect=install_check.subprocess.CalledProcessError(1, ["sh"]))
        with self.assertRaises(install_check.subprocess.CalledProcessError):
            self.run_check(rmtree, run)

    def test_stops_programs_left_in_the_scratch_folder_on_windows(self):
        run, scratch = Mock(), Path("scratch")
        with patch.object(install_check.os, "name", "nt"), \
                patch.object(install_check.subprocess, "run", run):
            install_check.stop_processes_under(scratch)
        args, kwargs = run.call_args
        self.assertEqual(args[0][0], "powershell")
        self.assertIn("Stop-Process -Force", args[0][-1])
        self.assertTrue(kwargs["env"]["PP_STOP_UNDER"].endswith("scratch"))
        self.assertFalse(kwargs["check"])


if __name__ == "__main__":
    unittest.main()
