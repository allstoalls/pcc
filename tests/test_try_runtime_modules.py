"""Trying runtime modules compiles what changed and keeps the result away from the checkout."""

from __future__ import annotations

import os

import pytest

from scripts import try_runtime_modules as tool


def test_only_another_source_or_a_missing_record_is_compiled():
    hashes = {"py_list": "1", "py_dict": "2", "py_str": "3"}
    assert tool.changed_modules(list(hashes), {"py_list": "1", "py_dict": "old"}, hashes) == ["py_dict", "py_str"]


def test_a_copied_function_reaches_the_modules_that_call_it():
    from pcc.frontends.python.runtime_cross_module_inline import cross_module_inline_table

    small = "define i64 @py_small(i64 %x) {\nentry:\n  ret i64 %x\n}\n"
    texts = {
        "owner": small,
        "caller": "declare i64 @py_small(i64)\ndefine i64 @one() {\nentry:\n  %r = call i64 @py_small(i64 1)\n  ret i64 %r\n}\n",
        "stranger": "define i64 @two() {\nentry:\n  ret i64 2\n}\n",
    }
    table = cross_module_inline_table(texts)
    other = cross_module_inline_table({**texts, "owner": small.replace("ret i64 %x", "ret i64 0")})
    assert "py_small" in table and table != other
    assert tool.reached_modules(["caller", "stranger"], texts, table, other) == ["caller"]
    assert tool.reached_modules(["caller", "stranger"], texts, table, dict(table)) == []


def test_a_command_gets_the_archive_and_keeps_the_path_it_had(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", "elsewhere")
    archive = tmp_path / "runtime.a"
    found = tool.environment(tmp_path, archive)
    start, rest = found["PYTHONPATH"].split(os.pathsep)
    assert rest == "elsewhere" and "manifest_codegen_staleness_reason" in (tmp_path / "start" / "sitecustomize.py").read_text()
    assert start == str(tmp_path / "start") and found["PCC_RUNTIME_ARCHIVE"] == str(archive)
    assert found["HOME"] == str(tmp_path / "home") and found["PCC_TEST_NO_NATIVE_PROVISIONING"] == "1"


def test_it_never_writes_into_the_checkout():
    with pytest.raises(SystemExit):
        tool.main([str(tool.ROOT / "build" / "try")])


def test_a_checkout_without_an_archive_says_what_to_run(tmp_path, capsys):
    assert tool.main([str(tmp_path / "try"), "--base", str(tmp_path / "none.a")]) == 2
    assert "build_runtime_archive.py" in capsys.readouterr().err
    assert not (tmp_path / "try").exists()


def test_the_command_runs_with_the_result(tmp_path, monkeypatch):
    base = tmp_path / "base.a"
    (tmp_path / "base.a.objects").mkdir()
    monkeypatch.setattr(tool, "refresh", lambda directory, _base, _target: directory / "base.a")
    script = "import os, sys; sys.exit(0 if os.environ['PCC_RUNTIME_ARCHIVE'].endswith('base.a') else 1)"
    python = tool.sys.executable
    assert tool.main([str(tmp_path / "try"), "--base", str(base), "--", python, "-c", script]) == 0
    assert tool.main([str(tmp_path / "try"), "--base", str(base), "--", python, "-c", "raise SystemExit(3)"]) == 3
