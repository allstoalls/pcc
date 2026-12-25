"""The log of a failed CI job names its tests."""

import json
import subprocess
import sys

import pytest

from scripts import ci_failed_tests as observer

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
    live.write_text("".join((json.dumps(dict(row, nodeid=f"a.py::test_{number}")) + "\n") * 2
                            for number in range(LIMIT + 5))
                    + '{"event": "rep', encoding="utf-8")
    print_failed_tests(live)
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f"more than {LIMIT} failed test phases in {tmp_path.name}"
    assert len(lines) == LIMIT + 1 and max(map(len, lines)) < 600
    assert [line.split(" ", 3)[1] for line in lines[1:]] == [f"a.py::test_{i}" for i in range(LIMIT)]
    print_failed_tests(tmp_path / "absent.jsonl")
    live.write_text('{"event": "report"}\n', encoding="utf-8")
    print_failed_tests(live)
    assert capsys.readouterr().out.splitlines() == [
        "no list of failed tests: FileNotFoundError", "no list of failed tests: KeyError"]


def test_invalid_or_incomplete_report_has_no_detail_output(tmp_path, monkeypatch, capsys):
    live = tmp_path / "live.jsonl"
    valid = b'{"event":"report","outcome":"failed","when":"call","nodeid":"test_sample.py::test_example"}\n'
    for suffix in (b"null\n", b'{"event":', b"\xff\n",
                   b'{"event":"report","outcome":"failed","nodeid":42}\n'):
        live.write_bytes(valid + suffix)
        print_failed_tests(live)
        output = capsys.readouterr().out
        assert output.startswith("no list of failed tests: ") and "FAILED" not in output
    monkeypatch.setattr(observer, "MAX_BYTES", len(valid))
    live.write_bytes(valid + valid)
    print_failed_tests(live)
    assert capsys.readouterr().out == "no list of failed tests: ValueError\n"
    monkeypatch.setattr(observer, "MAX_BYTES", len(valid) * 2)
    monkeypatch.setattr(observer, "MAX_LINE_BYTES", len(valid) - 1)
    print_failed_tests(live)
    assert capsys.readouterr().out == "no list of failed tests: ValueError\n"


def test_optional_output_fault_and_control_exception(tmp_path, monkeypatch):
    live = tmp_path / "missing.jsonl"
    def broken_output(*args, **kwargs):
        raise OSError("ordinary output unavailable")
    monkeypatch.setattr(observer, "print", broken_output, raising=False)
    print_failed_tests(live)
    for control in (KeyboardInterrupt, SystemExit):
        def interrupted(*args, **kwargs):
            raise control()
        monkeypatch.setattr(observer, "print", interrupted)
        with pytest.raises(control):
            print_failed_tests(live)
