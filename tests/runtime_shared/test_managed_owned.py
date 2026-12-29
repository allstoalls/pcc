"""Explicit shared-managed selection; real collector graph proof needs owned archive.

This does not qualify Go/Java semantics, concurrency, Mac,
performance, or native pcc1. The C caller and pcc-Python adapter share the real
unchanged production allocator, root registry, slot walker and cycle collector.
"""
from pathlib import Path
import ast
import os
import platform
import re
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
TARGET = "x86_64-unknown-linux-gnu"


def test_managed_selection_defaults_off_without_imports_or_output(tmp_path):
    from pcc.runtime.shared_managed_build import managed_runtime_objects

    before = set(sys.modules)
    missing = tmp_path / "must-not-exist"
    assert managed_runtime_objects("missing", str(missing), "invalid") == []
    assert set(sys.modules) == before
    assert not missing.exists()


@pytest.mark.parametrize("target", ["riscv64-unknown-linux-gnu", "i686-pc-windows-msvc"])
def test_managed_selection_rejects_other_targets_before_build(tmp_path, target):
    from pcc.runtime.shared_managed_build import managed_runtime_objects

    out = tmp_path / "not-created"
    with pytest.raises(ValueError, match="no shared managed runtime for "):
        managed_runtime_objects("missing", str(out), target, enabled=True)
    assert not out.exists()


def test_managed_module_is_not_in_default_runtime_inventory():
    from pcc.frontends.python.owned_runtime_build import runtime_modules

    assert "py_shared_managed" not in runtime_modules(str(ROOT / "pcc/runtime"), TARGET)
    # The only selected sources are in the additive, explicit helper. No
    # Python/default runtime import is created by the optional module itself.
    module = ROOT / "pcc/runtime/py/py_shared_managed.py"
    tree = ast.parse(module.read_text())
    names = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    assert {"pcc_rt_managed_alloc", "pcc_rt_managed_collect", "pcc_rt_managed_ref_store"} <= names


def _transitive_direct_callees(bodies, entry):
    """Follow emitted direct calls, including owned outlined slow helpers."""
    visited, callees, pending = set(), set(), [entry]
    while pending:
        name = pending.pop()
        if name in visited:
            continue
        visited.add(name)
        for target in re.findall(r"^\s*(?:%[\w.$]+ = )?(?:tail |musttail |notail )?call [^\n@]*@([\w.$]+)\(",
                                 bodies[name], re.M):
            callees.add(target)
            if target in bodies:
                pending.append(target)
    return callees


def test_managed_direct_call_closure_does_not_credit_unreachable_helpers():
    bodies = {
        "entry": "  %r = call i32 () @entry.slow.0()",
        "entry.slow.0": "  call void () @actual()",
        "unrelated": "  call void () @not_owner()",
    }
    assert _transitive_direct_callees(bodies, "entry") == {"entry.slow.0", "actual"}
    bodies["entry"] = "  ret i32 0"
    assert _transitive_direct_callees(bodies, "entry") == set()


