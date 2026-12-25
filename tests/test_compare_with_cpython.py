"""The comparison splits programs, reports differences and never builds an archive."""

from __future__ import annotations

import pytest

from scripts import compare_with_cpython as tool


def test_programs_keep_their_number_when_one_is_empty():
    assert tool.split_programs("a = 1\n#--- empty\n\n#---\nb = 2\n") == {0: "a = 1\n", 2: "b = 2\n"}


def test_equal_output_and_status_match_whatever_stderr_says():
    assert tool.differences((0, "x\n", "host note"), (0, "x\n", "")) == ""


def test_difference_names_the_line_and_the_status():
    report = tool.differences((0, "a\nb\n", ""), (139, "a\n", "fault here"))
    assert "exit 0 under CPython, 139 natively" in report
    assert "line 2\n  want b\n  got  " in report
    assert report.endswith("fault here")


def test_compile_failure_names_the_error():
    errors = "Traceback\n  raise SomeError\nPccError: no such thing\n"
    assert tool.compile_failure((1, "", errors)) == "compile failed: PccError: no such thing"
    assert tool.compile_failure(("timeout", "", "")) == "compile timed out"


@pytest.fixture
def program(tmp_path):
    path = tmp_path / "cases.py"
    path.write_text("print(1)\n#---\nprint(2)\n", encoding="utf-8")
    return path


def test_missing_archive_is_reported(program, monkeypatch, capsys):
    monkeypatch.setattr(tool, "current_archive", lambda: "")
    assert tool.main([str(program)]) == 2
    assert "build_runtime_archive.py" in capsys.readouterr().err


def test_one_failure_does_not_hide_the_others(program, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(tool, "environment", lambda _cache: {})
    monkeypatch.setattr(tool, "compare", lambda number, *_rest: "differs" if number == 0 else "")
    archive = tmp_path / "runtime.a"
    archive.write_bytes(b"")
    assert tool.main([str(program), "--archive", str(archive)]) == 1
    output = capsys.readouterr().out
    assert "cases.py 0: print(1)\ndiffers" in output and "1 of 2 match" in output
    assert tool.main([str(program), "1", "--archive", str(archive)]) == 0
    with pytest.raises(SystemExit):
        tool.main([str(program), "5", "--archive", str(archive)])
