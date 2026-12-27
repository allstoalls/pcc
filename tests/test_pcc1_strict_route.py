"""Finite route/argv contracts. Mock process outcomes are NOT native qualification."""
import ast
import inspect
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from pcc.frontends.python import pipeline
from tests import pcc1_route as route

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
           "arm64-apple-darwin", "x86_64-pc-windows-msvc")


@pytest.fixture(autouse=True)
def no_external_process(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("finite route controls must not execute a compiler")
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(route, "_popen", forbidden)


@pytest.fixture
def bound_route(tmp_path, monkeypatch):
    from pcc.frontends.c.evaluator import c_evaluator

    compiler = tmp_path / "pcc1-fixture-not-executed"
    compiler.write_text("argv fixture, not a native executable\n")
    runtime = tmp_path / "runtime-fixture-not-linked.a"
    runtime.write_text("identity path only, not a runtime archive\n")
    log = tmp_path / "routes.jsonl"
    state = SimpleNamespace(native=[], host=[], multi=[], compiler=compiler,
                            runtime=runtime, log=log, response=None,
                            original_signature=inspect.signature(pipeline.compile_python))
    for key, value in (("PCC_TEST_COMPILER", compiler), ("PCC_RUNTIME_ARCHIVE", runtime),
                       (route.LOG_ENV, log), (route.STRICT_ENV, "1"), ("PCC_SELF_LINK", "pcc")):
        monkeypatch.setenv(key, str(value))
    monkeypatch.delenv("PCC_TEST_COMPILER_ROUTED", raising=False)

    def host(*args, **kwargs):
        state.host.append((args, kwargs))
        return "host-recorder-only"

    def multi(*args, **kwargs):
        state.multi.append((args, kwargs))
        return "multi-recorder-only"

    def run(argv, **kwargs):
        state.native.append((argv, kwargs))
        if isinstance(state.response, BaseException):
            raise state.response
        return state.response or SimpleNamespace(returncode=0, stdout="", stderr="")

    # Each explicit seam is restored even though install() assigns its wrappers.
    monkeypatch.setattr(pipeline, "compile_python", host)
    monkeypatch.setattr(pipeline, "compile_python_multi", multi)
    monkeypatch.setattr(c_evaluator, "_compile_translation_unit_artifact_job",
                        c_evaluator._compile_translation_unit_artifact_job)
    monkeypatch.setattr(route, "_HOST_C_ARTIFACT", route._HOST_C_ARTIFACT)
    monkeypatch.setattr(route, "_run_compiler", run)
    monkeypatch.setattr(route, "_SESSION", {})
    route.install()
    state.single = pipeline.compile_python
    state.multiple = pipeline.compile_python_multi
    return state


def test_a_ban_on_build_processes_does_not_stop_the_routed_compiler(monkeypatch):
    """A fixture that forbids cc and friends runs the compiler under test."""
    monkeypatch.undo()
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("a build process"))
    script = "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"
    completed = route._run_compiler([sys.executable, "-c", script], env=dict(os.environ))
    assert (completed.returncode, completed.stdout, completed.stderr) == (3, "out\n", "err\n")
    with pytest.raises(subprocess.TimeoutExpired):
        route._run_compiler([sys.executable, "-c", "import time; time.sleep(60)"],
                            env=dict(os.environ), timeout=0.2)


def test_a_test_that_clears_the_environment_stays_on_the_route(bound_route, monkeypatch):
    for name in (route.LOG_ENV, route.STRICT_ENV):
        monkeypatch.delenv(name)
    bound_route.single("input.py", "output")
    with pytest.raises(pipeline.PyPipelineError, match="strict pcc1 route unsupported"):
        bound_route.single("input.py", "output", backend="llvm")
    assert [row["route"] for row in _rows(bound_route)] == ["native", "native", "unsupported"]
    assert not bound_route.host


def _rows(state):
    return [json.loads(line) for line in state.log.read_text().splitlines()]