def test_managed_optional_object_has_exact_abi_and_no_boxed_adapter_arithmetic(tmp_path, monkeypatch):
    from pcc.runtime.shared_managed_build import managed_runtime_objects

    def forbidden(*args, **kwargs):
        raise AssertionError("optional object compilation spawned an external owner")
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    # The reservation blocks whole runtime builds; this one module is the test's subject.
    monkeypatch.setattr("pcc.driver.native_provisioning.require_native_provisioning_allowed", lambda: None)
    objects = managed_runtime_objects(str(ROOT / "pcc/runtime"), str(tmp_path), TARGET, enabled=True)
    assert objects == [str(tmp_path / "py_shared_managed.o")]
    assert Path(objects[0]).read_bytes().startswith(b"\x7fELF")
    ir = (tmp_path / "py_shared_managed.ll").read_text()
    bodies = dict(re.findall(r"^define[^\n]*@([^ (]+)\([^\n]*\)[^\n]*\{\n(.*?)^}", ir, re.M | re.S))
    for name, signature in {
        "pcc_rt_managed_alloc": ("ptr", "i64", "ptr"),
        "pcc_rt_managed_clone": ("ptr", "ptr"),
        "pcc_rt_managed_ref_store": ("ptr", "i64", "ptr"),
        "pcc_rt_managed_ref_load": ("ptr", "i64", "ptr"),
        "pcc_rt_managed_identity_equal": ("ptr", "ptr"),
    }.items():
        match = re.search(r"define(?:\s+external)?\s+i32\s+@" + name + r"\(([^)]*)\)", ir)
        assert match, name
        assert tuple(arg.strip().split()[0] for arg in match[1].split(",")) == signature
    for name, body in bodies.items():
        if name.startswith("pcc_rt_managed_"):
            assert "@py_int_" not in body, name
            assert "@py_obj_" not in body, name
            assert "@_pcc_py_module_top_" not in body, name
    assert {"pcc_gc_alloc", "py_gc_track"} <= _transitive_direct_callees(bodies, "pcc_rt_managed_alloc")
    assert "pcc_gc_store_ptr" in _transitive_direct_callees(bodies, "pcc_rt_managed_ref_store")
    assert "py_gc_collect" in _transitive_direct_callees(bodies, "pcc_rt_managed_collect")


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and sys.platform == "linux" and platform.machine() == "x86_64")
def test_shared_managed_real_gc0_graph_and_rejection(tmp_path, monkeypatch):
    _run_managed_fixture(tmp_path, monkeypatch, "managed_graph.c")


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and sys.platform == "linux" and platform.machine() == "x86_64")
def test_shared_scalar_slice_owner_survives_producer_and_collection(tmp_path, monkeypatch):
    _run_managed_fixture(tmp_path, monkeypatch, "scalar_slice_owner.c")


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and sys.platform == "linux" and platform.machine() == "x86_64")
def test_go_scalar_slice_descriptor_calls_the_real_opt_in_allocator(tmp_path, monkeypatch):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.go.scalar_slice_runtime import ScalarSliceRuntime
    from pcc.ir.compat import ir

    module = ir.Module()
    module.triple = TARGET
    pointer = ir.IntType(8).as_pointer()
    i64 = ir.IntType(64)
    fn = ir.Function(module, ir.FunctionType(ir.IntType(32), [i64, pointer.as_pointer()]),
                     "scalar_slice_alloc_words")
    builder = ir.IRBuilder(fn.append_basic_block("entry"))
    runtime = ScalarSliceRuntime(module)
    builder.ret(runtime.allocate(builder, "uintptr", *fn.args))
    adapter = tmp_path / "go_scalar_slice.o"
    adapter.write_bytes(emit_owned_object(str(module), TARGET))
    _run_managed_fixture(tmp_path, monkeypatch, "scalar_slice_owner.c",
                         extra_object=adapter, cpp_args=["-DPCC_TEST_GO_SCALAR_ADAPTER"])


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: (
    bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and bool(os.environ.get("PCC_GO_REFERENCE"))
    and bool(os.environ.get("PCC_GO_REFERENCE_CACHE"))
    and sys.platform == "linux" and platform.machine() == "x86_64"
))
@pytest.mark.xdist_group(name="go-reference")
def test_go_scalar_first_append_returns_a_live_owner_and_matches_go(tmp_path, monkeypatch):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.go.scalar_slice_runtime import compile_scalar_first_append_entry
    from tests.go.owned_execution import Execution, compile_reference, run

    fixture_dir = ROOT / "tests/go/fixtures"
    producer = fixture_dir / "managed_slice_first_producer.go"
    original = (producer.name, producer.read_text())
    module, symbol = compile_scalar_first_append_entry((original,), function_name="first",
                                                      target_triple=TARGET)
    adapter = tmp_path / "go_first_append.o"
    adapter.write_bytes(emit_owned_object(str(module), TARGET))
    expected = b"".join(x.to_bytes(8, "little") for x in (0, 1 << 63, (1 << 64) - 1))
    observed = _run_managed_fixture(tmp_path, monkeypatch, "scalar_slice_first_append.c",
                                    extra_object=adapter, expected_gc0_stdout=expected,
                                    cpp_args=["-Dscalar_slice_first_append=" + symbol])
    source = fixture_dir / "managed_slice_first_append.go"
    reference = compile_reference((original, (source.name, source.read_text())),
                                  tmp_path / "reference", compiler=os.environ["PCC_GO_REFERENCE"],
                                  cache=os.environ["PCC_GO_REFERENCE_CACHE"])
    for original_source in (source, producer):
        assert (reference.parent / original_source.name).read_bytes() == original_source.read_bytes()
    assert run(reference) == Execution(0, observed, b"")


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: (
    bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and bool(os.environ.get("PCC_GO_REFERENCE"))
    and bool(os.environ.get("PCC_GO_REFERENCE_CACHE"))
    and sys.platform == "linux" and platform.machine() == "x86_64"
))
@pytest.mark.xdist_group(name="go-reference")
def test_go_scalar_full_growth_preserves_both_owners_and_matches_go(tmp_path, monkeypatch):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.go.scalar_slice_runtime import ScalarSliceRuntime
    from pcc.ir.compat import ir
    from tests.go.owned_execution import Execution, compile_reference, run

    module = ir.Module()
    module.triple = TARGET
    runtime = ScalarSliceRuntime(module)
    pointer = ir.IntType(8).as_pointer()
    i64 = ir.IntType(64)
    seed = ir.Function(module, ir.FunctionType(ir.IntType(32), [i64, pointer.as_pointer()]),
                       "scalar_slice_seed")
    builder = ir.IRBuilder(seed.append_basic_block("entry"))
    builder.ret(runtime.allocate(builder, "uintptr", *seed.args))
    append = runtime.full_append_function("uintptr")
    grow = ir.Function(module, append.function_type, "scalar_slice_grow")
    builder = ir.IRBuilder(grow.append_basic_block("entry"))
    builder.ret(builder.call(append, list(grow.args)))
    adapter = tmp_path / "go_full_append.o"
    adapter.write_bytes(emit_owned_object(str(module), TARGET))
    expected = b"".join(x.to_bytes(8, "little") for x in (3, 11, 7, 5, (1 << 64) - 1))
    observed = _run_managed_fixture(tmp_path, monkeypatch, "scalar_slice_grow.c",
                                    extra_object=adapter, expected_gc0_stdout=expected)
    original = ROOT / "tests/go/fixtures/managed_slice_growth.go"
    reference = compile_reference(((original.name, original.read_text()),), tmp_path / "reference",
                                  compiler=os.environ["PCC_GO_REFERENCE"],
                                  cache=os.environ["PCC_GO_REFERENCE_CACHE"])
    assert (reference.parent / original.name).read_bytes() == original.read_bytes()
    assert run(reference) == Execution(0, observed, b"")


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: (
    bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and bool(os.environ.get("PCC_GO_REFERENCE"))
    and bool(os.environ.get("PCC_GO_REFERENCE_CACHE"))
    and sys.platform == "linux" and platform.machine() == "x86_64"
))
@pytest.mark.xdist_group(name="go-reference")
def test_go_scalar_within_capacity_aliases_share_writes_and_match_go(tmp_path, monkeypatch):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.go.scalar_slice_runtime import ScalarSliceRuntime
    from pcc.ir.compat import ir
    from tests.go.owned_execution import Execution, compile_reference, run

    module = ir.Module()
    module.triple = TARGET
    runtime = ScalarSliceRuntime(module)
    pointer = ir.IntType(8).as_pointer()
    i64 = ir.IntType(64)
    seed = ir.Function(module, ir.FunctionType(ir.IntType(32), [i64, pointer.as_pointer()]),
                       "scalar_slice_seed")
    builder = ir.IRBuilder(seed.append_basic_block("entry"))
    builder.ret(runtime.allocate(builder, "uintptr", *seed.args))
    append = runtime.in_capacity_append_function("uintptr")
    write = ir.Function(module, append.function_type, "scalar_slice_append_within")
    builder = ir.IRBuilder(write.append_basic_block("entry"))
    builder.ret(builder.call(append, list(write.args)))
    adapter = tmp_path / "go_append_within.o"
    adapter.write_bytes(emit_owned_object(str(module), TARGET))
    expected = b"".join(x.to_bytes(8, "little") for x in (3, 5, (1 << 64) - 1, 0, 11))
    observed = _run_managed_fixture(tmp_path, monkeypatch, "scalar_slice_append_within.c",
                                    extra_object=adapter, expected_gc0_stdout=expected)
    original = ROOT / "tests/go/fixtures/managed_slice_within.go"
    reference = compile_reference(((original.name, original.read_text()),), tmp_path / "reference",
                                  compiler=os.environ["PCC_GO_REFERENCE"],
                                  cache=os.environ["PCC_GO_REFERENCE_CACHE"])
    assert (reference.parent / original.name).read_bytes() == original.read_bytes()
    assert run(reference) == Execution(0, observed, b"")


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: (
    bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and bool(os.environ.get("PCC_GO_REFERENCE"))
    and bool(os.environ.get("PCC_GO_REFERENCE_CACHE"))
    and sys.platform == "linux" and platform.machine() == "x86_64"
))
@pytest.mark.xdist_group(name="go-reference")
def test_go_scalar_loop_state_transitions_are_failure_atomic_and_match_go(tmp_path, monkeypatch):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.go.scalar_slice_runtime import ScalarSliceRuntime
    from pcc.ir.compat import ir
    from tests.go.owned_execution import Execution, compile_reference, run

    module = ir.Module()
    module.triple = TARGET
    runtime = ScalarSliceRuntime(module)
    pointer = ir.IntType(8).as_pointer()
    i64 = ir.IntType(64)
    seed = ir.Function(module, ir.FunctionType(ir.IntType(32), [i64, pointer.as_pointer()]),
                       "scalar_slice_seed")
    builder = ir.IRBuilder(seed.append_basic_block("entry"))
    builder.ret(runtime.allocate(builder, "uintptr", *seed.args))
    append = runtime.append_owned_state_function("uintptr")
    write = ir.Function(module, append.function_type, "scalar_slice_append_state")
    builder = ir.IRBuilder(write.append_basic_block("entry"))
    builder.ret(builder.call(append, list(write.args)))
    adapter = tmp_path / "go_append_state.o"
    adapter.write_bytes(emit_owned_object(str(module), TARGET))
    expected = b"".join(x.to_bytes(8, "little") for x in ((1 << 63) | i for i in range(9)))
    observed = _run_managed_fixture(tmp_path, monkeypatch, "scalar_slice_append_state.c",
                                    extra_object=adapter, expected_gc0_stdout=expected)
    original = ROOT / "tests/go/fixtures/managed_slice_append_state.go"
    reference = compile_reference(((original.name, original.read_text()),), tmp_path / "reference",
                                  compiler=os.environ["PCC_GO_REFERENCE"],
                                  cache=os.environ["PCC_GO_REFERENCE_CACHE"])
    assert (reference.parent / original.name).read_bytes() == original.read_bytes()
    assert run(reference) == Execution(0, observed, b"")


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: (
    bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and bool(os.environ.get("PCC_GO_REFERENCE"))
    and bool(os.environ.get("PCC_GO_REFERENCE_CACHE"))
    and sys.platform == "linux" and platform.machine() == "x86_64"
))
@pytest.mark.xdist_group(name="go-reference")
def test_identical_go_slice_building_loop_executes_with_owned_result(tmp_path, monkeypatch):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.go.scalar_slice_runtime import compile_scalar_append_loop_entry
    from tests.go.owned_execution import Execution, compile_reference, run

    fixtures = ROOT / "tests/go/fixtures"
    producer = fixtures / "managed_slice_loop_producer.go"
    observer = fixtures / "managed_slice_loop_observer.go"
    source = (producer.name, producer.read_text())
    module, symbol = compile_scalar_append_loop_entry((source,), function_name="build",
                                                     target_triple=TARGET)
    adapter = tmp_path / "go_slice_loop.o"
    adapter.write_bytes(emit_owned_object(str(module), TARGET))
    expected = b"".join(word.to_bytes(8, "little") for n in (0, 1, 10) for word in (n, *range(n)))
    observed = _run_managed_fixture(tmp_path, monkeypatch, "scalar_slice_source_loop.c",
                                    extra_object=adapter, expected_gc0_stdout=expected,
                                    cpp_args=["-Dscalar_slice_source_loop=" + symbol])
    originals = (source, (observer.name, observer.read_text()))
    reference = compile_reference(originals, tmp_path / "reference",
                                  compiler=os.environ["PCC_GO_REFERENCE"],
                                  cache=os.environ["PCC_GO_REFERENCE_CACHE"])
    for original in (producer, observer):
        assert (reference.parent / original.name).read_bytes() == original.read_bytes()
    assert run(reference) == Execution(0, observed, b"")


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: (
    bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and bool(os.environ.get("PCC_GO_REFERENCE"))
    and bool(os.environ.get("PCC_GO_REFERENCE_CACHE"))
    and sys.platform == "linux" and platform.machine() == "x86_64"
))
@pytest.mark.xdist_group(name="go-reference")
def test_go_copied_stack_bytes_survive_frame_and_match_raw_reference(tmp_path, monkeypatch):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.go.scalar_slice_runtime import ScalarSliceRuntime
    from pcc.ir.compat import ir
    from tests.go.owned_execution import Execution, compile_reference, run

    module = ir.Module()
    module.triple = TARGET
    copy = ScalarSliceRuntime(module).copy_stack_bytes_function(48)
    fn = ir.Function(module, copy.function_type, "copy_string_bytes")
    builder = ir.IRBuilder(fn.append_basic_block("entry"))
    builder.ret(builder.call(copy, list(fn.args)))
    adapter = tmp_path / "go_copy_string_bytes.o"
    adapter.write_bytes(emit_owned_object(str(module), TARGET))
    observed = _run_managed_fixture(tmp_path, monkeypatch, "owned_string_byte_copy.c",
                                    extra_object=adapter, expected_gc0_stdout=b"A\x00\xff\xc3\xa9Z")
    original = ROOT / "tests/go/fixtures/managed_string_byte_copy.go"
    reference = compile_reference(((original.name, original.read_text()),), tmp_path / "reference",
                                  compiler=os.environ["PCC_GO_REFERENCE"],
                                  cache=os.environ["PCC_GO_REFERENCE_CACHE"])
    assert (reference.parent / original.name).read_bytes() == original.read_bytes()
    assert run(reference) == Execution(0, observed, b"")


