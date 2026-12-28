"""Exact static producers bypass temporary address carriers; heap values do not."""
import os
import re
import subprocess
import sys
from types import SimpleNamespace

import pytest

from pcc.frontends.python.py_ast import Call, DynType, FloatLit, Name, SourceSpan, StrType
from pcc.frontends.python.codegen.static_object_operands import emit_nonmoving_literal_operand
from pcc.frontends.python.pipeline import compile_python
from tests.python.root_copy_ir import root_copy_calls
from tests.python.test_slot_call_operand_roots import _emit as emit_operand, _probe_function
from tests.python.test_shared_call_binding import _emit


def test_publication_takes_no_address_lease():
    # A bytes literal is a module-static immortal object, as a str literal is
    # (test_static_bytes_literals.py); a float literal is still allocated.
    # One collector: neither publication takes an address lease (item 2 (d)).
    for expression in ("None", "'static'", "b'static'", "1267650600228229401496703205376"):
        body = _probe_function(emit_operand("def probe():\n    return slot_operand_probe(" + expression + ")\n"))
        assert "call.slot.publish.lease" not in body
        # One collector: publication is the slot store; no store barrier.
        assert re.search(r"store ptr [^\n]*, ptr %probe\.operand", body)
        assert not re.search(r"\bcall\b[^\n]*@pcc_gc_note_slot_write_barrier\(", body)
    heap = _probe_function(emit_operand("def probe():\n    return slot_operand_probe(1.5)\n"))
    assert "call.slot.publish.lease" not in heap
    dynamic = _probe_function(emit_operand("def probe(value: str):\n    return slot_operand_probe(value)\n"))
    assert any(copy.source.startswith("%value.addr") for copy in
               root_copy_calls(dynamic, local=True, borrowed=True))


def test_runtime_annotation_and_names_are_not_static_storage_proof():
    span = SourceSpan("proof.py", 1, 0, 1, 1)
    host = SimpleNamespace()
    expressions = [
        Name(span, StrType("str"), "value"),
        Call(span, StrType("str"), Name(span, DynType("dyn"), "produce"), (), ()),
        FloatLit(span, DynType("dyn"), 1.5),
    ]
    assert all(emit_nonmoving_literal_operand(host, expr) is None for expr in expressions)


def test_literal_append_has_no_input_root_but_dynamic_fallback_remains():
    text = _emit("def append_constant(target):\n    target.append('value')\n")
    body = re.search(r"^define [^\n]*@user_binding_append_constant\(.*?^}", text, re.M | re.S).group(0)
    assert "list.append.item.operand" not in body
    # The list fast path, and the dynamic fallback, which loads the method
    # rather than binding it.
    assert "@py_list_append_from_slots(" in body
    assert "@py_obj_load_method(" in body and "@py_obj_call_vector_borrowed_roots(" in body


@pytest.mark.parametrize("expression,absent,helper", (
    ("{1: None, 'key': True, 1267650600228229401496703205376: 7}",
     (".key.operand", ".value.operand"), "py_dict_set"),
    ("value[1:7:2]", (".slice.bound.operand",), "py_obj_slice"),
    ("value[:]", (".slice.bound.operand",), "py_obj_slice"),
    ("value['key']", (".key.operand",), "py_obj_subscript"),
    ("(1 << 100) + 7", (".left.left.operand", ".left.right.operand", ".right.operand"),
     "py_int_add"),
    ("+1267650600228229401496703205376", (".left.operand",), ".pyint.obj"),
    ("+True", (".left.operand", ".right.operand"), "py_int_add"),
))
def test_permanent_runtime_inputs_do_not_materialize_roots(expression, absent, helper):
    """Python expressions: displays, slicing, arithmetic and evaluation order."""
    body = _probe_function(emit_operand(
        "def probe(value):\n    return slot_operand_probe(" + expression + ")\n",
    ))
    assert re.search("@" + re.escape(helper) + r"\b", body)
    assert all(label not in body for label in absent)
    # The owned result still crosses the ordinary publication boundary, the
    # slot store; the one collector owes it no store barrier (item 2 (d)).
    assert re.search(r"store ptr [^\n]*, ptr %probe\.operand", body)
    assert not re.search(r"\bcall\b[^\n]*@pcc_gc_note_slot_write_barrier\(", body)


