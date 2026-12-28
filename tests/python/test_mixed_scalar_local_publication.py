"""Planned object locals own their scalar boxing result on every binding path."""
from __future__ import annotations

import re

import pytest

from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module
from tests.python.owned_regression_support import (
    assert_owned_program,
    explicit_owned_runtime,
)


_BODY = '''\
class Boxed:
    def __init__(self, value):
        self.value = value

class Calculator:
    def evaluate(self, left, right, as_float):
        def numeric(value):
            if isinstance(value, Boxed):
                return value.value
            return value
        if as_float:
            lhs = float(numeric(left))
            rhs = float(numeric(right))
            return lhs + rhs
        lhs = Boxed(numeric(left))
        rhs = Boxed(numeric(right))
        return lhs.value + rhs.value

    def replace(self, borrowed, value):
        item = borrowed
        item = float(value)
        if value == 0:
            item = Boxed(9)
            return item.value
        return item + 0.5
'''


class PublicationProbe(L1CodeGen):
    def _slot_call_name_source(self, expr):
        if expr.ident in self._planned_object_local_names:
            slot, ir_ty, _ty = self.env[expr.ident]
            if expr.ident in ('lhs', 'rhs', 'item'):
                assert expr.ident in self._owned_local_names
                assert self._owned_local_flag_for(expr.ident, slot) is not None
                assert any(entry[1] is slot for entry in
                           self._fn_gc_root_slot_registry[self.current_function.name])
        return super()._slot_call_name_source(expr)


@pytest.mark.parametrize("count", (4, 16, 64))
def test_function_and_method_share_one_binding_inventory_per_emission(monkeypatch, count):
    from pcc.frontends.python.codegen import builtin_exceptions, exact_int_lowering

    writes = "".join(f"    item_{i} = arg\n" for i in range(count))
    source = (
        "def exercise(arg):\n" + writes + "    return item_0\n"
        "class Sample:\n"
        "    def compute(self, arg):\n" +
        "".join("    " + line for line in writes.splitlines(True)) +
        "        return item_0\n"
    )
    module = infer_module(parse_and_lift(source, "bindings.py", "bindings"))
    original = exact_int_lowering.function_local_bindings
    counts = {}

    def observe(fd, expression_writes=None):
        counts[fd.name] = counts.get(fd.name, 0) + 1
        return original(fd, expression_writes)

    monkeypatch.setattr(exact_int_lowering, "function_local_bindings", observe)
    monkeypatch.setattr(builtin_exceptions, "function_local_bindings", observe)
    codegen = L1CodeGen(module, ir_scaffold_mode="on")
    codegen.generate(module)
    assert counts["exercise"] == counts["compute"] == 1


def test_binding_inventory_keeps_shadowed_enumerate_out_of_integer_plan():
    from types import SimpleNamespace
    from pcc.frontends.python.codegen.exact_int_lowering import collect_function_bindings
    from pcc.frontends.python.py_ast import IntType

    source = "def scan(values):\n    for i, item in enumerate(values):\n        pass\n"
    fd = parse_and_lift(source, "bindings.py", "bindings").body[0]
    host = SimpleNamespace(_module_bound_builtin_names=frozenset())
    names, bindings, first_write = collect_function_bindings(host, fd)
    assert names == ("values", "i", "item")
    assert first_write == 1 and bindings[0][0] == "values"
    assert isinstance(bindings[first_write][1], IntType)
    host._module_bound_builtin_names = frozenset({"enumerate"})
    _, shadowed, start = collect_function_bindings(host, fd)
    assert shadowed[start][1] is fd.body[0].target.elems[0].ty
    assert not isinstance(shadowed[start][1], IntType)