def _selected_managed_object(selected, destination):
    from hashlib import sha256
    from scripts.ci_validation_java_managed import OBJECT, object_identity

    selected = Path(selected)
    if selected.name != OBJECT or selected.is_symlink() or selected.parent.is_symlink():
        raise ValueError("expected a regular selected managed companion")
    selected = selected.resolve(strict=True)
    identity = object_identity(ROOT, selected.parent)
    payload = selected.read_bytes()
    if sha256(payload).hexdigest() != identity["sha256"]:
        raise ValueError("selected managed companion changed after verification")
    destination.mkdir()
    target = destination / OBJECT
    with target.open("xb") as out:
        out.write(payload)
    if sha256(target.read_bytes()).hexdigest() != identity["sha256"]:
        raise ValueError("managed companion copy differs from verified input")
    return target, identity


def test_managed_selected_companion_rejects_missing_input(tmp_path):
    destination = tmp_path / "optional"
    with pytest.raises(FileNotFoundError):
        _selected_managed_object(tmp_path / "py_shared_managed.o", destination)
    assert not destination.exists()


def _run_managed_fixture(tmp_path, monkeypatch, fixture_name, *, extra_object=None, cpp_args=(),
                         expected_gc0_stdout=b""):
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from pcc.runtime.shared_managed_build import managed_runtime_objects
    from tests.owned_runtime_c_fixture import admitted_runtime

    archive = admitted_runtime()
    fixture = Path(__file__).with_name("fixtures") / fixture_name
    binary = tmp_path / fixture.stem
    with monkeypatch.context() as patch:
        def forbidden(*args, **kwargs):
            raise AssertionError("managed compile/link attempted external ownership")
        patch.setattr(subprocess, "Popen", forbidden)
        admission_error = os.environ.get("PCC_CI_SHARED_MANAGED_INPUT_ERROR")
        if admission_error:
            pytest.fail("shared managed companion admission failed: " + admission_error)
        selected = os.environ.get("PCC_SHARED_MANAGED_OBJECT")
        if selected is None:
            objects = managed_runtime_objects(str(ROOT / "pcc/runtime"), str(tmp_path / "optional"), TARGET, enabled=True)
        else:
            companion, companion_identity = _selected_managed_object(selected, tmp_path / "optional")
            objects = [str(companion)]
        evaluator = CEvaluator(backend="self", target_triple=TARGET)
        units = evaluator.compile_translation_units(
            [TranslationUnit(fixture.name, str(fixture), fixture.read_text())],
            use_system_cpp=False, use_compile_cache=False, cpp_args=list(cpp_args),
            include_dirs=[str(ROOT / "pcc/runtime/include"), str(ROOT / "utils/fake_libc_include")],
        )
        if extra_object is not None:
            objects.append(str(extra_object))
        evaluator.emit_executable(units, str(binary), link_args=[*objects, str(archive)])
        if selected is not None:
            from scripts.ci_validation_java_managed import object_identity
            from hashlib import sha256
            assert object_identity(ROOT, Path(selected).resolve(strict=True).parent) == companion_identity
            assert sha256(companion.read_bytes()).hexdigest() == companion_identity["sha256"]
    def limit_native_address_space():
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (64 * 1024 * 1024, 64 * 1024 * 1024))

    for collector in (0,):
        # GC1-4 are *rejection tests*, never collection qualification.
        result = subprocess.run([str(binary)], env={**os.environ, "PCC_GC_BACKEND": str(collector)},
                                capture_output=True, timeout=10, preexec_fn=limit_native_address_space)
        (tmp_path / f"gc{collector}.stdout").write_bytes(result.stdout)
        (tmp_path / f"gc{collector}.stderr").write_bytes(result.stderr)
        expected_stdout = expected_gc0_stdout if collector == 0 else b""
        assert (result.returncode, result.stdout, result.stderr) == (0, expected_stdout, b""), collector
    return (tmp_path / "gc0.stdout").read_bytes()


