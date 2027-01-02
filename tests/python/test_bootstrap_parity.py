"""Behavioral comparisons must precede acceptance of a self-host image."""

import json
import os
from pathlib import Path
import sys

import pytest

from scripts import bootstrap_parity as parity


def test_portable_barrier_checks_the_selected_image_in_a_private_directory(tmp_path, monkeypatch):
    from scripts import bootstrap

    compiler = tmp_path / "shared" / "pcc1"
    directory = tmp_path / "qualification"
    runtime = str(tmp_path / "libpy_runtime_pcc_py.a")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", runtime)
    monkeypatch.setenv("PCC_BOOTSTRAP_OUT_DIR", str(compiler.parent))

    def check(image, stage, options):
        assert image == compiler and stage == 1
        assert options.out_dir == directory
        assert options.child_env()["PCC_RUNTIME_ARCHIVE"] == runtime
        return 96

    monkeypatch.setattr(bootstrap, "stage_exec_barrier", check)
    assert parity.main([str(compiler), str(directory), "1"]) == 96


@pytest.mark.parametrize("difference", ["returncode", "stdout", "stderr", "both_broken"])
def test_cli_rejects_native_drift_and_broken_host(monkeypatch, tmp_path, difference):
    compiler = tmp_path / "pcc1"
    calls = []

    def observe(command, env):
        native = command[0] == str(compiler)
        args = tuple(command[1:] if native else command[3:])
        calls.append(args)
        if native:
            assert env["PCC_HOST_PYTHON"] == env["CC"] == env["PATH"]
        code = dict(parity.CLI_CASES)[args]
        if args == ("sync", "--help") and (native or difference == "both_broken"):
            if difference == "stdout":
                return 0, b"different", b""
            if difference == "stderr":
                return 0, b"message", b"warning"
            return 1, b"message", b""
        return code, b"message", b""

    monkeypatch.setattr(parity, "_run", observe)
    with pytest.raises(ValueError, match="sync"):
        parity._cli(compiler, {}, parity.native_environment({}, tmp_path))
    assert calls[-1] == ("sync", "--help")


def test_cli_failure_preserves_bounded_terminal_exception(monkeypatch, tmp_path):
    compiler = tmp_path / "pcc1"
    calls = []
    traceback = (
        b"Traceback (most recent call last):\n"
        + b"  File \"compiler_worker.py\", line 42, in dispatch\n" * 200
        + b"RuntimeError: actual terminal cause\n"
    )

    def observe(command, env):
        native = command[0] == str(compiler)
        args = tuple(command[1:] if native else command[3:])
        calls.append(args)
        status = dict(parity.CLI_CASES)[args]
        if args == ("sync", "--help") and native:
            return 1, b"partial help", traceback
        return status, b"expected output", b""

    monkeypatch.setattr(parity, "_run", observe)
    with pytest.raises(ValueError, match="sync") as error:
        parity._cli(compiler, {}, parity.native_environment({}, tmp_path))
    message = str(error.value)
    assert "actual terminal cause" in message
    assert "Traceback (most recent call last)" in message
    assert "partial help" in message
    assert "expected output" in message
    assert "truncated" in message
    # Preserve the previous 640-character bound for each result, even for
    # long escaped traceback output; command context is additional.
    assert len(message.split("pcc0=", 1)[1].split(", pcc1=", 1)[0]) <= 640
    assert len(message.split(", pcc1=", 1)[1]) <= 640
    assert calls[-1] == ("sync", "--help")


@pytest.mark.parametrize("stdout,stderr", [
    (b"", b""),
    (b"plain help", b"an error"),
    (b"\x00" * 10000, b""),
    (b"", b"\xff" * 10000 + b"last error"),
    (b"\x00" * 10000, b"\xff" * 10000 + b"last error"),
])
def test_cli_failure_diagnostic_respects_escaped_output_budget(stdout, stderr):
    message = parity._bounded_cli_result((96, stdout, stderr))
    assert len(message) <= 640
    assert message.startswith("rc=96, stdout=")
    assert ", stderr=" in message
    if len(stdout) < 20 and len(stderr) < 20:
        assert repr(stdout) in message and repr(stderr) in message
        assert "truncated" not in message
    else:
        assert "truncated" in message
        if stderr:
            assert "last error" in message


