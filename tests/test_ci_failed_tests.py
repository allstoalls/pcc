"""The log of a failed CI job names its tests."""

import json
import subprocess
import sys

from scripts.ci_failed_tests import LIMIT, failed_tests, print_failed_tests


def test_failed_tests_of_a_real_run(tmp_path):
    (tmp_path / "test_sample.py").write_text(
        "import pytest\n"
        "@pytest.fixture\n"
        "def broken():\n    raise ValueError('no input')\n"
        "def test_passes():\n    pass\n"
        "def test_fails():\n    assert 1 == 2, 'one is not two'\n"
        "def test_setup(broken):\n    pass\n"
        "@pytest.mark.skip(reason='not here')\n"
        "def test_skipped():\n    pass\n", encoding="utf-8")
    (tmp_path / "test_import.py").write_text("import a_module_that_is_not_there\n", encoding="utf-8")
    live = tmp_path / "live.jsonl"
    subprocess.run(
        [sys.executable, "-m", "pytest", "-o", "addopts=", "-p", "no:cacheprovider", "-q", "--continue-on-collection-errors",
         "-p", "scripts.pytest_live_report", "--pcc-live-report", str(live), "--rootdir", str(tmp_path), str(tmp_path)],
        capture_output=True, timeout=120, check=False)
    lines = sorted(failed_tests(live))
    assert [line.split(" ", 3)[:3] for line in lines] == [
        ["FAILED", "test_import.py", "[collection]"],
        ["FAILED", "test_sample.py::test_fails", "[call]"],
        ["FAILED", "test_sample.py::test_setup", "[setup]"],
    ]
    assert "ModuleNotFoundError" in lines[0] and "AssertionError" in lines[1] and "ValueError" in lines[2]


def test_list_is_limited_and_never_raises(tmp_path, capsys):
    live = tmp_path / "live.jsonl"
    row = {"event": "report", "when": "call", "outcome": "failed", "longrepr": "x" * 500}
    live.write_text("".join(json.dumps(dict(row, nodeid=f"a.py::test_{number}")) + "\n" for number in range(LIMIT + 5))
                    + '{"event": "rep', encoding="utf-8")
    print_failed_tests(live)
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f"{LIMIT + 5} failed test phases in {tmp_path.name}"
    assert len(lines) == LIMIT + 1 and max(map(len, lines)) < 600
    print_failed_tests(tmp_path / "absent.jsonl")
    live.write_text('{"event": "report"}\n', encoding="utf-8")
    print_failed_tests(live)
    assert capsys.readouterr().out.splitlines() == [
        "no list of failed tests: FileNotFoundError", "no list of failed tests: KeyError"]
