"""Source checks and real emitted witnesses for ordinary OS/path providers.

The host runs pcc's posixpath and ntpath, which are CPython's files, and
compares them with its own. test_native_os_module.py compares the functions of
``os`` itself. The integration case requires a separately admitted
source-matched owned archive.
"""

from __future__ import annotations

import ast
import gc
import hashlib
import json
import ntpath
import os
from pathlib import Path
import posixpath
import sys

import pytest

from tests.python.owned_regression_support import (
    _record_execution,
    explicit_owned_runtime,
)
from tests.python.test_native_namespace_projection_behaviors import (
    _native_format,
    _observed_collectors,
)
from tests.python.process_timeout import run_process_group_timeout
from tests.host_stdlib_ports import load_path_module


ROOT = Path(__file__).resolve().parents[2]
PROVIDER = ROOT / "pcc/stdlib/os.py"
CONTROL = ROOT / "tests/fixtures/native/owned_os_path_provider.py"
EXPECTED = "OWNED_OS_PATH_PROVIDER_OK\n"


def test_reference_provider_witness(tmp_path):
    result = _record_execution(
        tmp_path, "reference", [sys.executable, "-B", str(CONTROL), str(tmp_path)],
        dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
             PYTHONWARNINGS="ignore::DeprecationWarning"),
    )
    assert (result["returncode"], result["stdout"], result["stderr"]) == (0, EXPECTED, "")


@pytest.mark.pcc_gate(probe=lambda: os.name == "posix")
def test_reference_removed_cwd_witness(tmp_path):
    working = tmp_path / "removed-cwd"
    working.mkdir()
    result = run_process_group_timeout(
        [sys.executable, "-B", str(CONTROL), "--cwd-error", str(working)],
        cwd=working, timeout=10, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, "OWNED_OS_CWD_ERROR_OK\n", "")
    assert not working.exists()


@pytest.mark.parametrize("oracle", (posixpath, ntpath), ids=("posix", "windows"))
def test_path_protocol_runs_once_and_preserves_failure(tmp_path, oracle):
    module = load_path_module(oracle.__name__)
    calls = []

    class PathValue:
        def __fspath__(self):
            calls.append("fspath")
            gc.collect()
            return str(tmp_path)

        def __str__(self):
            raise AssertionError("unexpected path stringification")

    assert module.abspath(PathValue()) == oracle.abspath(str(tmp_path))
    assert calls == ["fspath"]
    failure = LookupError("original path failure")

    class FailingPath:
        def __fspath__(self):
            raise failure

    with pytest.raises(LookupError) as captured:
        module.abspath(FailingPath())
    assert captured.value is failure


_JOINED = (
    ("a", "b", "c"), ("/tmp", "x"), ("a", "/b", "c"), ("base", ""), ("", "child"), ("a/", "b"),
    ("", ""), ("a", "", "c"), ("only",), ("C:", "child"), ("C:/base", "c:child"), ("C:/base", "D:child"),
    ("C:/base", "\\child"), ("C:/base", "/child"), ("\\\\host\\share", "leaf"),
    ("\\\\host\\share\\base", "\\child"),
)
_NORMALIZED = ("a/./b/../c", "/a/../../b", "//a//b", "///a", "", ".", "a/..", "C:/a/../..", "\\\\?\\C:\\a\\..", "a//b/")


@pytest.mark.parametrize("oracle", (posixpath, ntpath), ids=("posix", "windows"))
def test_join_and_normpath_match_lexical_oracle(oracle):
    module = load_path_module(oracle.__name__)
    for parts in _JOINED:
        assert module.join(*parts) == oracle.join(*parts), parts
        encoded = [part.encode() for part in parts]
        assert module.join(*encoded) == oracle.join(*encoded), parts
    for value in _NORMALIZED:
        assert module.normpath(value) == oracle.normpath(value), value
        assert module.splitroot(value) == oracle.splitroot(value), value
    with pytest.raises(TypeError):
        module.join()
    with pytest.raises(TypeError, match="Can't mix strings and bytes"):
        module.join("a", b"b")
    with pytest.raises(TypeError, match="not 'int'|not int"):
        module.join("a", 1)


