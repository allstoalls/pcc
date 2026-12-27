"""Call records whose callee is known to the frontend: a slot of the frame is read in place, and an attribute call has bytes of its own."""

from __future__ import annotations

import re

import pytest

from pcc.backend.target_objects import emit_indexed_assembly
from pcc.frontends.python.codegen import runtime_abi
from pcc.ir import ir
from tests.ir_evolution import _capture

LINUX = "x86_64-unknown-linux-gnu"
POINTER, I64, I32 = ir.PointerType(ir.IntType(8)), ir.IntType(64), ir.IntType(32)


def assembly(build):
    """What ``build(module, runtime, builder, arguments)`` calls, from direct records."""
    with _capture(True):
        module = ir.Module("sites")
        module.triple = LINUX
        runtime = runtime_abi.declare_runtime(module)
        function = ir.Function(module, ir.FunctionType(POINTER, [POINTER, POINTER]), "caller")
        builder = ir.IRBuilder(function.append_basic_block("entry"))
        builder.ret(build(module, runtime, builder, function.args))
        graph = module.direct_indexed_module()
        assert module._direct_indexed_fallback_records == 0
    return emit_indexed_assembly(graph)


def index(value):
    return ir.Constant(I32, value)


def in_place(module, builder, slot, shape):
    """The address of a pointer in the frame, as the frontend names it."""
    if shape == "cast":
        return builder.bitcast(slot, POINTER)
    if shape == "element":
        return builder.gep(slot, [index(0), index(1)])
    if shape == "cast element":
        return builder.bitcast(builder.gep(slot, [index(0), index(1)]), POINTER)
    return slot


@pytest.mark.parametrize("shape", ["slot", "cast", "element", "cast element"])
def test_a_place_of_the_frame_is_read_without_a_call(shape):
    def build(module, runtime, builder, arguments):
        slot = builder.alloca(ir.ArrayType(POINTER, 2) if "element" in shape else POINTER)
        place = in_place(module, builder, slot, shape)
        builder.store(arguments[0], place if place.type != POINTER else builder.bitcast(place, ir.PointerType(POINTER)))
        return builder.call(runtime["pcc_gc_load_borrowed_ptr"], [ir.Constant(POINTER, None), place])

    assert "pcc_gc_load_borrowed_ptr" not in assembly(build)


@pytest.mark.parametrize("shape", ["argument", "moving element"])
def test_an_address_that_can_be_null_keeps_the_call(shape):
    """The runtime answers NULL for a NULL slot, and an index that the program computes can go anywhere."""
    def build(module, runtime, builder, arguments):
        place = arguments[0]
        if shape == "moving element":
            place = builder.gep(builder.alloca(ir.ArrayType(POINTER, 2)), [index(0), builder.ptrtoint(arguments[1], I64)])
        return builder.call(runtime["pcc_gc_load_borrowed_ptr"], [ir.Constant(POINTER, None), place])

    assert "pcc_gc_load_borrowed_ptr" in assembly(build)


def name_of(module, text):
    data = [*text.encode(), 0]
    storage = ir.ArrayType(ir.IntType(8), len(data))
    name = ir.GlobalVariable(module, storage, ".name." + text)
    name.linkage, name.global_constant, name.initializer = "internal", True, ir.Constant(storage, data)
    return name.gep([index(0), index(0)])


def test_each_call_that_names_an_attribute_has_its_own_bytes():
    def build(module, runtime, builder, arguments):
        value = arguments[0]
        for text in ("one", "one", "two"):
            value = builder.call(runtime["py_obj_getattr"], [value, name_of_once(module, text)])
        builder.call(runtime["py_obj_setattr"], [arguments[0], name_of_once(module, "one"), value])
        return builder.call(runtime["py_obj_getattr"], [value, arguments[1]])

    def name_of_once(module, text):
        found = module.globals.get(".name." + text)
        return name_of(module, text) if found is None else found.gep([index(0), index(0)])

    text = assembly(build)
    assert text.count("py_obj_getattr_at") == 3 and text.count("py_obj_setattr_at") == 1
    # A name that the program computes can be another each time.
    assert len(re.findall(r"call\s+py_obj_getattr\b(?!_at)", text)) == 1
    lines = text.splitlines()
    places = []
    for at, line in enumerate(lines):
        if ".pysites.0[rip]" in line:
            offset = re.fullmatch(r"\s*lea (\w+), \[\1 \+ (\d+)\]", lines[at + 1])
            places.append(int(offset.group(2)) if offset else 0)
    assert sorted(places) == [0, 40, 80, 120] and ir.CALL_SITE_BYTES == 40


@pytest.mark.parametrize("triple, value, calls", [
    (LINUX, "null", ["pcc_gc_clear_root"]), (LINUX, "argument", ["pcc_gc_store_root"]), ("aarch64-unknown-linux-gnu", "null", ["pcc_gc_clear_root"]),
    ("arm64-apple-darwin23.0.0", "null", ["pcc_gc_store_root"]),
])
def test_a_root_that_gets_null_is_cleared(triple, value, calls):
    """AArch64 Darwin has the short ways of the store at the call."""
    with _capture(True):
        module = ir.Module("clears")
        runtime = runtime_abi.declare_runtime(module)
        runtime_abi.fit_runtime_calls(runtime, triple)
        function = ir.Function(module, ir.FunctionType(POINTER, [POINTER, POINTER]), "caller")
        builder = ir.IRBuilder(function.append_basic_block("entry"))
        builder.call(runtime["pcc_gc_store_root"], [function.args[0], function.args[1] if value == "argument" else ir.Constant(POINTER, None)])
        builder.ret(function.args[1])
        module.triple = LINUX
        text = emit_indexed_assembly(module.direct_indexed_module())
    assert re.findall(r"pcc_gc_(?:store|clear)_root", text) == calls
