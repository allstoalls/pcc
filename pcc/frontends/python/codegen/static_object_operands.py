"""Compile-time nonmoving objects at borrowed native argument boundaries."""
from pcc.frontends.python.py_ast import (
    BoolLit, BytesLit, FloatLit, IntLit, IntType, Name, NoneLit, StrLit, TupleExpr,
)
from pcc.frontends.python.codegen.constant_tuples import constant_tuple
from pcc.frontends.python.codegen.errors import L1CodegenError
from pcc.frontends.python.codegen.runtime_abi import declare_runtime_global


# CPython puts up to this many pairs on its stack before one BUILD_MAP.
_STACKED_DICT_PAIRS = 15


def _is_literal_key(key):
    """Whether hashing ``key`` runs no program code and cannot raise."""
    if isinstance(key, TupleExpr):
        return all(_is_literal_key(elem) for elem in key.elems)
    return isinstance(key, (BoolLit, BytesLit, FloatLit, IntLit, NoneLit, StrLit))


def dict_display_evaluates_operands_first(pairs):
    """True when a dict display must run every operand before it stores a pair.

    A store runs the key's ``__hash__`` and ``__eq__``, which a program can see
    or which can raise. Literal keys and tuples of them have neither effect,
    and the last pair is stored after every operand in any case. A longer
    display stores each pair as it is evaluated, as CPython does.
    """
    if not 2 <= len(pairs) <= _STACKED_DICT_PAIRS:
        return False
    if any(isinstance(key, Name) and key.ident == "**" for key, _value in pairs):
        return False
    return not all(_is_literal_key(key) for key, _value in pairs[:-1])


def emit_borrowed_runtime_operand(host, expression, label, later=None):
    """Produce a permanent value or an owning slot for a borrowing runtime call.

    ``later``: see _emit_slot_call_operand.
    Only the slot-call runtime/cleanup protocol accepts this mixed input form.
    Resumable expressions retain their heap-frame spill protocol.
    """
    if not getattr(host, "_generator_ctx_stack", ()):
        value = emit_nonmoving_literal_operand(host, expression)
        if value is not None:
            return value
    return host._emit_slot_call_operand(expression, label, later=later)


def emit_nonmoving_literal_operand(host, expression):
    """Return a proven permanent object, or decline without emitting code.

    This is not a type-annotation inference. Only these exact producers make
    tagged values or immortal image storage. Bytes, floats, calls, names and
    arbitrary Dyn values retain their ordinary owned-root/lease path.
    The consumer must borrow the value; an owning output root is unchanged.
    """
    if isinstance(expression, StrLit):
        value = host._emit_str_literal(expression.value)
    elif isinstance(expression, NoneLit):
        value = host._emit_none_literal()
    elif isinstance(expression, BoolLit):
        symbol = "py_True" if expression.value else "py_False"
        value = host.builder.load(declare_runtime_global(host.module, symbol),
                                  name=host._fresh("static.argument.bool"))
        host._note_never_gc_object(value)
    elif isinstance(expression, TupleExpr):
        value = constant_tuple(host, expression)
        if value is None:
            return None
    elif isinstance(expression, IntLit) and (
        isinstance(expression.ty, IntType) and expression.ty.name == "int"
    ):
        value = host._emit_int_literal_object(expression.value)
    else:
        return None
    if not host._value_is_never_gc_object(value):
        raise L1CodegenError("literal producer no longer proves nonmoving storage")
    result = host._as_gc_ptr(value)
    host._note_never_gc_object(result)
    return result