def _run_bounded_byte_source_native(tmp_path, monkeypatch):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.go.scalar_slice_runtime import compile_bounded_byte_string_entry
    from tests.go.test_managed_contracts import _bounded_byte_source
    source = _bounded_byte_source()
    module, symbol = compile_bounded_byte_string_entry((source,), function_name="produce",
        local="data", target_triple=TARGET)
    adapter = tmp_path / "go-bounded-source.o"
    adapter.write_bytes(emit_owned_object(str(module), TARGET))
    observed = _run_managed_fixture(tmp_path, monkeypatch, "go_bounded_byte_source.c",
        extra_object=adapter, expected_gc0_stdout=b"A\x00\xff\xc3\xa9ZXM",
        cpp_args=["-Dbounded_byte_source=" + symbol])
    return source, observed


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE"))
                      and sys.platform == "linux" and platform.machine() == "x86_64")
def test_go_actual_bounded_byte_source_native_owns_escaped_string(tmp_path, monkeypatch):
    _run_bounded_byte_source_native(tmp_path, monkeypatch)


@pytest.mark.integration
@pytest.mark.xdist_group(name="go-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE"))
                      and bool(os.environ.get("PCC_GO_REFERENCE"))
                      and bool(os.environ.get("PCC_GO_REFERENCE_CACHE"))
                      and sys.platform == "linux" and platform.machine() == "x86_64")
