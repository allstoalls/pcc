"""Same original C++ cases, distinct cross/owned-native/reference evidence.

Host Python owns PCC compilation here; this is not a native pcc1 gate. No
platform is silently skipped, and reference compiler disagreements stay FAIL.
"""

import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import time

import pytest

from scripts.file_lock import exclusive_file_lock
from tests.cpp.owned_execution import (
    Execution,
    assert_exact,
    compile_reference_cpp,
    run_executable,
    write_host_executable,
)
from tests.cpp.platform_execution import (
    DARWIN_TARGET,
    LINUX_ARM_TARGET,
    LINUX_TARGET,
    TARGETS,
    compile_native_cpp,
    compile_target_objects,
    darwin_observer_object,
    linux_arm_executable,
    native_target,
)
from tests.cpp.test_cpp_class_semantics import CLASS_CASES
from tests.cpp.test_cpp_aggregate_initialization import AGGREGATE_CASES
from tests.cpp.test_cpp_inline_constructors import INLINE_PROGRAMS
from tests.cpp.test_cpp_inline_methods import SINGLE_PROGRAMS as INLINE_METHOD_PROGRAMS
from tests.cpp.test_cpp_anonymous_class_enums import SINGLE_PROGRAMS as ANONYMOUS_ENUM_PROGRAMS
from tests.cpp.test_cpp_pointer_additive import CASES as POINTER_OFFSET_PROGRAMS
from tests.cpp.test_cpp_default_arguments import CASES as DEFAULT_ARGUMENT_PROGRAMS
from tests.cpp.test_cpp_lvalue_references import CASES as LVALUE_REFERENCE_PROGRAMS
from tests.cpp.test_cpp_const_casts import CASES as CONST_CAST_PROGRAMS
from tests.cpp.test_cpp_class_templates import CASES as CLASS_TEMPLATE_PROGRAMS
from tests.cpp.test_cpp_class_template_members import CASES as CLASS_TEMPLATE_MEMBER_PROGRAMS
from tests.cpp.test_cpp_object_addresses import CASES as OBJECT_ADDRESS_PROGRAMS
from tests.cpp.test_cpp_source_newlines import PROGRAMS as SOURCE_NEWLINE_PROGRAMS
from tests.cpp.test_cpp_class_size_queries import SINGLE_PROGRAMS as CLASS_SIZE_PROGRAMS


CLASS_TEMPLATE_MEMBER_CASES = tuple(
    ('class-template-member-' + name, dict(CLASS_TEMPLATE_MEMBER_PROGRAMS)[name], 42)
    for name in ('aggregate-getter', 'constructor-later-member',
                 'const-overload', 'recursive-body')
)


CASES = tuple(
    (kind + "-" + name, source, value)
    for kind, cases in (("class", CLASS_CASES), ("aggregate", AGGREGATE_CASES))
    for name, source, value in cases
) + (
    ("observer-negative-int", "int cpp_test_entry(){return -1234567;}", -1234567),
    ("observer-high-bytes", "int cpp_test_entry(){return 16909060;}", 16909060),
)


# Exact existing single-TU originals, reused by the unchanged Linux/macOS
# workflow's cross-object, native and explicit-reference entrypoints. No
# flattening of multi-TU tests and no additional platform availability claims.
FRONTEND_CASES = (
    ("inline-c1-complete-class-value", dict(INLINE_PROGRAMS)["complete-class-value"], 42),
    ("inline-method-later-field", dict(INLINE_METHOD_PROGRAMS)["later-field"], 42),
    ("inline-static-receiver-order", dict(INLINE_METHOD_PROGRAMS)["static-receiver-before-argument"], 42),
    ("private-anonymous-later-member", dict(ANONYMOUS_ENUM_PROGRAMS)["private-later-member"], 42),
    ("pointer-offset-formal-row-stride", dict(POINTER_OFFSET_PROGRAMS)["formal-row-stride"], 42),
)
CASES += FRONTEND_CASES + CLASS_TEMPLATE_MEMBER_CASES
CASES += tuple(
    ('object-address-' + name, dict(OBJECT_ADDRESS_PROGRAMS)[name], 42)
    for name in ('receiver-before-argument-once', 'array-index-receiver-once',
                 'nested-subobject-receiver', 'pattern-dot-through-dereference')
)

# Reuse exact single-TU originals on both platform runners. The Linux-only
# multi-TU/default-argument helper remains selected by the Linux whole suite.
DEFAULT_ARGUMENT_CASES = tuple(
    ('default-' + name, dict(DEFAULT_ARGUMENT_PROGRAMS)[name], 42)
    for name in (
        'declaration-bound-call-time-value',
        'omitted-evaluated-once-per-call',
        'class-complete-private-later-enum',
        'receiver-before-default',
    )
)
CASES += DEFAULT_ARGUMENT_CASES

# Exact direct-reference originals also use the native platform ABI lane.
LVALUE_REFERENCE_CASES = tuple(
    ('reference-' + name, dict(LVALUE_REFERENCE_PROGRAMS)[name], 42)
    for name in ('parameter-alias-write', 'effectful-address-once',
                 'mutable-reference-overload', 'top-level-const-pointer-reference')
)
CASES += LVALUE_REFERENCE_CASES