def test_native_and_host_emit_and_run_the_same_c_inputs(monkeypatch, tmp_path):
    calls = []

    def build(command, args, output, env, execution_env):
        assert "--backend" in args and "--no-cache" in args
        assert Path(args[-1]).exists()
        assert execution_env == {"CC": "denied"}
        calls.append((command, args, output))
        return 42, b"", b""

    monkeypatch.setattr(parity, "_compile_and_run", build)
    parity._c_programs(tmp_path / "pcc1", tmp_path, {}, {"CC": "denied"})
    assert len(calls) == 4
    for host, native in (calls[:2], calls[2:]):
        assert host[0] == [sys.executable, "-m", "pcc"]
        assert native[0] == [str(tmp_path / "pcc1")]
        assert host[1] == native[1]
        assert host[2] != native[2]
    assert "--separate-tus" in calls[2][1]


@pytest.mark.parametrize("drift", [
    "timing", "failed", "absent", "skipped", "stat", "wrong-request", "ir", "disabled",
    "unrotated", "unset-slot",
])
def test_optimization_barrier_checks_real_reports_and_ir(tmp_path, monkeypatch, drift):
    from pcc.frontends.c.evaluator.native_artifact import run_native_c_artifact

    compiler = tmp_path / "pcc1"
    native = parity.native_environment({}, tmp_path)

    def worker(command, environment):
        assert command[:2] == [str(compiler), "--pcc-c-unit-artifact-worker"]
        assert environment == native and native["PATH"] == native["PCC_HOST_PCC"]
        # Exercise the real request, frontend and wire encoder in this
        # process. A bootstrap runs the selected executable in their place.
        request, response = command[2:]
        assert run_native_c_artifact(request, response) == 0
        path = Path(response)
        payload = json.loads(path.read_bytes())
        artifact = payload["artifact"]
        report = artifact["pass_report"]
        metric = report["passes"]["canonicalize"]
        if drift == "timing":
            metric["total_time_ms"] += 1
            report["stats"]["pass.canonicalize.time_ms"] += 1
        elif drift == "failed":
            metric.update(failures=1, last_status="ran", last_detail="")
        elif drift == "absent":
            del report["passes"]["alloc-decision"]
        elif drift == "unrotated":
            report["stats"]["loop-rotate.rotate"] = 0
        elif drift == "unset-slot":
            report["passes"]["loop-rotate"].update(
                failures=1, last_detail="AttributeError: unbound slot",
            )
        elif drift == "skipped":
            report["passes"]["ssa-sccp"].update(runs=0, skips=1)
        elif drift == "stat":
            report["stats"]["ssa.bootstrap.success"] += 1
        elif drift == "wrong-request":
            payload["request_sha256"] = "0" * 64
        elif drift == "ir":
            artifact["ir_text"] += "; drift\n"
        elif drift == "disabled":
            report["disabled_passes"].append("ssa-loop-phi")
        path.write_text(json.dumps(payload))
        return 0, b"", b""

    monkeypatch.setattr(parity, "_run", worker)
    if drift == "timing":
        parity._optimizer_parity(compiler, tmp_path, native)
    else:
        with pytest.raises(ValueError, match="pcc1"):
            parity._optimizer_parity(compiler, tmp_path, native)


def test_windows_compiler_failure_keeps_fault_and_innermost_callers(monkeypatch, tmp_path):
    failure = (b"PCC_UNHANDLED_EXCEPTION code=0xc0000005 rip_rva=0x1234\n"
               b"PCC_UNHANDLED_FRAME 0 return_rva=0x5678\n")
    log = b"frontend progress\n" * 256 + failure + b"older frame\n" * 512 + b"tail"
    monkeypatch.setattr(parity, "_run", lambda *args, **kwargs: (0xc0000005, b"", log))
    with pytest.raises(ValueError, match="units-native.exe compile failed") as caught:
        parity._compile_and_run(["pcc1.exe"], [], tmp_path / "units-native.exe", {}, {})
    detail = str(caught.value)
    assert "rip_rva=0x1234" in detail and "return_rva=0x5678" in detail
    assert "frontend progress" not in detail and "tail" not in detail