def test_go_actual_bounded_byte_source_matches_independent_go(tmp_path, monkeypatch):
    from tests.go.owned_execution import Execution, compile_reference, run
    source, observed = _run_bounded_byte_source_native(tmp_path, monkeypatch)
    observer = ("observer.go", 'package main; import ("os";"runtime");'
                'func main(){s:=produce(0xc3ff0041,0x4d585aa9);runtime.GC();'
                'if _,e:=os.Stdout.Write([]byte(s));e!=nil{panic(e)}}')
    reference = compile_reference((source, observer), tmp_path / "reference",
        compiler=os.environ["PCC_GO_REFERENCE"], cache=os.environ["PCC_GO_REFERENCE_CACHE"])
    assert (reference.parent / source[0]).read_bytes() == source[1].encode()
    assert run(reference) == Execution(0, observed, b"")


def test_marker_companion_failure_is_not_provisioned_or_gated_out(tmp_path, monkeypatch):
    # Test the worker boundary with inert archive identity; no native claim.
    from tests import owned_runtime_c_fixture
    from pcc.runtime import shared_managed_build

    monkeypatch.setattr(owned_runtime_c_fixture, "admitted_runtime", lambda: tmp_path / "archive")
    monkeypatch.setattr(shared_managed_build, "managed_runtime_objects",
                        lambda *a, **kw: pytest.fail("unexpected provisioning"))
    monkeypatch.setenv("PCC_CI_SHARED_MANAGED_INPUT_ERROR", "ValueError: wrong run attempt")
    with pytest.raises(pytest.fail.Exception, match="shared managed companion admission failed: ValueError: wrong run attempt"):
        _run_managed_fixture(tmp_path, monkeypatch, "managed_graph.c")
    assert not (tmp_path / "optional").exists()