@pytest.mark.parametrize("change_input", [False, True])
def test_opt_in_native_compile_evidence_binds_before_after_inputs_and_output(bound_route, monkeypatch, change_input):
    """Inert process seam proves evidence capture, never native execution."""
    s = bound_route
    source, helper, output = (s.compiler.parent / name for name in ("pressure.py", "guards.o", "pressure"))
    source.write_text("print(1)\n")
    helper.write_bytes(b"inert object input")
    monkeypatch.setenv("PCC_TEST_COMPILER_HASH_INPUTS", "1")
    def run(argv, **options):
        s.native.append((argv, options))
        assert options["timeout"] == 900
        if change_input:
            source.write_text("print(2)\n")
        output.write_bytes(b"inert output from process seam")
        return SimpleNamespace(returncode=0, stdout="", stderr="")
    monkeypatch.setattr(route, "_run_compiler", run)
    s.single(str(source), str(output), runtime_archive=str(s.runtime), object_inputs=(str(helper),))
    attempt, complete = _rows(s)
    assert attempt["inputs"] == complete["inputs"]
    assert (complete["inputs"] == complete["inputs_after"]) is (not change_input)
    assert complete["inputs_after"] == route._compile_inputs(s.compiler, s.runtime, source, [helper])
    assert attempt["output_path"] == complete["output_path"] == str(output)
    assert complete["output"] == route._file_identity(output)
    assert len(s.native) == 1 and not s.host


def test_opt_in_identity_keeps_missing_source_negative_on_native_route(bound_route, monkeypatch):
    s = bound_route
    monkeypatch.setenv("PCC_TEST_COMPILER_HASH_INPUTS", "1")
    s.response = SimpleNamespace(returncode=2, stdout="", stderr="native missing input diagnostic")
    with pytest.raises(pipeline.PyPipelineError, match="native missing input diagnostic"):
        s.single(str(s.compiler.parent / "missing.py"), str(s.compiler.parent / "out"))
    attempt, complete = _rows(s)
    assert attempt["inputs"]["source"]["sha256"] is None
    assert complete["output"]["sha256"] is None and complete["outcome"] == "failed"
    assert len(s.native) == 1 and not s.host


def test_ordinary_compile_does_not_add_input_hash_work(bound_route, monkeypatch):
    monkeypatch.delenv("PCC_TEST_COMPILER_HASH_INPUTS", raising=False)
    def forbidden(*args):
        raise AssertionError("ordinary compile must retain its original cost")
    monkeypatch.setattr(route, "_compile_inputs", forbidden)
    bound_route.single("ordinary.py", "ordinary.out")
    assert all("inputs" not in row for row in _rows(bound_route))


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("emit_ir", (False, True))
def test_single_native_argv_preserves_target_output_and_identity(bound_route, target, emit_ir):
    s = bound_route
    s.single("source with space.py", "output with space", target_triple=target,
             emit_llvm_only=emit_ir, verbose=True, runtime_archive=str(s.runtime),
             link_args=("-lm", "-Wl,--as-needed"))
    assert not s.host and not s.multi and len(s.native) == 1
    argv, options = s.native[0]
    assert argv == [str(s.compiler), "--backend", "self", "--ir-scaffold", "on", "--target", target, "--verbose",
                    "--link-arg", "-lm", "--link-arg", "-Wl,--as-needed"] + (
        ["--emit-llvm", "output with space", "source with space.py"] if emit_ir else
        ["source with space.py", "-o", "output with space"])
    assert options["timeout"] == 900
    assert options["env"]["PCC_RUNTIME_ARCHIVE"] == str(s.runtime)
    assert options["env"]["PCC_TEST_COMPILER_ROUTED"] == "1"
    assert options["env"]["PCC_HOST_PYTHON"] == "/usr/bin/false"
    rows = _rows(s)
    assert [r["event"] for r in rows] == ["attempt", "complete"]
    assert rows[0]["invocation"] == rows[1]["invocation"]
    assert rows[1]["outcome"] == "passed" and rows[1]["returncode"] == 0
    assert all(r["compiler"] == str(s.compiler) and r["runtime_archive"] == str(s.runtime)
               and r["target_triple"] == target for r in rows)


UNSUPPORTED = (
    {"backend": "llvm"},
    {"recursive_stdlib": True, "python_library": True}, {"profile": {}}, {"gpu_backend": "metal"},
    {"link_args": ("raw.o",)}, {"link_args": ("raw.obj",)},
)


@pytest.mark.parametrize("options", UNSUPPORTED)
def test_strict_unsupported_never_compiles_on_host(bound_route, options):
    s = bound_route
    with pytest.raises(pipeline.PyPipelineError, match="strict pcc1 route unsupported"):
        s.single("input.py", "output", **options)
    assert not s.host and not s.multi and not s.native
    assert len(_rows(s)) == 1 and _rows(s)[0]["route"] == "unsupported"


