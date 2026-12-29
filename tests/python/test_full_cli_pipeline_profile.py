"""Public Python profiles include the work performed below the CLI wrapper."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.diagnostics import compile_observability, wiring
from pcc.driver import cli_core
from pcc.frontends.python import pipeline, pipeline_profile
from scripts.verify_nolibpython import check_native_linkage


@pytest.mark.usefixtures("host_compiler")
@pytest.mark.parametrize("entry", ["inline", "execute"])
@pytest.mark.parametrize("fail", [False, True])
def test_one_writer_keeps_completed_pipeline_work(tmp_path, monkeypatch, capsys, entry, fail):
    source = tmp_path / "demo.py"
    output = tmp_path / "demo.ll"
    profile = tmp_path / "new" / "profile.json"
    source.write_text("def answer(): return 42\n")
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.setattr(wiring, "_LAST_CLI_OBSERVABILITY", {})
    monkeypatch.delenv("PCC_PROFILE_JSON", raising=False)
    monkeypatch.delenv("PCC_DIAGNOSTIC_FORMAT", raising=False)
    writes = []
    write = compile_observability.write_profile_json

    def record(path, recorder):
        writes.append(path)
        write(path, recorder)

    def routed(src, out, *, profile, **kwargs):
        assert src == str(source)
        pipeline_profile.profile_counter(profile, "multi_files", 2)
        start = pipeline_profile.profile_begin(profile)
        pipeline_profile.profile_end(profile, "multi_frontend_codegen_safe_workers", start, "two modules")
        pipeline_profile.profile_end(profile, "multi_frontend_codegen_safe_workers", start)
        if fail:
            raise RuntimeError("after code generation")
        Path(out).write_text("complete\n")

    monkeypatch.setattr(compile_observability, "write_profile_json", record)
    monkeypatch.setattr(wiring, "write_profile_json", record)
    monkeypatch.setattr(pipeline, "_compile_python_routed", routed)
    argv = ["--no-cache", "--profile-json", str(profile), "--emit-llvm=" + str(output), str(source)]
    if entry == "inline":
        status = cli_core.cli_main(argv)
    else:
        _, status, err = cli_core.parse_cli_args(argv)
        assert status == 0, err
        status = cli_core.execute_cli(path=str(source), emit_llvm=str(output), no_cache=True)
    assert status == (1 if fail else 0)
    assert output.exists() is not fail
    if fail:
        assert "after code generation" in capsys.readouterr().err
    assert writes == [str(profile)]
    data = json.loads(profile.read_text())
    assert data["metadata"]["entry"] == "cli_core"
    assert data["counters"]["multi_files"] == 2
    name = "multi_frontend_codegen_safe_workers"
    events = [e for e in data["events"] if e["name"] == name]
    assert len(events) == 2 and events[0]["metadata"]["detail"] == "two modules"
    assert events[0]["start_ns"] == events[1]["start_ns"] >= 0
    assert data["phase_totals_ms"][name] == sum(e["duration_ms"] for e in events)
    assert sum(e["name"] == "python-frontend" for e in data["events"]) == 1


def test_profile_does_not_change_arbitrary_callback_arguments(tmp_path):
    calls = []

    def compile_fn(*args, **kwargs):
        calls.append((args, kwargs))

    options = compile_observability.ObservabilityOptions(
        phase="python-frontend", profile_json=str(tmp_path / "profile.json"),
    )
    compile_observability.observed_compile(compile_fn, "program", options=options)
    assert calls == [(("program",), {})]


@pytest.mark.parametrize("compiler", [
    "pcc0", pytest.param("pcc1", marks=pytest.mark.pcc_gate(probe="pcc1")),
])
def test_full_cli_reports_the_compiled_program(tmp_path, pcc_runtime_archive, compiler):
    root = Path(__file__).resolve().parents[2]
    env = dict(os.environ, PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive),
               PCC_SOURCE_ROOT=str(root), PCC_REPO_ROOT=str(root), PCC_NO_AUTO_PCC1="1",
               PCC_SELF_BACKEND_OBJECT_CACHE_DIR=str(tmp_path / "objects"),
               PCC_PY_FRONTEND_IR_CACHE_DIR=str(tmp_path / "frontend"))
    if compiler == "pcc0":
        command = [sys.executable, "-m", "pcc"]
        env["PYTHONPATH"] = str(root)
    else:
        from pcc1_gate import find_current_pcc1

        driver = find_current_pcc1(root)
        assert driver is not None
        check_native_linkage(driver)
        command = [str(driver)]
        env.pop("PYTHONPATH", None)
    source = tmp_path / "demo.py"
    source.write_text("import helper\ndef answer(): return helper.twice(21)\nprint(answer())\n")
    (tmp_path / "helper.py").write_text("def twice(n): return n + n\n")
    binary = tmp_path / ("demo.exe" if os.name == "nt" else "demo")
    profile = tmp_path / "result.json"
    run = subprocess.run([*command, "--no-cache", "--profile-json", str(profile),
                          str(source), "-o", str(binary)], env=env, cwd=tmp_path,
                         capture_output=True, text=True, timeout=240)
    assert run.returncode == 0, run.stdout + run.stderr
    check_native_linkage(binary)
    expected = subprocess.run([sys.executable, "-B", str(source)], cwd=tmp_path,
                              capture_output=True, text=True, check=True, timeout=30)
    result = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert (result.returncode, result.stdout, result.stderr) == (0, expected.stdout, "")
    data = json.loads(profile.read_text())
    assert data["schema"] == "pcc.profile.v1"
    assert data["metadata"]["entry"] == "cli_core"
    assert data["counters"]["multi_files"] >= 2
    assert data["phase_totals_ms"]["compile_python_total"] > 0
    assert data["phase_totals_ms"]["compile_python_multi_total"] > 0
    assert data["phase_totals_ms"]["python-frontend"] > 0
