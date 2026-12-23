"""The compiler types its own IR objects from a table. It must match them."""
from __future__ import annotations

import pytest

from pcc.frontends.python import type_infer
from pcc.frontends.python.py_ast import (
    BoolType, ClassType, DictType, DynType, IntType, ListType, StrType, TupleType,
)
from pcc.ir import ir

I64 = ir.IntType(64)


def _objects():
    module = ir.Module("m")
    function = ir.Function(module, ir.FunctionType(I64, [I64, ir.PointerType(I64)]), name="f")
    block = function.append_basic_block("entry")
    builder = ir.IRBuilder(block)
    total = builder.add(function.args[0], ir.Constant(I64, 1), name="total")
    builder.ret(total)
    plain = ir.GlobalVariable(module, I64, name="plain")
    placed = ir.GlobalVariable(module, I64, name="placed")
    placed.initializer = ir.Constant(I64, 0)
    placed.align = 128
    placed.unnamed_addr = True
    return [module, function, block, builder, total, plain, placed, function.args[0],
            function.ftype, I64, ir.PointerType(I64), *block._instrs]


def _holds(ty, value) -> bool:
    if isinstance(ty, DynType):
        return True
    if isinstance(ty, BoolType):
        return type(value) is bool
    if isinstance(ty, IntType):
        return type(value) is int
    if isinstance(ty, StrType):
        return type(value) is str
    if isinstance(ty, ListType):
        return type(value) is list and all(_holds(ty.elem, item) for item in value)
    if isinstance(ty, TupleType):
        return type(value) is tuple and all(_holds(ty.elems[0], item) for item in value)
    if isinstance(ty, DictType):
        return type(value) is dict and all(
            _holds(ty.key, key) and _holds(ty.value, item) for key, item in value.items()
        )
    assert isinstance(ty, ClassType), ty
    return isinstance(value, getattr(ir, ty.name))


@pytest.mark.parametrize("value", _objects(), ids=lambda value: type(value).__name__)
def test_field_types_admit_the_values_the_objects_hold(value):
    wrong = []
    for cls in type(value).__mro__:
        for name, ty in type_infer._llvm_ir_static_fields_for_export("pcc.ir.ir", cls.__name__):
            if hasattr(value, name) and not _holds(ty, getattr(value, name)):
                wrong.append((cls.__name__, name, ty, getattr(value, name)))
    assert not wrong