def test_a_standard_library_closure_uses_the_multi_module_entry(bound_route, monkeypatch):
    s = bound_route
    output = s.compiler.parent / "closure.ll"
    requests = []

    def run(argv, **options):
        request = Path(argv[2]).read_bytes()
        requests.append(json.loads(request))
        output.write_text("; output of the process seam")
        Path(argv[3]).write_text(json.dumps({
            "schema": "pcc.python-multi-response.v2",
            "request_sha256": route.hashlib.sha256(request).hexdigest(), "outcome": "passed"}))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(route, "_run_compiler", run)
    s.single("some/probe.py", str(output), recursive_stdlib=True, emit_llvm_only=True)
    assert len(requests) == 1 and not s.host and not s.multi
    assert requests[0]["src_paths"] == ["some/probe.py"] and requests[0]["recursive_stdlib"] is True
    assert requests[0]["module_names"] == ["probe"] and requests[0]["entry_module"] == "probe"


@pytest.mark.parametrize("report,kind,text", [
    ("error: PCC-PY-COMPILE-001: [python-frontend] a/b.py:7:12: error: no such type\nhint: use i64\n"
     "  note: exception_type=Exception; backend=self; ir_scaffold=on\n",
     "PyFrontendError", "a/b.py:7:12: error: no such type\nhint: use i64"),
    ("Error: b.py:0:0: error: PCC-PY-COMPILE-001: [python-frontend] needs an AArch64 image\n"
     "  note: exception_type=NotImplementedError\n", "NotImplementedError", "needs an AArch64 image"),
    ("error: PCC-PY-COMPILE-001: [python-frontend] input file not found: x.py\n"
     "  note: exception_type=Exception; backend=self; ir_scaffold=on\n",
     "PyPipelineError", "input file not found: x.py"),
    ("Killed\n", "PyPipelineError", "Killed"),
])
def test_a_native_diagnostic_raises_the_host_exception(bound_route, report, kind, text):
    s = bound_route
    s.response = SimpleNamespace(returncode=1, stdout="", stderr=report)
    with pytest.raises(Exception) as error:
        s.single("input.py", "output")
    assert type(error.value).__name__ == kind and text in str(error.value)


def test_strict_multi_preserves_explicit_order_and_names(bound_route, monkeypatch, capsys):
    s = bound_route
    output = s.compiler.parent / "multi.ll"
    sources = ["two.py", "one.py"]
    modules = ["pkg.second", "pkg.first"]
    # Explicit self overrides a conflicting default, as the API does.
    monkeypatch.setenv("PCC_BACKEND", "llvm")
    def run(argv, **options):
        s.native.append((argv, options))
        assert argv[:2] == [str(s.compiler), "--pcc-python-multi-worker"]
        request = Path(argv[2]).read_bytes()
        assert json.loads(request) == {
            "schema": "pcc.python-multi-request.v2", "src_paths": sources,
            "out_path": str(output), "module_names": modules, "entry_module": "pkg.first",
            "emit_llvm_only": True, "verbose": True, "ir_scaffold_mode": "off",
            "backend": "self", "target_triple": TARGETS[0],
            "recursive_stdlib": True, "runtime_archive": str(s.runtime),
            "link_args": [], "object_inputs": [],
        }
        assert options["env"]["PCC_HOST_PYTHON"] == "/usr/bin/false"
        output.write_text("; actual child output seam, not native qualification")
        Path(argv[3]).write_text(json.dumps({
            "schema": "pcc.python-multi-response.v2",
            "request_sha256": route.hashlib.sha256(request).hexdigest(),
            "outcome": "passed",
        }))
        return SimpleNamespace(returncode=0, stdout="multi stdout", stderr="multi stderr")
    # This finite argv test deliberately intercepts the process, not the compiler.
    from unittest.mock import patch
    with patch.object(route, "_run_compiler", run):
        s.multiple(sources, str(output), module_names=modules, entry_module="pkg.first",
                   emit_llvm_only=True, verbose=True, ir_scaffold_mode="off",
                   backend="self", target_triple=TARGETS[0], recursive_stdlib=True,
                   runtime_archive=str(s.runtime))
    attempt, complete = _rows(s)
    assert attempt["kind"] == complete["kind"] == "compile_python_multi"
    assert attempt["route"] == complete["route"] == "native"
    assert attempt["request_sha256"] == complete["request_sha256"]
    assert complete["outcome"] == "passed" and output.exists()
    assert not s.host and not s.multi and len(s.native) == 1
    captured = capsys.readouterr()
    assert captured.out == "multi stdout" and captured.err == "multi stderr"