def test_python_host_mismatch_prevents_c_acceptance(monkeypatch, tmp_path):
    monkeypatch.setattr(parity, "_cli", lambda *args: None)
    monkeypatch.setattr(parity, "_compile_and_run", lambda *args: (0, b"different", b""))
    monkeypatch.setattr(parity, "_c_programs", lambda *args: pytest.fail("continued after mismatch"))
    assert parity.verify(tmp_path / "pcc1", tmp_path / "program.py", b"native", {}) == 96


@pytest.mark.parametrize("drift", ["none", "pcc0", "native"])
def test_package_control_checks_the_selected_compiler_against_cpython(monkeypatch, tmp_path, drift):
    compiler = tmp_path / "pcc1"
    compiler.touch()
    native = parity.native_environment({}, tmp_path)
    seen = []

    def build(command, args, output, env, execution_env):
        assert Path(args[-1]).name == "consumer.py"
        assert (Path(env["PCC_PACKAGE_SITE"]) / "private_value/__init__.py").is_file()
        assert execution_env == native
        if command[0] == sys.executable:
            assert command[1:] == ["-m", "pcc"]
            current = "pcc0"
        else:
            current = "native"
            if os.name == "posix":
                assert command == [compiler.name]
                assert list(Path(env["PATH"]).iterdir()) == [tmp_path / "bin" / compiler.name]
                assert (Path(env["PATH"]) / command[0]).samefile(compiler)
            else:
                assert command == [str(compiler)]
        seen.append(current)
        return (0, b"41\n" if current == drift else b"42\n", b"")

    monkeypatch.setattr(parity, "_compile_and_run", build)
    if drift == "none":
        parity._package_site(compiler, tmp_path, {}, native)
        assert seen == ["pcc0", "native"]
    else:
        with pytest.raises(ValueError, match=drift):
            parity._package_site(compiler, tmp_path, {}, native)


def test_target_ir_isolated_from_platform_executable_route(tmp_path, monkeypatch):
    from scripts import bootstrap_platform

    host = dict(bootstrap_platform._stage_environment("0"), PCC_HOST_INDEXED_PROCESS_SPLIT="1")
    native = parity.native_environment(host, tmp_path)
    route = {"PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "PCC_DIRECT_INDEXED_KERNEL_EMIT",
             "PCC_HOST_INDEXED_PROCESS_SPLIT"}
    calls = []

    def emit(command, env):
        original = host if command[0] == sys.executable else native
        assert env == {key: value for key, value in original.items() if key not in route}
        assert "--backend" in command and "--python-library" in command
        output = Path(next(arg.split("=", 1)[1] for arg in command if arg.startswith("--emit-llvm=")))
        output.write_text('target triple = "x86_64-unknown-linux-gnu"\ndefine i64 @plus() { ret i64 2 }\n')
        calls.append(output.stem)
        return 0, b"", b""

    monkeypatch.setattr(parity, "_run", emit)
    parity._target_library(tmp_path / "pcc1", tmp_path, host, native)
    assert calls == ["pcc0", "native"]
    assert all(host[key] == native[key] == "1" for key in route)


@pytest.mark.parametrize("bad", ("missing", "wrong_target", "wrong_body", "failure"))
def test_cross_compile_must_publish_target_ir(monkeypatch, tmp_path, bad):
    def emit(command, env):
        path = Path(next(a.split("=", 1)[1] for a in command if a.startswith("--emit-llvm=")))
        if path.stem == "native" and bad == "failure":
            return (1, b"", b"tuple required")
        if path.stem == "native" and bad == "missing":
            return (0, b"", b"")
        target = "bad" if path.stem == "native" and bad == "wrong_target" else "x86_64-unknown-linux-gnu"
        result = "0" if path.stem == "native" and bad == "wrong_body" else "%n"
        path.write_text(f'target triple = "{target}"\ndefine i64 @plus(i64 %n) {{ ret i64 {result} }}\n')
        return 0, b"", b""

    monkeypatch.setattr(parity, "_run", emit)
    with pytest.raises(ValueError, match="native"):
        parity._target_library(tmp_path / "pcc1", tmp_path, {}, {})
