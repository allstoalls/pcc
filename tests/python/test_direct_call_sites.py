"""Call records whose callee is known to the frontend: a slot of the frame is read in place."""

from __future__ import annotations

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