def test_strict_multi_rejects_unrepresented_options_and_a_missing_receipt(bound_route, monkeypatch):
    s = bound_route
    output = s.compiler.parent / "multi.ll"
    for options in ({"profile": {}}, {"object_inputs": "x.o"}, {"link_args": "-lm"},
                    {"backend": "llvm"}, {"module_names": "one"}, {"verbose": 1}):
        with pytest.raises(pipeline.PyPipelineError, match="strict pcc1 route unsupported"):
            s.multiple(["one.py", "two.py"], str(output), emit_llvm_only=True, **options)
    monkeypatch.setenv("PCC_BACKEND", "llvm")
    with pytest.raises(pipeline.PyPipelineError, match="strict pcc1 route unsupported"):
        s.multiple(["one.py", "two.py"], str(output), emit_llvm_only=True)
    assert len(_rows(s)) == 7 and all(row["route"] == "unsupported" for row in _rows(s))
    assert not s.host and not s.multi and not s.native
    # The default alias normalizes through the same owned pipeline predicate.
    monkeypatch.setenv("PCC_BACKEND", " SeLf ")
    with pytest.raises(pipeline.PyPipelineError, match="native Python multi unavailable or invalid"):
        s.multiple(["one.py", "two.py"], str(output), emit_llvm_only=True)
    assert len(s.native) == 1 and _rows(s)[-1]["outcome"] == "invalid_artifact"
    assert not s.host and not s.multi


def test_multi_worker_rejects_host_cli_and_invalid_contract(tmp_path, monkeypatch):
    from pcc.driver import cli_bootstrap
    from pcc.frontends.python import native_multi_artifact as worker

    output = tmp_path / "out.ll"
    req = route._multi_request(["two.py", "one.py"], output, emit_llvm_only=True,
                                  module_names=["b", "a"], entry_module="a",
                                  link_args=("-lm",), object_inputs=("extra.o",))
    src, receipt = tmp_path / "request.json", tmp_path / "response.json"
    src.write_text(json.dumps(req))
    assert cli_bootstrap._bootstrap_cli_main_impl(
        ["--pcc-python-multi-worker", str(src), str(receipt)]
    ) == 2
    assert not output.exists() and not receipt.exists()

    seen = []
    def compile_multi(paths, path, **options):
        seen.append((paths, path, options))
        Path(path).write_text("; mock compiled IR")
    monkeypatch.setattr(pipeline, "compile_python_multi", compile_multi)
    for invalid in (dict(req, schema="other"), dict(req, extra=True),
                    dict(req, emit_llvm_only=1), dict(req, backend="llvm"),
                    dict(req, link_args="-lm"), dict(req, object_inputs=[1]),
                    dict(req, module_names="bad"), dict(req, verbose=1)):
        src.write_text(json.dumps(invalid))
        with pytest.raises(ValueError):
            worker.run_native_multi(str(src), str(receipt))
        assert not seen and not receipt.exists() and not output.exists()
    src.write_text(json.dumps(req))
    output.write_text("old output cannot qualify a new call")
    with monkeypatch.context() as patch:
        patch.setattr(pipeline, "compile_python_multi", lambda *args, **kwargs: None)
        with pytest.raises(ValueError, match="published no output"):
            worker.run_native_multi(str(src), str(receipt))
    assert not receipt.exists()
    assert worker.run_native_multi(str(src), str(receipt)) == 0
    assert seen == [(["two.py", "one.py"], str(output), {
        "verbose": False, "emit_llvm_only": True, "entry_module": "a",
        "module_names": ["b", "a"], "ir_scaffold_mode": None, "backend": "self",
        "target_triple": None, "recursive_stdlib": False, "runtime_archive": None,
        "link_args": ("-lm",), "object_inputs": ("extra.o",),
    })]
    assert json.loads(receipt.read_text()) == {
        "schema": worker.RESPONSE_SCHEMA,
        "request_sha256": route.hashlib.sha256(src.read_bytes()).hexdigest(),
        "outcome": "passed",
    }
    with pytest.raises(ValueError, match="already exists"):
        worker.run_native_multi(str(src), str(receipt))
    assert len(seen) == 1