@pytest.mark.parametrize("expression,label", (
    ("{'key': value.item}", ".value.operand"),
    ("{value.item: None}", ".key.operand"),
    ("value[value.item]", ".key.operand"),
    ("value[value.item:]", ".slice.bound.operand"),
    ("{'key': b'heap'}", ".value.operand"),
    ("{'key': 1.5}", ".value.operand"),
))
def test_dynamic_and_heap_runtime_inputs_keep_roots_and_leases(expression, label):
    body = _probe_function(emit_operand(
        "def probe(value):\n    return slot_operand_probe(" + expression + ")\n",
    ))
    assert label in body
    # One collector: no address lease is taken (item 2 (d)).
    assert "@pcc_gc_foreign_lease_acquire(" not in body
    assert "@pcc_gc_foreign_lease_release(" not in body


PROGRAM = '''import gc

events = []
class Box:
    def __del__(self):
        events.append("released")

def append_values(values, dynamic):
    values.append("static")
    values.append(1267650600228229401496703205376)
    values.append(None)
    values.append(True)
    values.append(17)
    values.append(b"bytes")
    values.append(1.25)
    values.append(dynamic)
    values.append(Box())

class Receiver:
    def append(self, value):
        print("custom", value)
        return value

def append_constant(target):
    return target.append("static")

def main():
    values = []
    index = 0
    while index < 20:
        append_values(values, "heap" + str(index))
        index += 1
        if index % 4 == 0:
            gc.collect()
    assert len(values) == 180
    assert values[0] == "static" and values[1] == 2 ** 100
    assert values[2] is None and values[3] is True and values[4] == 17
    assert values[5] == b"bytes" and values[6] == 1.25
    assert values[7] == "heap0" and values[-2] == "heap19"
    assert events == []
    print(append_constant(Receiver()))
    values.clear()
    gc.collect()
    print(len(events))
main()
'''


def test_static_and_heap_operands_preserve_lifetimes_native_five_gc(tmp_path, pcc_runtime_archive):
    source = tmp_path / "static_inputs.py"
    source.write_text(PROGRAM)
    reference = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=15)
    assert (reference.returncode, reference.stdout, reference.stderr) == (0, "custom static\nstatic\n20\n", "")
    output = tmp_path / "static_inputs"
    compile_python(str(source), str(output), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    for gc in (0,):
        result = subprocess.run([str(output)], capture_output=True, text=True, timeout=20,
                                env=dict(os.environ, PATH="/nonexistent", PCC_GC_BACKEND=str(gc)))
        assert (result.returncode, result.stdout, result.stderr) == (0, reference.stdout, ""), gc


RUNTIME_INPUT_PROGRAM = '''import gc

events = []
def sink(value):
    gc.collect()
    return value
class Key:
    def __hash__(self):
        gc.collect()
        return 19
class Value:
    def __del__(self):
        events.append("released")
class Receiver:
    def __getitem__(self, key):
        gc.collect()
        if key == "fail":
            raise ValueError("index failed")
        if isinstance(key, slice):
            return key.start, key.stop, key.step
        return key
def raising():
    gc.collect()
    raise ValueError("value failed")
def main():
    receiver = Receiver()
    print(sink({1: None, "key": True, 1267650600228229401496703205376: 7}))
    print(sink(receiver[1:7:2]), sink(receiver[:]), sink(receiver["key"]))
    print(sink([0, 1, 2, 3, 4][1:4:2]))
    # Unpacking selects the object operand producer under test; direct scalar
    # argument projection is a separate lowering path.
    print(sink(*((1 << 100) + 7,)), sink(*(+True,)),
          sink(*(+1267650600228229401496703205376,)))
    key = Key()
    values = sink({key: Value(), "static": None})
    print(len(values), len(events))
    values.clear()
    gc.collect()
    print(events)
    try:
        sink({"static": raising()})
    except ValueError as error:
        print(str(error))
    try:
        sink(receiver["fail"])
    except ValueError as error:
        print(str(error))
    try:
        sink(7 // 0)
    except ZeroDivisionError:
        print("zero")
    try:
        sink(1 << -1)
    except ValueError:
        print("negative shift")
    print(sink({"after": 17}))
main()
'''


@pytest.mark.integration
def test_permanent_runtime_inputs_match_cpython_five_gc(tmp_path, pcc_runtime_archive):
    source = tmp_path / "permanent_runtime_inputs.py"
    source.write_text(RUNTIME_INPUT_PROGRAM)
    reference = subprocess.run([sys.executable, str(source)], capture_output=True,
                               text=True, timeout=20)
    assert reference.returncode == 0 and reference.stderr == "", reference
    output = tmp_path / "permanent_runtime_inputs"
    compile_python(str(source), str(output), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    for gc in (0,):
        result = subprocess.run([str(output)], capture_output=True, text=True, timeout=20,
                                env=dict(os.environ, PATH="/nonexistent", PCC_GC_BACKEND=str(gc)))
        assert (result.returncode, result.stdout, result.stderr) == (0, reference.stdout, ""), gc
