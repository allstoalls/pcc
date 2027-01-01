"""A tuple of constants is one object in the image, as a string literal is.

CPython keeps such a tuple with the constants of its code object, and every
evaluation gives the same one. Here it is a tuple object in the data segment
whose items are tagged ints, other literals of the image, or None, True, False
and the empty tuple. Nothing counts, frees or moves any of these, so nothing
has to trace the tuple either. pcc/proof/constant_tuple.py.
"""
from __future__ import annotations

from pcc.ir.compat import ir

from pcc.frontends.python.codegen.freestanding_abi_constants import PY_TYPE_TUPLE
from pcc.frontends.python.codegen.marshal import _float_literal_object
from pcc.frontends.python.codegen.runtime_abi import declare_runtime_global
from pcc.frontends.python.py_ast import BoolLit, BytesLit, FloatLit, IntLit, NoneLit, StrLit, TupleExpr, UnaryOp

_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_CSTR = ir.IntType(8).as_pointer()
_PY_FLAG_IMMORTAL = 1
# More owners than a program can let go of: nobody is the only one.
_OWNERS = 1 << 60


def constant_key(host, expr):
    """What a constant is: equal keys have one object. None for what is no
    constant, a tuple that has such an item included."""
    if isinstance(expr, TupleExpr):
        key = ["tuple"]
        for elem in expr.elems:
            item = constant_key(host, elem)
            if item is None:
                return None
            key.append(item)
        return tuple(key)
    if isinstance(expr, StrLit):
        return "str", expr.value
    if isinstance(expr, BytesLit):
        return "bytes", expr.value
    if isinstance(expr, NoneLit):
        return "storage", "py_none_storage"
    if isinstance(expr, BoolLit):
        return "storage", "py_true_storage" if expr.value else "py_false_storage"
    if isinstance(expr, FloatLit):
        return "float", repr(float(expr.value))
    if isinstance(expr, UnaryOp) and expr.op == "-" and isinstance(expr.operand, FloatLit):
        return "float", repr(-float(expr.operand.value))
    if isinstance(expr, (IntLit, UnaryOp)):
        value = host._static_literal_int_value(expr)
        if value is not None:
            return "int", value
    return None


def constant_tuple(host, expr):
    """The object of the image that the tuple display ``expr`` always gives,
    or None when it has an item that is no constant."""
    key = constant_key(host, expr) if isinstance(expr, TupleExpr) else None
    if key is None or host._freestanding_module:
        # A freestanding module registers no objects of its image.
        return None
    found = _tuple_object(host, key)
    host._note_never_gc_object(found)
    return found


def _tuple_object(host, key):
    if len(key) == 1:
        return declare_runtime_global(host.module, "pcc_empty_tuple_storage")
    made = host._tuple_obj_pool.get(key)
    if made is not None:
        return made
    items = [_item(host, item) for item in key[1:]]
    items_ty = ir.ArrayType(_CSTR, len(items))
    object_ty = ir.LiteralStructType([_I64, _I32, _I32, _I64, items_ty])
    made = ir.GlobalVariable(
        host.module, object_ty, name=".pytuple.obj." + str(len(host._tuple_obj_pool) + 1),
    )
    made.linkage = "internal"
    made.global_constant = False
    made.initializer = ir.Constant(object_ty, [
        ir.Constant(_I64, _OWNERS),
        ir.Constant(_I32, PY_TYPE_TUPLE),
        ir.Constant(_I32, _PY_FLAG_IMMORTAL),
        ir.Constant(_I64, len(items)),
        ir.Constant(items_ty, items),
    ])
    host._tuple_obj_pool[key] = made
    return made


def _item(host, key):
    """The word of a tuple for an item: a tagged int or the address of an
    object that lives as long as the process."""
    kind, value = key[0], key[1] if len(key) > 1 else None
    if kind == "int" and host._STATIC_TAGGED_INT_MIN <= value <= host._STATIC_TAGGED_INT_MAX:
        return ir.Constant(_I64, (value << 1) | 1).inttoptr(_CSTR)
    if kind == "tuple":
        item = _tuple_object(host, key)
    elif kind == "storage":
        item = declare_runtime_global(host.module, value)
    elif kind == "str":
        item = host._emit_str_literal(value)
    elif kind == "bytes":
        item = host._emit_bytes_literal(value)
    elif kind == "float":
        item = _float_literal_object(host.module, float(value))
    else:
        item = host._static_int_literal_object(value)
    return item.bitcast(_CSTR)