def test_strict_multi_builds_an_executable_through_the_native_worker(bound_route, monkeypatch):
    s = bound_route
    output = s.compiler.parent / "program"

    def run(argv, **options):
        request = Path(argv[2]).read_bytes()
        value = json.loads(request)
        assert value["emit_llvm_only"] is False
        assert value["link_args"] == ["-lm"] and value["object_inputs"] == ["keep.o"]
        output.write_bytes(b"process seam output, not a native program")
        Path(argv[3]).write_text(json.dumps({
            "schema": "pcc.python-multi-response.v2",
            "request_sha256": route.hashlib.sha256(request).hexdigest(), "outcome": "passed"}))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(route, "_run_compiler", run)
    s.multiple(["one.py", "two.py"], str(output), module_names=["one", "two"],
               link_args=("-lm",), object_inputs=("keep.o",))
    assert not s.host and not s.multi
    assert _rows(s)[-1]["outcome"] == "passed"


def test_a_host_unit_keeps_its_compiles_in_this_process(bound_route, host_compiler):
    s = bound_route
    assert s.single("in.py", "out", profile={}) == "host-recorder-only"
    assert s.multiple(["one.py"], "out", profile={}) == "multi-recorder-only"
    assert not s.native and not s.log.exists()


def test_annotation_profiler_declares_its_host_owner(bound_route, request):
    import inspect

    from tests.python import test_compiler_argument_types as witness

    s = bound_route
    parameters = inspect.signature(witness.test_a_compilation_passes_annotated_types).parameters
    assert "host_compiler" in parameters
    request.getfixturevalue("host_compiler")
    assert s.single("in.py", "out", emit_llvm_only=True) == "host-recorder-only"
    assert s.host and not s.native and not s.log.exists()


def test_win64_callback_phase_observer_declares_its_host_owner(bound_route, request):
    from tests.python import test_windows_direct_scalar_call_args as witness

    s = bound_route
    # The normal marker route must still reject an in-process phase observer.
    profile = {"events": []}
    with pytest.raises(pipeline.PyPipelineError, match="strict pcc1 route unsupported: profile"):
        s.single("in.py", "out", profile=profile)
    assert not s.host and not s.native
    marks = witness.test_native_win64_home_space_and_rooted_callback.pytestmark
    fixtures = [mark.args for mark in marks if mark.name == "usefixtures"]
    assert fixtures == [("host_compiler",)]
    # Resolve the real, per-test fixture declared by this witness only.
    request.getfixturevalue(fixtures[0][0])
    assert s.single("in.py", "out", profile=profile) == "host-recorder-only"
    assert s.host[0][1]["profile"] is profile
    assert not s.native


@pytest.mark.parametrize("kind", ("profile", "object-container", "freestanding-unit", "multi"))
def test_non_strict_retains_real_host_call_contract(bound_route, monkeypatch, kind):
    s = bound_route
    monkeypatch.setenv(route.STRICT_ENV, "0")
    if kind == "multi":
        options = {"module_names": ["one", "two"], "profile": {}}
        assert s.multiple(["one.py", "two.py"], "out", **options) == "multi-recorder-only"
        assert s.multi == [((["one.py", "two.py"], "out"), options)]
    else:
        options = {"profile": {"profile": {}}, "object-container": {"object_inputs": "not-a-sequence.o"},
                   "freestanding-unit": {"freestanding_unit": object()}}[kind]
        assert s.single("in.py", "out", **options) == "host-recorder-only"
        assert len(s.host) == 1 and s.host[0][0] == ("in.py", "out")
        for key, value in options.items():
            assert s.host[0][1][key] is value
        assert "object_inputs" in s.host[0][1]
    assert not s.native and _rows(s)[0]["route"] == "host"