CONST_CAST_CASES = tuple(
    ('const-cast-' + name, dict(CONST_CAST_PROGRAMS)[name], 42)
    for name in ('original-interned-body', 'pointer-to-const-pointer-level',
                 'pointer-to-array-shape', 'typed-null-pointer')
)
CASES += CONST_CAST_CASES

CLASS_TEMPLATE_CASES = tuple(
    ('class-template-' + name, dict(CLASS_TEMPLATE_PROGRAMS)[name], 42)
    for name in ('namespace-qualified-aggregate', 'injected-pointer-to-self',
                 'mixed-parameter-identity', 'pointer-only-does-not-instantiate-void')
)
CASES += CLASS_TEMPLATE_CASES
CASES += SOURCE_NEWLINE_PROGRAMS
CASES += tuple(
    ('class-size-' + name, dict(CLASS_SIZE_PROGRAMS)[name], 42)
    for name in ('interior-tail-padding', 'nested-member-layout', 'empty-member-byte',
                 'dependent-type-and-no-dereference', 'dependent-increment-unevaluated')
)


def _forbidden_process(*args, **kwargs):
    raise AssertionError("owned C++ compilation launched an external process")


def _save_objects(directory, compiled):
    for index, (ir, obj) in enumerate(zip(compiled.ir, compiled.objects)):
        (directory / f"unit-{index}.ll").write_text(ir)
        (directory / f"unit-{index}.o").write_bytes(obj)


def _record_run(binary, directory, expected, owner, target):
    try:
        actual = run_executable(binary)
    except subprocess.TimeoutExpired as error:
        stdout, stderr = error.stdout or b"", error.stderr or b""
        (directory / "stdout.bin").write_bytes(stdout)
        (directory / "stderr.bin").write_bytes(stderr)
        (directory / "execution.json").write_text(json.dumps({
            "owner": owner, "target": target, "status": "TIMEOUT",
            "returncode": None, "timeout_s": error.timeout,
            "stdout_hex": stdout.hex(), "stderr_hex": stderr.hex(),
            "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
        }, indent=2))
        raise
    (directory / "stdout.bin").write_bytes(actual.stdout)
    (directory / "stderr.bin").write_bytes(actual.stderr)
    (directory / "execution.json").write_text(json.dumps({
        "owner": owner, "target": target, "status": "COMPLETE",
        "returncode": actual.returncode,
        "stdout_hex": actual.stdout.hex(), "stderr_hex": actual.stderr.hex(),
        "expected_returncode": expected.returncode,
        "expected_stdout_hex": expected.stdout.hex(),
        "expected_stderr_hex": expected.stderr.hex(),
        "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
    }, indent=2))
    assert_exact(actual, expected)


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("name,source,value", CASES, ids=[case[0] for case in CASES])
def test_cpp_platform_cross_objects(tmp_path, monkeypatch, target, name, source, value):
    """Check each target's object format before running any native cases."""
    units = ((name + ".cpp", source),)
    with monkeypatch.context() as guard:
        guard.setattr(subprocess, "Popen", _forbidden_process)
        compiled = compile_target_objects(units, target=target)
        assert compiled == compile_target_objects(units, target=target)
        if target == DARWIN_TARGET:
            from pcc.backend import macho_spec
            for obj in compiled.objects:
                parsed = macho_spec.parse_object(obj)
                assert parsed.header["cputype"] == 0x0100000C
                assert parsed.header["filetype"] == macho_spec.MH_OBJECT
            observer = darwin_observer_object(compiled.entry_symbol)
            symbols = {s["name"] for s in macho_spec.parse_object(observer).symbols()}
            assert {"_main", "_write", "_" + compiled.entry_symbol} <= symbols
            (tmp_path / "observer.o").write_bytes(observer)
        else:
            machine = {LINUX_TARGET: 62, LINUX_ARM_TARGET: 183}[target]
            for obj in compiled.objects:
                assert obj[:6] == b"\x7fELF\x02\x01"
                assert struct.unpack_from("<H", obj, 18)[0] == machine
    (tmp_path / "source.cpp").write_text(source)
    _save_objects(tmp_path, compiled)
    (tmp_path / "cross-object.json").write_text(json.dumps({
        "owner": "host-python/pcc-cpp/pcc-self", "target": target,
        "executed": False, "linked": False,
        "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
        "objects_sha256": [hashlib.sha256(obj).hexdigest() for obj in compiled.objects],
    }, indent=2))