def test_path_basics_join_uses_compiled_windows_provider(tmp_path):
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.pipeline_context import build_closed_world_context
    from pcc.frontends.python.type_infer import infer_module
    from tests.owned_ir_validation import verify_ir_text
    from tests.python.test_owned_path_basename import function_body
    import re

    # Use the actual CI corpus source and ordinary closed-world OS provider.
    paths = [str(ROOT / "tests/runtime_oracle/path_basics.py"), str(ROOT / "pcc/stdlib/ntpath.py"),
             str(PROVIDER), str(ROOT / "pcc/stdlib/sys.py")]
    names = ["path_basics", "ntpath", "os", "sys"]
    modules, exports, derived = build_closed_world_context(paths, names)
    emitted = {}
    for index in (0, 1):
        name = names[index]
        external = {key: value for key, value in exports.items() if key != name}
        module = infer_module(modules[index], external_exports=external, derived_class_map=derived)
        generator = L1CodeGen(module, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
        generator._target_triple = "x86_64-pc-windows-msvc"
        generator._prefer_native_callable_values = True
        generator._skip_program_main = True
        generator._sibling_module_inits = names
        generator._native_module_exports = external
        text = str(generator.generate())
        (tmp_path / (name + ".ll")).write_text(text)
        verify_ir_text(text)
        emitted[name] = text
    caller = function_body(emitted["path_basics"], "user_path_basics_main")
    wrapper = function_body(emitted["ntpath"], "user_ntpath_join")
    assert len(re.findall(r"call ptr[^\n]*@py_obj_load_method\([^\n]*@\.pyattr\.join,", caller)) == 2
    assert len(re.findall(r"%import\.method\.join\.invoke\.[^ ]+ = call i64[^\n]*@py_obj_call_(?:slots|value_roots|vector_borrowed_roots|loaded_method_owned_roots)\(", caller)) == 2
    assert "@py_os_path_join(" not in caller
    for body in (caller, wrapper):
        assert not re.search(r"call[^\n]*@py_cpy_", body)
        assert "strict.nolib.stub" not in body


def test_existing_download_abi_keeps_arguments_and_status(tmp_path):
    tree = ast.parse(PROVIDER.read_text(encoding="utf-8"))
    function = next(node for node in ast.walk(tree)
                    if isinstance(node, ast.FunctionDef) and node.name == "_pcc_http_download_to_file")
    seen = []
    namespace = {"_text_path": os.fspath, "_error_pending": lambda: False,
                 "_http_download": lambda url, path: seen.append((url, path)) or -7}
    exec(compile(ast.Module([function], []), str(PROVIDER), "exec"), namespace)
    target = tmp_path / "download"
    assert namespace["_pcc_http_download_to_file"]("https://example.invalid/test", target) == -7
    assert seen == [("https://example.invalid/test", str(target))]


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_owned_os_path_provider_native_five_gc(
    tmp_path, request, monkeypatch, explicit_owned_runtime,
    python_program_compiler, capfd,
):
    """Run the exact fixture with actual files and signals under every GC."""
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    binary = tmp_path / "owned-os-path-provider.out"
    receipt = {
        "status": "RUNNING",
        "compiler_fixture_parameter": request.node.callspec.params["python_program_compiler"],
        "compiler_mode": ("pcc1-routed" if python_program_compiler.__module__ == "tests.pcc1_route"
                          else request.node.callspec.params["python_program_compiler"]),
        "backend": "self", "libpython": "off",
        "source_sha256": hashlib.sha256(CONTROL.read_bytes()).hexdigest(),
        "provider_sha256": hashlib.sha256(PROVIDER.read_bytes()).hexdigest(),
        "runtime_archive": str(explicit_owned_runtime),
        "runtime_sha256": hashlib.sha256(explicit_owned_runtime.read_bytes()).hexdigest(),
        "executions": [],
    }
    record = tmp_path / "owned-os-path-provider.json"
    record.write_text(json.dumps(receipt, indent=2) + "\n")
    try:
        python_program_compiler(
            str(CONTROL), str(binary), backend="self",
            ir_scaffold_mode="on", runtime_archive=str(explicit_owned_runtime),
        )
    except Exception as error:
        receipt["status"] = "COMPILE_FAILED"
        receipt["error"] = type(error).__name__ + ": " + str(error)
        record.write_text(json.dumps(receipt, indent=2) + "\n")
        raise
    finally:
        captured = capfd.readouterr()
        (tmp_path / "compiler.stdout").write_text(captured.out)
        (tmp_path / "compiler.stderr").write_text(captured.err)
    receipt["binary_sha256"] = hashlib.sha256(binary.read_bytes()).hexdigest()
    receipt["binary_format"] = _native_format(binary)
    assert receipt["binary_format"] is not None, "Compiler output is not a native executable"
    for backend in (0,):
        root = tmp_path / ("gc" + str(backend))
        root.mkdir()
        log_path = root / "gc.jsonl"
        environment = dict(os.environ, PCC_GC_BACKEND=str(backend),
                           PCC_GC_REFCOUNT_PROVENANCE_PROBE="2", PATH="",
                           PCC_HOST_PYTHON="/nonexistent/host-python",
                           PCC_HOST_PCC="/nonexistent/host-pcc",
                           PCC_LOG="gc", PCC_LOG_FORMAT="json", PCC_LOG_FILE=str(log_path))
        result = _record_execution(
            root, "native", [str(binary), str(root)], environment,
        )
        observed = _observed_collectors(log_path)
        receipt["executions"].append({"gc_backend": backend, "observed_gc": observed,
                                      "gc_log_sha256": hashlib.sha256(log_path.read_bytes()).hexdigest(),
                                      **result})
        passed = (result["returncode"], result["stdout"], result["stderr"]) == (0, EXPECTED, "")
        passed = passed and observed == [backend]
        if not passed:
            receipt["status"] = "NATIVE_EXECUTION_FAILED"
        record.write_text(json.dumps(receipt, indent=2) + "\n")
        assert passed, (backend, result)
        if os.name == "posix":
            working = root / "removed-cwd"
            working.mkdir()
            error_log = root / "gc-cwd-error.jsonl"
            error_environment = dict(environment, PCC_LOG_FILE=str(error_log))
            command = [str(binary), "--cwd-error", str(working)]
            outcome = run_process_group_timeout(command, cwd=working, timeout=120,
                                                env=error_environment)
            row = {"gc_backend": backend, "scenario": "removed-cwd", "command": command,
                   "returncode": outcome.returncode, "stdout": outcome.stdout,
                   "stderr": outcome.stderr, "observed_gc": _observed_collectors(error_log),
                   "gc_log_sha256": hashlib.sha256(error_log.read_bytes()).hexdigest()}
            receipt["executions"].append(row)
            error_passed = (outcome.returncode, outcome.stdout, outcome.stderr) == (
                0, "OWNED_OS_CWD_ERROR_OK\n", "",
            ) and row["observed_gc"] == [backend]
            if not error_passed:
                receipt["status"] = "NATIVE_EXECUTION_FAILED"
            record.write_text(json.dumps(receipt, indent=2) + "\n")
            assert error_passed, row
    receipt["status"] = "PASS"
    record.write_text(json.dumps(receipt, indent=2) + "\n")