def _elf(path, machine):
    from pcc.backend.elf_x86_64 import (ElfObject, ElfSection, ElfSymbol, emit_relocatable,
        SHT_PROGBITS, SHF_ALLOC, SHF_EXECINSTR, STB_GLOBAL, STT_FUNC)
    data = b"\xc3" if machine == 62 else b"\xc0\x03\x5f\xd6"
    obj = ElfObject((ElfSection(".text", SHT_PROGBITS, SHF_ALLOC | SHF_EXECINSTR, 4, data),),
                    (ElfSymbol.null(), ElfSymbol("entry", 1, 0, len(data), STB_GLOBAL, STT_FUNC)),
                    machine=machine)
    path.write_bytes(emit_relocatable(obj))
    return path


@pytest.mark.parametrize("machine,target", ((62, TARGETS[0]), (183, TARGETS[1])))
def test_explicit_real_elf_object_survives_cli_grouping(bound_route, tmp_path, machine, target):
    from pcc.driver.cli_core import _python_link_input_groups
    from pcc.frontends.python.pipeline_self_backend_link import validate_object_inputs
    s = bound_route
    first = _elf(tmp_path / "first.o", machine)
    second = _elf(tmp_path / "second.obj", machine)
    s.single("in.py", "out", object_inputs=(first, second), target_triple=target)
    argv = s.native[0][0]
    args = [argv[i + 1] for i, value in enumerate(argv[:-1]) if value == "--link-arg"]
    objects, flags = _python_link_input_groups("self", args)
    assert objects == [str(first), str(second)] and flags == []
    assert validate_object_inputs(objects, out_path=str(tmp_path / "out"), target_triple=target) == tuple(objects)
    assert not s.host and len(s.native) == 1


@pytest.mark.parametrize("case", ("missing", "ir-output", "wrong-machine", "cc-gap"))
def test_object_negative_expressibility_does_not_fake_native_rejection(bound_route, tmp_path, monkeypatch, case):
    s = bound_route
    obj = tmp_path / "input.o"
    if case != "missing":
        _elf(obj, 62)
    if case == "cc-gap":
        monkeypatch.setenv("PCC_SELF_LINK", "cc")
        with pytest.raises(pipeline.PyPipelineError) as error:
            s.single("in.py", "out", object_inputs=(obj,))
        assert str(error.value) == ("strict pcc1 route unsupported: explicit object_inputs "
                                    "with the cc linker cannot retain their API meaning in the native CLI")
        assert not s.native and _rows(s)[0]["route"] == "unsupported"
    else:
        # This only verifies the adapter sends expressible invalid inputs to
        # the native invocation seam. A real pcc1 rejection is still unrun.
        s.response = SimpleNamespace(returncode=7, stdout="", stderr="fixture native rejection")
        with pytest.raises(pipeline.PyPipelineError, match="exited 7"):
            s.single("in.py", "out", object_inputs=(obj,), emit_llvm_only=case == "ir-output",
                     target_triple=TARGETS[1] if case == "wrong-machine" else TARGETS[0])
        assert len(s.native) == 1 and str(obj) in s.native[0][0]
        assert _rows(s)[-1]["outcome"] == "failed"
    assert not s.host


@pytest.mark.parametrize("platform", ("linux", "win32"))
def test_launcher_exec_preserves_exact_compiler_argv_and_guard(bound_route, monkeypatch, platform):
    from pcc.driver import cli_launcher
    calls = []
    monkeypatch.setattr(cli_launcher, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setattr(os, "execve", lambda path, argv, env: calls.append((path, argv, env)))

    def run(argv, env):
        calls.append((argv[0], argv, env))
        return SimpleNamespace(returncode=9)

    monkeypatch.setattr(subprocess, "run", run)
    args = ["--target", TARGETS[0], "--link-arg", "input.o", "in.py", "-o", "out"]
    if platform == "win32":  # An exec there would end the caller's child at once.
        with pytest.raises(SystemExit) as status:
            cli_launcher._route_to_test_compiler(args)
        assert status.value.code == 9
    else:
        cli_launcher._route_to_test_compiler(args)
    assert len(calls) == 1 and calls[0][:2] == (str(bound_route.compiler), [str(bound_route.compiler)] + args)
    assert calls[0][2]["PCC_TEST_COMPILER_ROUTED"] == "1"
    assert calls[0][2]["PCC_RUNTIME_ARCHIVE"] == str(bound_route.runtime)
    rows = _rows(bound_route)
    assert len(rows) == 1 and rows[0]["event"] == "exec_attempt"
    assert rows[0]["compiler"] == str(bound_route.compiler)
    assert rows[0]["runtime_archive"] == str(bound_route.runtime)
    assert "outcome" not in rows[0] and "returncode" not in rows[0]
    counts = route.summarize(str(bound_route.log))["counts"]
    assert counts["native_exec_attempted"] == 1 and counts["native"] == 0
    assert counts["native_attempted"] == 0 and counts["native_incomplete"] == 0
    finish = _source_function(ROOT / "tests/conftest.py", "pytest_sessionfinish", {"os": os})
    session = SimpleNamespace(config=SimpleNamespace(), exitstatus=0)
    finish(session, 0)
    assert session.exitstatus == 0  # Caller assertions, not exec attempts, own success.


def _source_function(path, name, namespace):
    tree = ast.parse(path.read_text())
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(path), "exec"), namespace)
    return namespace[name]


