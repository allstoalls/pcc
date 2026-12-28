from __future__ import annotations

import json
import os
import subprocess
import stat
from pathlib import Path

import pytest


def test_bootstrap_subprocess_wrapper_enforces_configured_timeout(monkeypatch):
    import pcc.driver.cli_bootstrap as cli

    calls = []
    def fake_run(args, *, check, timeout):
        calls.append((args, check, timeout))
        return object()

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("PCC_BOOTSTRAP_SUBPROCESS_TIMEOUT_SECONDS", "7")

    assert cli._bootstrap_subprocess_run(["tool", "arg"], check=True) is None
    assert calls == [(["tool", "arg"], True, 7)]


def test_source_install_and_cache_file_operations_need_no_commands(tmp_path, monkeypatch):
    from pcc.driver import cli_bootstrap as cli

    def no_process(*args, **kwargs):
        pytest.fail(f"unexpected host command {args}")

    monkeypatch.setattr(subprocess, "run", no_process)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    source = tmp_path / "project" / "tool"
    source.mkdir(parents=True)
    (source / "__init__.py").write_text("value = 42\n")
    data = bytes(range(256)) * 4097
    program = source / "tool.bin"
    program.write_bytes(data)
    program.chmod(0o750)
    target = tmp_path / "private site"
    installed = target / "tool"
    (installed / "old").mkdir(parents=True)
    (installed / "old" / "stale").touch()
    result = cli._native_install_source_payload(str(source.parent), str(target), "tool")
    assert Path(result) == installed
    assert not (installed / "old").exists()
    assert (installed / "tool.bin").read_bytes() == data
    assert (installed / "__init__.py").read_text() == "value = 42\n"
    if os.name != "nt":
        assert stat.S_IMODE((installed / "tool.bin").stat().st_mode) == 0o750

    run = cli._bootstrap_subprocess_run
    copied = tmp_path / "tool.bin"
    moved = tmp_path / "renamed"
    run(["cp", str(program), str(tmp_path)], check=True)
    run(["chmod", "+x", str(copied)], check=True)
    run(["mv", str(copied), str(moved)], check=True)
    assert not copied.exists() and moved.read_bytes() == data
    if os.name != "nt":
        assert stat.S_IMODE(moved.stat().st_mode) == 0o751
    run(["rm", "-f", str(moved)], check=True)
    run(["rm", "-f", str(moved)], check=True)
    assert not moved.exists()


@pytest.mark.pcc_gate(unavailable="POSIX file modes and symlinks" if os.name == "nt" else None)
def test_install_tree_keeps_symlinks_and_does_not_write_through_an_overlay(tmp_path, monkeypatch):
    from pcc.driver import cli_bootstrap as cli

    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    source = tmp_path / "source"
    dest = tmp_path / "dest"
    source.mkdir()
    dest.mkdir()
    (source / "up").symlink_to("..", target_is_directory=True)
    (source / "dangling").symlink_to("missing")
    (source / "config").write_text("new")
    other = tmp_path / "unrelated"
    other.write_text("original")
    (dest / "config").symlink_to(other)
    run = cli._bootstrap_subprocess_run
    run(["cp", "-R", str(source) + "/.", str(dest)], check=True)
    assert (dest / "config").read_text() == "new" and other.read_text() == "original"
    assert os.readlink(dest / "up") == ".."
    assert os.readlink(dest / "dangling") == "missing"
    run(["rm", "-rf", str(dest / "up")], check=True)
    assert not (dest / "up").is_symlink() and source.is_dir()
    alias = tmp_path / "alias"
    alias.hardlink_to(other)
    with pytest.raises(OSError):
        run(["cp", str(other), str(alias)], check=True)
    assert other.read_text() == "original"


def test_bootstrap_cli_parses_observability_flags():
    from pcc.driver.cli_bootstrap import parse_bootstrap_cli_args

    parsed, status, err = parse_bootstrap_cli_args([
        "--diagnostic-format", "json",
        "--profile-json", "profile.json",
        "--explain-fallback",
        "--backend", "self",
        "-o", "out",
        "prog.py",
    ])

    assert status == 0, err
    assert parsed is not None
    assert parsed[-3:] == ("json", "profile.json", True)