@pytest.mark.parametrize('module_name', ('scalar_locals', 'pcc.frontends.c.codegen.c_codegen'))
def test_class_method_mixed_scalars_publish_into_owning_roots(module_name):
    module = infer_module(parse_and_lift(_BODY, 'scalar_locals.py', module_name))
    codegen = PublicationProbe(module, ir_scaffold_mode='on')
    codegen._prefer_native_callable_values = True
    text = str(codegen.generate(module))
    calls = list(re.finditer(r'^  (%[^ ]+) = call [^\n]*@py_float_from_f64\([^\n]*\)\n', text, re.M))
    assert len(calls) >= 3
    for call in calls:
        following = text[call.end():].splitlines()[0].strip()
        assert following.startswith('store ptr ' + call.group(1) + ','), following
        # A name's new value, or the sum that is returned.
        assert '.scalar.box' in following or '.binary.result' in following, following
    assert text.count('.scalar.move') >= 3
    assert '@pcc_gc_root_move(' in text
    assert '@py_obj_add(' in text


PROGRAM = '''\
import gc
''' + _BODY + '''\
def main():
    calc = Calculator()
    for index in range(5):
        assert calc.evaluate(1.25, 2.5, True) == 3.75
        assert calc.evaluate(3, 4, False) == 7
        shared = Boxed(23)
        assert calc.replace(shared, 2.5) == 3.0
        gc.collect()
        assert shared.value == 23
        assert calc.replace(shared, 0.0) == 9
        assert shared.value == 23
    print('MIXED_SCALAR_LOCAL_OWNER_OK')
main()
'''