@pytest.mark.parametrize("record_route", ("host", "unsupported"))
def test_actual_session_finish_fails_caught_gap(bound_route, record_route):
    route._record(record_route, "compile_python", "fixture gap")
    finish = _source_function(ROOT / "tests/conftest.py", "pytest_sessionfinish", {"os": os})
    session = SimpleNamespace(config=SimpleNamespace(), exitstatus=0)
    finish(session, 0)
    assert session.exitstatus == 1


def test_installed_route_has_real_pipeline_keyword_signature(bound_route):
    def shape(signature):
        return [(p.name, p.kind, p.default) for p in signature.parameters.values()]
    assert shape(inspect.signature(bound_route.single)) == shape(bound_route.original_signature)


@pytest.mark.parametrize("gaps", (False, True))
def test_actual_marker_run_binds_admitted_paths_and_refuses_gaps(tmp_path, monkeypatch, gaps):
    from scripts import ci_pytest_markers as gate, ci_worker_size_prior_gate as prior, bootstrap_platform
    from tests import runtime_fixture_provenance
    with monkeypatch.context() as inherited:
        for key in ("PYTEST_ADDOPTS", "PCC_PYTEST_AUTO_CLEAN", "PCC_WITH_THREADS", "PCC_REFCOUNT_KIND"):
            inherited.delenv(key, raising=False)
        inherited.setenv("PCC_TEST_COMPILER", "not-the-admitted-compiler")
        with pytest.raises(AssertionError, match="explicit pcc0/pcc1 fixture"):
            prior.environment()
    root = tmp_path / "root"
    root.mkdir()
    compiler = root / "compiler"
    runtime = root / "runtime.a"
    compiler.write_bytes(b"not executed compiler fixture")
    runtime.write_bytes(b"not linked runtime fixture")
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    manifest_path = bundle / "manifest.json"
    manifest_path.write_text("{}")
    source = {"commit": "a" * 40, "source_sha256": "b" * 64, "clean_commit": True}
    manifest = {"source": source, "producer": {"run_id": 17}, "platform": "macos-arm64",
                "paths": {"compiler": "compiler", "runtime": "runtime.a", "shared_receipt": None},
                "files": {"compiler": {"sha256": gate.digest(compiler)},
                          "runtime.a": {"sha256": gate.digest(runtime)}}}
    events = []
    def admission(*args):
        events.append("admission")
        assert args[0] == root and args[1] == bundle
        return manifest
    def environment():
        events.append("environment")
        assert not os.environ.get("PCC_TEST_COMPILER")
        return {"PCC_TEST_COMPILER_STRICT": "1"}
    def guarded(directory, marker, env, platform_id, **options):
        events.append("guarded")
        assert env["PCC_TEST_COMPILER"] == env["PCC_CURRENT_PCC1"] == str(compiler)
        assert env["PCC_RUNTIME_ARCHIVE"] == str(runtime)
        assert env["PCC_CI_STAGE1_MANIFEST_SHA256"] == gate.digest(manifest_path)
        assert env["PCC_TEST_COMPILER_LOG"] == str(directory / "pcc1-routing.jsonl")
        assert options == {"partition": "bootstrap"}
        (directory / "result.json").write_text("{}")
    monkeypatch.setattr(gate, "ROOT", root)
    monkeypatch.setattr(gate, "host_platform", lambda: "macos-arm64")
    monkeypatch.setattr(gate, "workflow_lease", lambda: {"run_id": 17})
    monkeypatch.setattr(gate, "admit_in_place", admission)
    monkeypatch.setattr(prior, "environment", environment)
    monkeypatch.setattr(bootstrap_platform, "source_identity", lambda: source)
    monkeypatch.setattr(runtime_fixture_provenance, "_verified_test_runtime_archive", lambda *a, **k: None)
    monkeypatch.setattr(gate, "run_guarded", guarded)
    monkeypatch.setattr(gate, "summarize", lambda *a: {"status": "PASS_WITH_GAPS" if gaps else "PASS"})
    monkeypatch.setattr(os, "environ", dict(os.environ))
    os.environ.pop("PCC_TEST_COMPILER", None)
    os.environ.pop("PCC_PLATFORM_TEST_COMPILER", None)
    args = SimpleNamespace(partition="bootstrap", marker="integration", in_place=True,
                           platform="macos-arm64", bundle=bundle,
                           research_source=None, out=tmp_path / "out")
    if gaps:
        with pytest.raises(ValueError, match="missing, gated, skipped or xfailed"):
            gate.run(args)
        assert json.loads((args.out / "receipt.json").read_text())["status"] == "FAIL"
    else:
        assert gate.run(args)["status"] == "PASS"
    assert events == ["admission", "environment", "guarded"]
    # This tests binding/control flow using explicit admission/runner seams,
    # not the already separately qualified bundle validator or any native code.