def test_bootstrap_cli_writes_profile_json_on_success(monkeypatch, tmp_path):
    import pcc.driver.cli_bootstrap as cli

    src = tmp_path / "prog.py"
    src.write_text("print('ok')\n", encoding="utf-8")
    out = tmp_path / "prog.out"
    profile = tmp_path / "profile.json"
    calls = []

    def fake_compile(*args, **kwargs):
        calls.append((args, kwargs))
        Path(args[1]).write_text("fake", encoding="utf-8")

    monkeypatch.setattr("pcc.frontends.python.pipeline.compile_python", fake_compile)
    status = cli.bootstrap_cli_main([
        "--profile-json", str(profile),
        "-o", str(out),
        str(src),
    ])

    assert status == 0
    assert calls
    data = json.loads(profile.read_text(encoding="utf-8"))
    assert data["schema"] == "pcc.profile.v1"
    assert data["metadata"]["entry"] == "cli_bootstrap"
    assert data["metadata"]["time_unit"] == "seconds"
    assert "phase_totals_s" in data


# The stand-in program is a shell script.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_bootstrap_cli_without_output_compiles_to_temp_and_runs(monkeypatch, tmp_path):
    import pcc.driver.cli_bootstrap as cli

    src = tmp_path / "prog.py"
    src.write_text("print('ok')\n", encoding="utf-8")
    calls = []

    def fake_compile(_src, out, **_kwargs):
        calls.append((_src, out))
        out_path = Path(out)
        out_path.write_text("#!/bin/sh\nprintf 'ran-temp\\n'\n", encoding="utf-8")
        out_path.chmod(out_path.stat().st_mode | stat.S_IXUSR)

    monkeypatch.setattr("pcc.frontends.python.pipeline.compile_python", fake_compile)
    monkeypatch.setattr(cli, "_become_program", cli._run_program)  # not this process
    monkeypatch.setenv("PCC_PY_RUN_CACHE_DIR", str(tmp_path / "cache"))
    status = cli.bootstrap_cli_main([str(src)])

    assert status == 0
    assert calls


# The stand-in program is a shell script.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_bootstrap_cli_without_output_reuses_run_cache(monkeypatch, tmp_path):
    import pcc.driver.cli_bootstrap as cli

    src = tmp_path / "prog.py"
    src.write_text("print('ok')\n", encoding="utf-8")
    calls = []

    def fake_compile(_src, out, **_kwargs):
        calls.append((_src, out))
        out_path = Path(out)
        out_path.write_text("#!/bin/sh\nprintf 'cached\\n'\n", encoding="utf-8")
        out_path.chmod(out_path.stat().st_mode | stat.S_IXUSR)

    monkeypatch.setattr("pcc.frontends.python.pipeline.compile_python", fake_compile)
    monkeypatch.setattr(cli, "_become_program", cli._run_program)  # not this process
    monkeypatch.setenv("PCC_PY_RUN_CACHE_DIR", str(tmp_path / "cache"))

    assert cli.bootstrap_cli_main([str(src)]) == 0
    assert cli.bootstrap_cli_main([str(src)]) == 0
    assert len(calls) == 1


# The stand-in program is a shell script.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_cli_core_without_output_cache_separates_link_args(monkeypatch, tmp_path):
    import pcc.driver.cli_core as cli
    import pcc.frontends.python.pipeline as pipeline

    src = tmp_path / "prog.py"
    src.write_text("print('ok')\n", encoding="utf-8")
    calls = []

    def fake_compile(_src, out, **kwargs):
        calls.append((_src, out, tuple(kwargs.get("link_args", ()))))
        out_path = Path(out)
        out_path.write_text("#!/bin/sh\nprintf 'cached\\n'\n", encoding="utf-8")
        out_path.chmod(out_path.stat().st_mode | stat.S_IXUSR)

    monkeypatch.setattr(pipeline, "compile_python", fake_compile)
    monkeypatch.setattr(cli, "_become_program", cli._run_program)  # not this process
    monkeypatch.setenv("PCC_PY_RUN_CACHE_DIR", str(tmp_path / "cache"))

    assert cli.cli_main([str(src)]) == 0
    assert cli.cli_main([str(src)]) == 0
    assert len(calls) == 1
    assert cli.cli_main(["--link-arg=-Wl,-dead_strip", str(src)]) == 0
    assert len(calls) == 2
    assert calls[-1][2] == ("-Wl,-dead_strip",)


