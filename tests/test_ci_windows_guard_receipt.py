"""Host receipt contracts with a simulated guard; not Windows/native proof."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import ci_pytest_markers as gate
from scripts import platform_process_watchdog as watchdog


class WindowsGuardReceiptTests(unittest.TestCase):
    def failed_guard(self, error, active_seconds, cleanup_seconds):
        clock = SimpleNamespace(now=1000.0)
        environment = {"SENTINEL": "preserved"}
        original_save = gate.save
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            command = gate.marker_command(directory, "integration", "bootstrap")

            def save(path, value):
                original_save(path, value)
                clock.now += 0.125  # Outer owner also charges receipt writes.

            def fail(actual_command, **options):
                self.assertEqual(actual_command, command)
                self.assertEqual(options, {
                    "cwd": gate.ROOT,
                    "env": dict(environment, PCC_WORKER_TREE_BUDGET_BYTES="17179869184"),
                    "log_path": directory / "target.stdout",
                    "timeout": 3600,
                    "rss_limit": 17179869184,
                })
                running = json.loads((directory / "result.json").read_text())
                self.assertEqual(running["status"], "RUNNING")
                self.assertNotIn("seconds", running)
                try:
                    clock.now += active_seconds
                    raise error
                finally:
                    clock.now += cleanup_seconds

            owner_started = clock.now
            with patch.object(gate, "time", SimpleNamespace(monotonic=lambda: clock.now)), \
                    patch.object(gate, "save", save), \
                    patch.object(watchdog, "run", fail):
                with self.assertRaises(type(error)) as caught:
                    gate.run_guarded(directory, "integration", environment,
                                     "windows-x86_64", partition="bootstrap")
            self.assertIs(caught.exception, error)
            record = json.loads((directory / "result.json").read_text())
        self.assertEqual(record["status"], "FAIL")
        self.assertEqual(record["error"], type(error).__name__ + ": " + str(error))
        self.assertEqual(record["seconds"], active_seconds + cleanup_seconds)
        self.assertEqual(record["requested_timeout"], 3600)
        self.assertEqual(record["requested_rss_limit"], 17179869184)
        self.assertIs(record["outer_performance_lock"], False)
        self.assertNotIn("returncode", record)
        self.assertNotIn("return_contract", record)
        self.assertEqual(environment, {"SENTINEL": "preserved"})
        owner_elapsed = clock.now - owner_started
        self.assertEqual(owner_elapsed, record["seconds"] + 0.25)
        return record, owner_elapsed

    def test_guard_errors_record_cleanup_and_the_original_exception(self):
        for error, active in ((TimeoutError("stage deadline exceeded"), 3600), (OSError("launch failed"), 2.0),
                              (RuntimeError("process-tree RSS cap exceeded"), 2.0),
                              (KeyboardInterrupt("interrupted"), 2.0)):
            with self.subTest(error=type(error).__name__):
                self.failed_guard(error, active, 0.25)

    def test_success_keeps_watchdog_elapsed_and_return_contract(self):
        with TemporaryDirectory() as temporary:
            # The marker gate resolves its directory; Darwin's /var is a link.
            directory = Path(temporary).resolve()
            command = gate.marker_command(directory, "integration")
            from scripts import ci_windows_test_temp as temp_owner
            import sys
            def complete(actual, **options):
                self.assertEqual(actual[:3], [sys.executable, str(temp_owner.ROOT / "scripts/ci_windows_test_temp.py"), "marker"])
                root, receipt = Path(actual[3]), Path(actual[4])
                self.assertTrue(root.is_dir())
                self.assertEqual(actual[5], "--")
                replaced = list(command)
                replaced[replaced.index("--basetemp") + 1] = str(root / "single/tmp")
                self.assertEqual(actual[6:], replaced)
                self.assertEqual(receipt, directory / "windows-test-temp/receipt.json")
                self.assertEqual(options["rss_limit"], 17179869184)
                self.assertEqual(options["timeout"], 3600)
                receipt.parent.mkdir()
                receipt.write_text(json.dumps({"status": "PASS", "policy": "marker", "scopes": ["single"]}))
                return {"command": actual, "peak_tree_rss": 123, "seconds": 0.2}
            with patch.object(watchdog, "run", side_effect=complete) as run, \
                    patch.object(gate, "time", SimpleNamespace(monotonic=lambda: 1000.0)):
                gate.run_guarded(directory, "integration", {}, "windows-x86_64")
            run.assert_called_once()
            record = json.loads((directory / "result.json").read_text())
        self.assertEqual(record["seconds"], 0.2)
        self.assertEqual(record["status"], "COMPLETE")
        self.assertEqual(record["returncode"], 0)
        self.assertEqual(record["return_contract"],
                         "normal return after child exit 0 and Job cleanup/final wait")
        self.assertNotIn("error", record)


if __name__ == "__main__":
    unittest.main()