@pytest.mark.parametrize("outcome", ("failed", "timeout", "error", "passed", "attempt-only"))
def test_native_invocation_outcomes_are_truthful_not_double_counted(bound_route, outcome):
    s = bound_route
    if outcome == "attempt-only":
        route._record("native", "compile_python", "", event="attempt", invocation="fixture:1")
        counts = route.summarize(str(s.log))["counts"]
        assert counts["native_attempted"] == 1 and counts["native"] == 0
        assert counts["native_completed"] == 0 and counts["native_incomplete"] == 1
        finish = _source_function(ROOT / "tests/conftest.py", "pytest_sessionfinish", {"os": os})
        session = SimpleNamespace(config=SimpleNamespace(), exitstatus=0)
        finish(session, 0)
        assert session.exitstatus == 1
        # Equal raw totals must not hide unfinished A behind duplicate B.
        route._record("native", "compile_python", "", event="attempt", invocation="fixture:2")
        for _ in range(2):
            route._record("native", "compile_python", "", event="complete",
                          invocation="fixture:2", outcome="passed", returncode=0)
        counts = route.summarize(str(s.log))["counts"]
        assert counts["native_attempted"] == 2 and counts["native_completed"] == 1
        assert counts["native"] == 1 and counts["native_incomplete"] == 1
        session.exitstatus = 0
        finish(session, 0)
        assert session.exitstatus == 1
        return
    if outcome == "failed":
        s.response = SimpleNamespace(returncode=3, stdout="", stderr="native failure fixture")
        expected = pipeline.PyPipelineError
    elif outcome == "timeout":
        s.response = subprocess.TimeoutExpired([str(s.compiler)], 900)
        expected = subprocess.TimeoutExpired
    elif outcome == "error":
        s.response = FileNotFoundError("invocation never launched")
        expected = FileNotFoundError
    else:
        expected = None
    if expected:
        with pytest.raises(expected):
            s.single("in.py", "out", target_triple=TARGETS[0])
    else:
        s.single("in.py", "out", target_triple=TARGETS[0])
    rows = _rows(s)
    assert len(rows) == 2 and rows[0]["event"] == "attempt" and rows[1]["event"] == "complete"
    assert rows[0]["invocation"] == rows[1]["invocation"]
    assert rows[1]["outcome"] == ("invocation_error" if outcome == "error" else outcome)
    counts = route.summarize(str(s.log))["counts"]
    assert counts["native_attempted"] == 1 and counts["native"] == int(outcome == "passed")
    assert counts["native_completed"] == 1 and counts["native_incomplete"] == 0
    assert sum(counts[k] for k in ("native_failed", "native_timeout", "native_error")) == int(outcome != "passed")
    assert len(s.native) == 1 and not s.host
    finish = _source_function(ROOT / "tests/conftest.py", "pytest_sessionfinish", {"os": os})
    session = SimpleNamespace(config=SimpleNamespace(), exitstatus=0)
    finish(session, 0)
    assert session.exitstatus == 0  # Expected negative outcomes are not hidden gaps.