@pytest.mark.integration
@pytest.mark.parametrize("name,source,value", CASES, ids=[case[0] for case in CASES])
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_cpp_platform_owned_native_execution(tmp_path, monkeypatch, name, source, value):
    target = native_target()  # Unsupported real hosts fail, never skip.
    with monkeypatch.context() as guard:
        guard.setattr(subprocess, "Popen", _forbidden_process)
        artifact = compile_native_cpp(((name + ".cpp", source),))
    if target == DARWIN_TARGET:
        from pcc.backend import macho_spec
        header = macho_spec.parse_object(artifact.executable).header
        assert header["cputype"] == 0x0100000C
        assert header["filetype"] == macho_spec.MH_EXECUTE
    else:
        assert artifact.executable[:6] == b"\x7fELF\x02\x01"
    (tmp_path / "source.cpp").write_text(source)
    _save_objects(tmp_path, artifact)
    binary = tmp_path / "owned"
    write_host_executable(artifact, binary)
    expected = Execution(value & 255, struct.pack("<i", value), b"")
    for attempt in (1, 2):
        output = tmp_path / f"run-{attempt}"
        output.mkdir()
        _record_run(binary, output, expected, artifact.owner, target)


def _platform_reference_admission_path(basetemp: Path, *, is_worker: bool) -> Path:
    # Local xdist places each worker's base under a common session root.
    # Admit a single external C++ compiler tree there; this is neither a
    # global host lock nor a reduction in the outer pytest worker count.
    session_root = basetemp.parent if is_worker else basetemp
    return session_root / ".pcc-cpp17-reference.lock"


@pytest.mark.integration
@pytest.mark.parametrize("name,source,value", CASES, ids=[case[0] for case in CASES])
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_cpp_platform_explicit_cpp17_reference(tmp_path, tmp_path_factory, request, name, source, value):
    target = native_target()
    requested = os.environ.get("PCC_CPP_ORACLE")
    assert requested, "set an explicit clang++/g++ reference owner"
    compiler = shutil.which(requested)
    assert compiler, "explicit C++17 reference compiler unavailable"
    receipt = {
        "owner": "external-cpp17-reference", "target": target,
        "compiler_invocation": compiler,
        "compiler_resolved": str(Path(compiler).resolve()),
        "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
        "options": ["-std=c++17", "-pedantic-errors", "-O0"],
    }
    lock_path = _platform_reference_admission_path(
        tmp_path_factory.getbasetemp(), is_worker=hasattr(request.config, "workerinput")
    )
    admission = {
        "scope": "pytest-session",
        "lock_path": str(lock_path),
        "wait_started_monotonic_ns": time.monotonic_ns(),
    }
    receipt["compiler_admission"] = admission
    # Clang's driver and its cc1 child together cross the tree RSS budget
    # when all six workers compile concurrently. Retain all original cases,
    # options and executions; serialize only the external compiler owner.
    with exclusive_file_lock(lock_path):
        admission["entered_monotonic_ns"] = time.monotonic_ns()
        try:
            receipt["compiler_sha256"] = hashlib.sha256(Path(compiler).read_bytes()).hexdigest()
            binary = compile_reference_cpp(((name + ".cpp", source),),
                                           tmp_path / "reference", compiler=compiler)
        except BaseException as error:
            receipt.update(status="FAIL", error=str(error))
            raise
        else:
            receipt["status"] = "COMPILED"
        finally:
            admission["completed_monotonic_ns"] = time.monotonic_ns()
            (tmp_path / "reference-compile.json").write_text(json.dumps(receipt, indent=2))
    expected = Execution(value & 255, struct.pack("<i", value), b"")
    for attempt in (1, 2):
        output = tmp_path / f"run-{attempt}"
        output.mkdir()
        _record_run(binary, output, expected, "external-cpp17-reference", target)


def test_cpp_platform_rejects_unknown_target_before_emission(monkeypatch):
    from pcc.backend import owned_object_emit
    monkeypatch.setattr(owned_object_emit, "emit_owned_object", _forbidden_process)
    with pytest.raises(ValueError, match=r"unsupported C\+\+ test target"):
        compile_target_objects((("entry.cpp", "int cpp_test_entry(){return 0;}"),),
                               target="unknown-unknown-unknown")


def test_cpp_platform_rejects_observer_symbol_injection():
    with pytest.raises(ValueError, match=r"invalid C\+\+ observer entry"):
        darwin_observer_object("entry\nret")
    with pytest.raises(ValueError, match=r"invalid C\+\+ observer entry"):
        linux_arm_executable((), "entry\nret", observe=True)


def test_cpp_platform_timeout_keeps_partial_observation(tmp_path, monkeypatch):
    """Reporting-only model; not a compiler or native execution substitute."""
    binary = tmp_path / "reporting-fixture"
    binary.write_bytes(b"not an executable")

    def timeout(_binary):
        raise subprocess.TimeoutExpired(["reporting-fixture"], 10,
                                        output=b"partial", stderr=b"diagnostic")

    monkeypatch.setitem(globals(), "run_executable", timeout)
    with pytest.raises(subprocess.TimeoutExpired):
        _record_run(binary, tmp_path, Execution(0, b"", b""),
                    "reporting-unit-model", "not-a-native-target")
    receipt = json.loads((tmp_path / "execution.json").read_text())
    assert receipt["status"] == "TIMEOUT" and receipt["returncode"] is None
    assert (tmp_path / "stdout.bin").read_bytes() == b"partial"
    assert (tmp_path / "stderr.bin").read_bytes() == b"diagnostic"