def test_script_cache_preserves_explicit_pass_selection(monkeypatch, tmp_path):
    from pcc.driver import cli_core
    from pcc.frontends.python import pipeline

    source = tmp_path / "main.py"
    source.write_text("print(42)\n")
    calls = []
    ran = []

    def compile_script(_src, out, **kwargs):
        selected = os.environ.get("PCC_PYTHON_IR_PASSES") or "default"
        calls.append(selected)
        Path(out).write_text(selected)

    def run_script(command):
        ran.append(Path(command[0]).read_text())
        return 0

    monkeypatch.delenv("PCC_PYTHON_IR_PASSES", raising=False)
    monkeypatch.delenv("PCC_DISABLE_PY_RUN_CACHE", raising=False)
    monkeypatch.setenv("PCC_PY_RUN_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(pipeline, "compile_python", compile_script)
    monkeypatch.setattr(cli_core, "_become_program", run_script)
    for flags in ([], ["--pass", "dce"], ["--pass=dce"], []):
        assert cli_core.cli_main([*flags, str(source)]) == 0
    assert calls == ["default", "dce"]
    assert ran == ["default", "dce", "dce", "default"]


def test_cli_core_forwards_python_link_args_in_executable_and_emit_modes(
    monkeypatch,
    tmp_path,
):
    import pcc.driver.cli_core as cli
    import pcc.frontends.python.pipeline as pipeline

    src = tmp_path / "prog.py"
    src.write_text("print('ok')\n", encoding="utf-8")
    executable = tmp_path / "prog.out"
    emitted_ir = tmp_path / "prog.ll"
    calls = []
    requested = ["-Wl,-rpath,/tmp/pcc-cli-link-arg", "/tmp/libclihelper.a"]

    def fake_compile(_src, _out, **kwargs):
        calls.append(
            (
                bool(kwargs.get("emit_llvm_only")),
                list(kwargs.get("link_args", ())),
            )
        )

    monkeypatch.setattr(pipeline, "compile_python", fake_compile)

    assert cli.cli_main(
        [
            "--link-arg=" + requested[0],
            "--link-arg",
            requested[1],
            str(src),
            "-o",
            str(executable),
        ]
    ) == 0
    assert cli.cli_main(
        [
            "--link-arg=" + requested[0],
            "--link-arg",
            requested[1],
            "--emit-llvm=" + str(emitted_ir),
            str(src),
        ]
    ) == 0

    assert calls == [(False, requested), (True, requested)]


def test_python_entry_infers_project_root_for_tests_dir(monkeypatch, tmp_path):
    import pcc.driver.cli_core as cli

    project = tmp_path / "project"
    tests = project / "tests"
    tests.mkdir(parents=True)
    src = tests / "submission_tests.py"
    src.write_text("import perf_takehome\n", encoding="utf-8")
    (project / "perf_takehome.py").write_text("VALUE = 1\n", encoding="utf-8")

    monkeypatch.delenv("PCC_PACKAGE_SITE", raising=False)
    roots = cli._inferred_package_site_roots(str(src))

    assert str(tests.resolve()) in roots
    assert str(project.resolve()) in roots


def test_bootstrap_cli_formats_hard_error_as_json(monkeypatch, tmp_path, capsys):
    import pcc.driver.cli_bootstrap as cli

    src = tmp_path / "bad.py"
    src.write_text("print('bad')\n", encoding="utf-8")
    profile = tmp_path / "profile.json"

    def fake_compile(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr("pcc.frontends.python.pipeline.compile_python", fake_compile)
    status = cli.bootstrap_cli_main([
        "--diagnostic-format=json",
        "--profile-json", str(profile),
        "--explain-fallback",
        "--emit-llvm",
        str(src),
    ])

    assert status == 1
    err = capsys.readouterr().err
    data = json.loads(err)
    assert data["schema"] == "pcc.diagnostics.v1"
    diag = data["diagnostics"][0]
    assert diag["code"] == "PCC-PY-COMPILE-001"
    assert diag["phase"] == "python-frontend"
    assert "boom" in diag["message"]
    assert "fallback_explain" in "\n".join(diag["notes"])
    assert diag["notes"] == [
        "exception_type=Exception; backend=self; ir_scaffold=on; "
        "fallback_explain=unknown: no fallback routing decision was recorded"
    ]
    assert diag["metadata"] == {"backend": "self", "ir_scaffold": "on"}
    assert diag["severity"] == "error"
    assert data["has_errors"] is True
    assert profile.exists()
    assert json.loads(profile.read_text(encoding="utf-8"))["metadata"]["backend"] == "self"


def test_bootstrap_cli_pytest_mode_uses_pcc1_native_runner(monkeypatch, tmp_path):
    import pcc.driver.cli_bootstrap as cli

    test_dir = tmp_path / "tests"
    test_dir.mkdir()
    (test_dir / "test_sample.py").write_text(
        "from pcc.test_runner import fixture\n\n"
        "@fixture\n"
        "def value() -> int:\n"
        "    return 7\n\n"
        "def test_sample(value: int) -> None:\n"
        "    assert value == 7\n",
        encoding="utf-8",
    )

    calls = []

    def fake_run(cmd, *, check, timeout=None):
        calls.append((cmd, check))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(cli.sys, "executable", "/tmp/pcc1")
    monkeypatch.setenv("TMPDIR", str(tmp_path))

    status = cli.bootstrap_cli_main(["--pytest", str(test_dir), "-q", "-n0"])

    assert status == 0
    scratch = tmp_path / ("pcc1-pytest-" + str(os.getpid()))
    runners = list(scratch.glob("runner_*.py"))
    assert len(runners) == 1
    runner = runners[0]
    executable = runner.with_suffix(".out")
    assert calls == [
        (["/tmp/pcc1", str(runner), "-o", str(executable), "--ir-scaffold=on"], True),
        ([str(executable)], True),
    ]
    assert "run_tests([test_sample])" in runner.read_text(encoding="utf-8")
    assert not any("uv" in arg for cmd, _ in calls for arg in cmd)


def test_bootstrap_cli_pytest_mode_defaults_to_tests(monkeypatch, tmp_path):
    import pcc.driver.cli_bootstrap as cli

    calls = []

    def fake_run(cmd, *, check, timeout=None):
        calls.append((cmd, check))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(cli.sys, "executable", "/tmp/pcc1")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    test_dir = tmp_path / "tests"
    test_dir.mkdir()
    (test_dir / "test_sample.py").write_text(
        "def test_sample() -> None:\n"
        "    assert 1 + 1 == 2\n",
        encoding="utf-8",
    )

    status = cli.bootstrap_cli_main(["--pytest"])

    assert status == 0
    assert calls[0][0][0] == "/tmp/pcc1"


def test_bootstrap_cli_pytest_mode_reports_failure(monkeypatch, capsys):
    import pcc.driver.cli_bootstrap as cli

    def fake_run(cmd, *, check, timeout=None):
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(subprocess, "run", fake_run)

    status = cli.bootstrap_cli_main(["--pytest", "-m", "slow"])

    assert status == 2
    assert "supports only -m integration" in capsys.readouterr().err


def test_bootstrap_cli_pytest_mode_honors_integration_marker(monkeypatch, tmp_path):
    import pcc.driver.cli_bootstrap as cli

    test_dir = tmp_path / "tests"
    test_dir.mkdir()
    (test_dir / "test_sample.py").write_text(
        "import pytest\n"
        "pytestmark = pytest.mark.integration\n\n"
        "def test_unit() -> None:\n"
        "    assert True\n\n"
        "def test_integration() -> None:\n"
        "    assert True\n",
        encoding="utf-8",
    )
    calls = []

    def fake_run(cmd, *, check, timeout=None):
        calls.append((cmd, check))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(cli.sys, "executable", "/tmp/pcc1")
    monkeypatch.setenv("TMPDIR", str(tmp_path))

    status = cli.bootstrap_cli_main(["--pytest", "-m", "integration", str(test_dir)])

    assert status == 0
    runner = tmp_path / ("pcc1-pytest-" + str(os.getpid()))
    generated = next(runner.glob("runner_*.py"))
    text = generated.read_text(encoding="utf-8")
    assert "pytestmark = None" in text
    assert "run_tests([test_unit, test_integration])" in text


def test_bootstrap_cli_pytest_mode_honors_literal_skipif(monkeypatch, tmp_path):
    import pcc.driver.cli_bootstrap as cli

    test_dir = tmp_path / "tests"
    test_dir.mkdir()
    (test_dir / "test_sample.py").write_text(
        "import pytest\n\n"
        "@pytest.mark.skipif(True, reason='skip')\n"
        "def test_skipped() -> None:\n"
        "    assert False\n\n"
        "@pytest.mark.skipif(False, reason='run')\n"
        "def test_kept() -> None:\n"
        "    assert True\n",
        encoding="utf-8",
    )
    calls = []

    def fake_run(cmd, *, check, timeout=None):
        calls.append((cmd, check))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(cli.sys, "executable", "/tmp/pcc1")
    monkeypatch.setenv("TMPDIR", str(tmp_path))

    status = cli.bootstrap_cli_main(["--pytest", str(test_dir), "-q", "-n0"])

    assert status == 0
    runner = tmp_path / ("pcc1-pytest-" + str(os.getpid()))
    generated = next(runner.glob("runner_*.py"))
    text = generated.read_text(encoding="utf-8")
    assert "run_tests([test_kept])" in text
    assert "test_skipped])" not in text


def test_bootstrap_cli_c_dispatch_uses_full_cli_in_process(monkeypatch):
    import pcc.driver.cli_bootstrap as cli
    import pcc.driver.cli_core as core

    calls = []

    monkeypatch.delenv("PCC_BACKEND", raising=False)
    monkeypatch.setenv("PCC_HOST_PCC", "/usr/bin/false")
    monkeypatch.setenv("PCC_HOST_PYTHON", "/usr/bin/false")
    monkeypatch.setattr(core, "cli_main", lambda argv: calls.append(argv) or 0)

    status = cli.bootstrap_cli_main(["hello.c", "--cpp-arg=-DTEST=1"])

    assert status == 0
    assert calls == [["hello.c", "--cpp-arg=-DTEST=1"]]


def test_bootstrap_cli_capi_symbol_tables_match_representative_symbols():
    import pcc.driver.cli_bootstrap as cli

    assert cli._native_known_capi_header("PyLong_FromLong") == "longobject.h"
    assert cli._native_known_capi_header("PyObject_CallNoArgs") == "abstract.h"
    assert cli._native_known_capi_header("PyArray_API") == "numpy/arrayobject.h"
    assert cli._native_known_capi_header("PyArray_CustomThing") == (
        "numpy/arrayobject.h"
    )
    assert cli._native_known_capi_header("PyUFunc_CustomThing") == (
        "numpy/ufuncobject.h"
    )
    assert cli._native_known_capi_header("TotallyMissingSymbol") is None

    assert cli._native_capi_implemented("PyLong_FromLong") is True
    assert cli._native_capi_implemented("PyObject_CallNoArgs") is True
    assert cli._native_capi_implemented("PyArray_API") is True
    assert cli._native_capi_implemented("TotallyMissingSymbol") is False


def test_bootstrap_array_core_split_module_keeps_native_report_shape(capsys):
    from pcc.driver.cli_bootstrap_array_core import _run_native_package_array_core_from_pcc1

    status = _run_native_package_array_core_from_pcc1([
        "--literal",
        "[[1,2,3],[4,5,6]]",
        "--json",
    ])

    assert status == 0
    report = json.loads(capsys.readouterr().out)
    assert report["schema"] == "pcc.array-core.v1"
    assert report["ok"] is True
    assert report["shape"] == [2, 3]
    assert report["strides"] == [24, 8]
    assert report["dtype"] == "int64"


def test_bootstrap_cli_routes_array_core_to_split_native_module(monkeypatch):
    import pcc.driver.cli_bootstrap as cli

    calls = []

    def fake_array_core(args):
        calls.append(args)
        return 17

    monkeypatch.setattr(cli, "_run_native_package_array_core_from_pcc1", fake_array_core)

    assert cli._run_python_module_from_pcc1([
        "-m",
        "pcc.package.array_core",
        "--literal",
        "[1]",
    ]) == 17
    assert cli._run_python_module_from_pcc1([
        "-m",
        "pcc.package",
        "array-core",
        "--shape",
        "2,3",
    ]) == 17

    assert calls == [["--literal", "[1]"], ["--shape", "2,3"]]


@pytest.mark.parametrize("diagnostic_format", ["json", "text"])
@pytest.mark.parametrize("explain_fallback", [False, True])
def test_bootstrap_compile_error_fallback_explanation_is_opt_in(
    monkeypatch, diagnostic_format, explain_fallback,
):
    import pcc.driver.cli_bootstrap as cli

    monkeypatch.delenv("PCC_DEBUG_CODEGEN_PHASES", raising=False)
    monkeypatch.delenv("PCC_DEBUG_BOOTSTRAP_TRACE", raising=False)

    class ErrorWithoutRepr(RuntimeError):
        def __repr__(self):
            raise AssertionError("formatting must not inspect exception repr")

    class UnrelatedMetadata:
        def __repr__(self):
            raise AssertionError("formatting must not inspect unrelated metadata")

    message = 'original "failure"\nnext line'
    formatted = cli._format_compile_error(
        ErrorWithoutRepr(message),
        options=cli.ObservabilityOptions(
            diagnostic_format=diagnostic_format,
            explain_fallback=explain_fallback,
            phase="python-frontend",
        ),
        metadata={
            "backend": "self",
            "ir_scaffold": "auto",
            "unrelated": UnrelatedMetadata(),
        },
    )
    note = "exception_type=Exception; backend=self; ir_scaffold=auto"
    if explain_fallback:
        note += (
            "; fallback_explain=unknown: "
            "no fallback routing decision was recorded"
        )
    if diagnostic_format == "json":
        payload = json.loads(formatted)
        diagnostic = payload["diagnostics"][0]
        assert payload["has_errors"] is True
        assert diagnostic["code"] == "PCC-PY-COMPILE-001"
        assert diagnostic["severity"] == "error"
        assert diagnostic["phase"] == "python-frontend"
        assert diagnostic["message"] == message
        assert diagnostic["notes"] == [note]
        assert diagnostic["metadata"] == {"backend": "self", "ir_scaffold": "auto"}
    else:
        assert formatted == (
            "error: PCC-PY-COMPILE-001: [python-frontend] "
            + message + "\n  note: " + note
        )


@pytest.mark.parametrize("metadata", [None, {}])
def test_bootstrap_compile_error_without_route_data_remains_unknown(
    monkeypatch, metadata,
):
    import pcc.driver.cli_bootstrap as cli

    monkeypatch.delenv("PCC_DEBUG_CODEGEN_PHASES", raising=False)
    monkeypatch.delenv("PCC_DEBUG_BOOTSTRAP_TRACE", raising=False)
    error = RuntimeError("")
    error.pcc_message = "original stored failure"
    formatted = cli._format_compile_error(
        error,
        options=cli.ObservabilityOptions(
            diagnostic_format="json", explain_fallback=True,
        ),
        metadata=metadata,
    )
    diagnostic = json.loads(formatted)["diagnostics"][0]
    assert diagnostic["message"] == "original stored failure"
    assert diagnostic["notes"] == [
        "exception_type=Exception; fallback_explain=unknown: "
        "no fallback routing decision was recorded"
    ]
    assert diagnostic["metadata"] == {}


def test_bootstrap_cli_pytest_mode_does_not_run_failed_compile(
    monkeypatch, tmp_path, capsys,
):
    import pcc.driver.cli_bootstrap as cli

    src = tmp_path / "test_sample.py"
    src.write_text("def test_sample():\n    assert True\n", encoding="utf-8")
    calls = []

    def fake_run(cmd, *, check, timeout=None):
        calls.append((cmd, check, timeout))
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(cli.sys, "executable", "/tmp/pcc1")
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setenv("PCC_BOOTSTRAP_SUBPROCESS_TIMEOUT_SECONDS", "7")

    assert cli.bootstrap_cli_main(["--pytest", str(src)]) == 1
    scratch = tmp_path / ("pcc1-pytest-" + str(os.getpid()))
    runners = list(scratch.glob("runner_*.py"))
    assert len(runners) == 1
    runner = runners[0]
    assert calls == [
        (["/tmp/pcc1", str(runner), "-o", str(runner.with_suffix(".out")),
          "--ir-scaffold=on"], True, 7),
    ]
    assert "0 pcc1 pytest file(s) passed, 1 failed" in capsys.readouterr().out


@pytest.mark.parametrize("route", ["bootstrap", "full", "execute"])
@pytest.mark.parametrize("cached", [True, False])
def test_full_driver_retains_logical_script_arguments(tmp_path, monkeypatch, route, cached):
    from pcc.driver import cli_bootstrap, cli_core
    from pcc.frontends.python import pipeline

    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.setenv("PCC_PY_RUN_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("PCC_DISABLE_PY_RUN_CACHE", "" if cached else "1")
    source = tmp_path / "sample with spaces.py"
    source.write_text("def main(): return 42\nprint(main())\n")
    compiled = []
    ran = []

    def compile_script(src, out, **_options):
        compiled.append(src)
        Path(out).write_text("built")

    def launch(argv):
        assert Path(argv[0]).read_text() == "built"
        ran.append(argv[1:])
        return 0

    monkeypatch.setattr(pipeline, "compile_python", compile_script)
    monkeypatch.setattr(cli_core, "_become_program", launch)
    monkeypatch.setattr(cli_core, "_run_program", launch)
    args = ["a b", "--pass", "汉字"]
    for _ in range(2):
        if route == "execute":
            status = cli_core.execute_cli(path=str(source), prog_args=args)
        else:
            entry = cli_bootstrap.bootstrap_cli_main if route == "bootstrap" else cli_core.cli_main
            status = entry(["--no-cache", str(source), "--", *args])
        assert status == 0
    assert compiled == [str(source)] * (1 if cached else 2)
    assert ran == [["--pcc-internal-python-argv0-v1", "script", str(source), *args]] * 2


@pytest.mark.parametrize("route", ["full", "execute"])
def test_default_script_modes_are_resolved_before_cache_lookup(tmp_path, monkeypatch, capsys, route):
    from pcc.driver import cli_core
    from pcc.frontends.python import pipeline

    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.setenv("PCC_PY_RUN_CACHE_DIR", str(tmp_path / "cache"))
    for name in ("PCC_DISABLE_PY_RUN_CACHE", "PCC_PYTHON_INCLUDE_MODULES", "PCC_IR_SCAFFOLD", "PCC_BACKEND"):
        monkeypatch.delenv(name, raising=False)
    source = tmp_path / "app.py"
    source.write_text("def main(): return 42\nprint(main())\n")
    built = []
    images = []

    def build(src, out, **options):
        built.append((options["ir_scaffold_mode"], options["backend"]))
        Path(out).write_text("built")

    def run():
        if route == "full":
            return cli_core.cli_main(["--no-cache", str(source)])
        return cli_core.execute_cli(path=str(source))

    monkeypatch.setattr(pipeline, "compile_python", build)
    monkeypatch.setattr(cli_core, "_become_program", lambda argv: images.append(argv[0]) or 0)
    assert run() == 0 and built == [("on", "self")]
    monkeypatch.setenv("PCC_IR_SCAFFOLD", "auto")
    assert run() == 0 and images[0] == images[1]
    monkeypatch.setenv("PCC_IR_SCAFFOLD", "off")
    assert run() == 0 and images[0] != images[2]
    assert built == [("on", "self"), ("off", "self")]
    monkeypatch.setenv("PCC_IR_SCAFFOLD", "invalid")
    assert run() != 0 and "invalid" in capsys.readouterr().err
    assert len(images) == 3 and len(built) == 2


@pytest.mark.parametrize("flag", ["--emit-obj", "--emit-asm", "--emit-shared"])
@pytest.mark.parametrize("route", ["command", "execute"])
def test_unsupported_emission_never_executes_the_script(tmp_path, monkeypatch, capsys, flag, route):
    from pcc.driver import cli_core

    source = tmp_path / "program.py"
    source.write_text("raise AssertionError('unexpected run')\n")
    output = tmp_path / "output"
    monkeypatch.setattr(cli_core, "_run_program", lambda argv: pytest.fail("executed the script"))
    monkeypatch.setattr(cli_core, "_python_run_cache_path", lambda *a, **kw: pytest.fail("ran the script"))
    if route == "command":
        status = cli_core.cli_main([flag, str(output), str(source)])
    else:
        status = cli_core.execute_cli(path=str(source), **{flag[2:].replace("-", "_"): str(output)})
    assert status == 1 and flag in capsys.readouterr().err
    assert not output.exists()