@pytest.mark.integration
@pytest.mark.parametrize('python_program_compiler', ('pcc0', 'pcc1'), indirect=True)
def test_mixed_scalar_local_native_ownership(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    mode = request.node.callspec.params['python_program_compiler']
    assert_owned_program(
        PROGRAM, 'MIXED_SCALAR_LOCAL_OWNER_OK\n', tmp_path,
        python_program_compiler, mode, explicit_owned_runtime, capfd,
        provenance_probe='2',
    )
    assert (tmp_path / 'compiler-wrapper.stderr').read_text() == ''


def test_scalar_box_error_edge_precedes_releasing_previous_local():
    source = '''class Boxed:
    def __init__(self, value):
        self.value = value
class Allocator:
    def probe(self, value):
        item = Boxed(23)
        try:
            item = float(value)
        except MemoryError:
            return item.value
        return item + 0.5
'''
    module = infer_module(parse_and_lift(source, 'box_error.py', 'box_error'))
    codegen = L1CodeGen(module, ir_scaffold_mode='on')
    codegen._prefer_native_callable_values = True
    text = str(codegen.generate(module))
    match = re.search(
        r'^define [^\n]*@user_box_error_Allocator_probe\([^\n]*\).*?^}',
        text, re.M | re.S,
    )
    assert match is not None
    blocks = {
        block.group(1): block.group(2)
        for block in re.finditer(
            r'^([\w.]+):\n(.*?)(?=^[\w.]+:|^})',
            match.group(0), re.M | re.S,
        )
    }
    boxing = [name for name, body in blocks.items()
              if re.search(r'(%[-\w.]+) = call [^\n]*@py_float_from_f64\([^\n]*\n\s+store ptr \1, ptr %[^\n]*\.scalar\.box', body)]
    assert len(boxing) == 1
    name = boxing[0]
    body = blocks[name].split('@py_float_from_f64(', 1)[1]
    visited = set()
    while True:
        assert name not in visited
        visited.add(name)
        # Follow successful publication leases. A pending allocation error
        # must get its own normal-path check before either old-owner release
        # or clearing/replacing the local, even when both leases succeed.
        assert '.owned.load' not in body, body
        assert '.scalar.move' not in body, body
        assert not re.search(r'store ptr null, ptr %item\.addr', body), body
        if '@py_err_occurred(' in body:
            assert 'icmp ne i64' in body
            edge = re.search(r'br i1 [^,]+, label %([^,]+), label %([^\s]+)', body)
            assert edge is not None
            error_name = edge.group(1)
            success_name = edge.group(2)
            break
        edge = re.search(r'br i1 [^,]+, label %([^,]+), label %([^\s]+)', body)
        assert edge is not None, body
        assert 'icmp slt i64' in body, body
        name = edge.group(2)
        body = blocks[name]
    # The error edge first disposes only the freshly published scratch owner.
    # The previous item remains available to the surrounding except handler.
    seen = set()
    while not error_name.startswith('call.slot.cleanup.'):
        assert error_name not in seen
        seen.add(error_name)
        error_body = blocks[error_name]
        assert '.owned.release' not in error_body
        assert '.scalar.move' not in error_body
        edge = re.search(r'br label %([^\s]+)', error_body)
        assert edge is not None, error_body
        error_name = edge.group(1)
    cleanup = blocks[error_name]
    assert 'scalar.box' in cleanup
    assert 'item.addr' not in cleanup
    # The allocator is also allowed to report NULL without a pending TLS
    # exception. That path must raise before replacing the old binding.
    success = blocks[success_name]
    assert 'local.scalar.current' in success
    assert 'icmp eq ptr' in success
    assert '.owned.load' not in success
    null_edge = re.search(r'br i1 [^,]+, label %([^,]+), label %([^\s]+)', success)
    assert null_edge is not None
    null_error = blocks[null_edge.group(1)]
    assert '@py_exc_new(' in null_error
    assert '@py_raise(' in null_error
    assert 'exc.MemoryError' in null_error
    assert 'br label %' + error_name in null_error
    assert '.owned.release' not in null_error
    assert '.scalar.move' not in null_error
    assert 'item.addr' not in null_error


def test_annotated_object_float_uses_box_owner_instead_of_retaining_again():
    source = '''def probe(value: float) -> float:
    boxed: object = value + 0.5
    return float(boxed)
'''
    module = infer_module(parse_and_lift(source, 'annotated_box.py', 'annotated_box'))
    codegen = L1CodeGen(module, ir_scaffold_mode='on')
    text = str(codegen.generate(module))
    fn = re.search(r'^define [^\n]*@user_annotated_box_probe\([^\n]*\).*?^}',
                   text, re.M | re.S)
    assert fn is not None
    body = fn.group(0)
    assert body.count('@py_float_from_f64(') == 1
    assert 'boxed.local.borrowed.retain' not in body
    assert re.search(r'@pcc_gc_root_move\(ptr %boxed\.addr\.[0-9]+, ptr %boxed\.scalar\.box', body)


ANNOTATED_FLOAT_PROGRAM = '''\
def probe(value: float) -> float:
    boxed: object = value + 0.5
    return float(boxed)

def exercise() -> bool:
    return probe(1.25) == 1.75

assert exercise()
print("ANNOTATED_FLOAT_LOCAL_OK")
'''


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_annotated_object_float_single_owner_native(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    import json
    import os
    import subprocess

    from pcc.frontends.python.codegen.freestanding_abi_constants import PY_TYPE_FLOAT

    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(
        ANNOTATED_FLOAT_PROGRAM, "ANNOTATED_FLOAT_LOCAL_OK\n", tmp_path,
        python_program_compiler, mode, explicit_owned_runtime, capfd,
    )
    # The simple typed call and comparison remain native doubles; there is
    # exactly one 24-byte float allocation, produced inside the object local.
    log = tmp_path / "float-owner.jsonl"
    result = subprocess.run(
        [str(tmp_path / "program.out")], capture_output=True, text=True, timeout=10,
        env={**os.environ, "PCC_GC_BACKEND": "0", "PCC_LOG": "alloc,refcount",
             "PCC_LOG_FORMAT": "json", "PCC_LOG_FILE": str(log)},
    )
    assert (result.returncode, result.stdout, result.stderr) == (
        0, "ANNOTATED_FLOAT_LOCAL_OK\n", "",
    )
    events = [json.loads(line) for line in log.read_text().splitlines()]
    allocations = [
        event for event in events if
        (event["category"], event["event"], event["value0"], event["value1"]) ==
        ("alloc", "alloc_object", 24, PY_TYPE_FLOAT)
    ]
    assert len(allocations) == 1, allocations
    obj = allocations[0]["ptr"]
    ref_events = [
        (event["event"], event["value0"]) for event in events
        if event["category"] == "refcount" and event["ptr"] == obj
    ]
    assert ("free", 0) in ref_events, ref_events
    assert ("incref", 2) not in ref_events, ref_events


ANNOTATED_INT_BOOL = """\
def new_literal() -> bool:
    value: object = 4611686018427387907
    return bool(value)

def literal_edges(edge: int) -> bool:
    positive_tagged: object = 4611686018427387903
    positive_heap: object = 4611686018427387904
    negative_tagged: object = -4611686018427387904
    negative_heap: object = -4611686018427387905
    beyond_i64: object = 1180591620717411303429
    return (positive_tagged == edge - 1 and positive_heap == edge and
            negative_tagged == -edge and negative_heap == -edge - 1 and
            beyond_i64 == (edge << 8) + 5)

def computed(n: int) -> bool:
    value: object = (n << 62) + 3
    return bool(value)

def negate_and_invert(n: int) -> bool:
    negative: object = -n
    inverse: object = ~n
    return negative == -9223372036854775808 and inverse == -9223372036854775809

def by_name(n: int) -> bool:
    value: object = n
    return value is n

def by_identity(n: int) -> bool:
    value: object = int(n)
    return value is n

def direct_identity(n: int) -> int:
    return +n

def by_returned_identity(n: int) -> bool:
    value: object = direct_identity(n)
    return value is n

def by_bit(n: int, bit: bool) -> bool:
    pred: object = n > 0
    named: object = bit
    return pred is named

def main() -> None:
    two = 2
    source: int = two << 62
    assert new_literal()
    assert literal_edges(source >> 1)
    assert computed(0)
    assert computed(1)
    assert negate_and_invert(source)
    assert by_name(source)
    assert by_identity(source)
    assert by_returned_identity(source)
    replacement: int = (two + 1) << 62
    assert source is not replacement
    assert float(source) == 9223372036854775808.0
    assert by_bit(1, True)
    assert by_bit(0, False)
    print("INT_BOOL_OWNER_OK")
main()
"""


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_annotated_object_int_and_bool_ownership_native(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    import json
    import os
    import subprocess

    from pcc.frontends.python.codegen.freestanding_abi_constants import PY_TYPE_BOOL, PY_TYPE_INT

    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(
        ANNOTATED_INT_BOOL, "INT_BOOL_OWNER_OK\n", tmp_path,
        python_program_compiler, mode, explicit_owned_runtime, capfd,
    )
    log = tmp_path / "int-bool-owner.jsonl"
    result = subprocess.run(
        [str(tmp_path / "program.out")], capture_output=True, text=True, timeout=10,
        env={**os.environ, "PCC_GC_BACKEND": "0", "PCC_LOG": "alloc,refcount",
             "PCC_LOG_FORMAT": "json", "PCC_LOG_FILE": str(log)},
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, "INT_BOOL_OWNER_OK\n", "")
    # Big integers use the digit allocator, not pcc_gc_alloc; their traced
    # refcount events (including terminal free) carry the integer tag.
    terminal = {}
    free_count = 0
    for line in log.read_text().splitlines():
        event = json.loads(line)
        if (event["category"], event["event"]) == ("alloc", "alloc_object"):
            assert event["value1"] != PY_TYPE_BOOL  # neither singleton is a fresh box
        if event["category"] == "refcount" and event["value1"] == PY_TYPE_INT:
            terminal[event["ptr"]] = (event["event"], event["value0"])
            if event["event"] == "free":
                free_count += 1
    assert terminal, "Expected heap integers outside the tagged lane"
    assert all(last == ("free", 0) for last in terminal.values()), terminal
    assert free_count >= 3
