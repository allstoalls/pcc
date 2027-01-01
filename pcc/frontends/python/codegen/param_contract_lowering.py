"""Entry checks for parameters annotated with one builtin type.

An annotation such as ``s: str`` or ``items: list[int]`` is a contract.
The body keeps its exact-type fast paths, and an instance of a subclass
of that builtin is accepted. Any other value raises TypeError when the
function is entered, before code that reads the builtin's layout runs.
``Optional[str]`` and ``str | None`` admit None, and a parameter whose
default is None admits None too. A ``float`` parameter takes a native value:
the caller converts a number and raises TypeError for another object. ``bool``
is a hint, and so is a number type whose default is None. Parameters the
compiler synthesizes (dataclass fields, captures) are not checked.
"""
from __future__ import annotations

from pcc.frontends.python.codegen.freestanding_abi_constants import (
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_DICT,
    PY_TYPE_INT,
    PY_TYPE_LIST,
    PY_TYPE_SET,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
)
from pcc.frontends.python.py_ast import (
    ByteArrayType,
    BytesType,
    DictType,
    IntType,
    ListType,
    NoneLit,
    SetType,
    StrType,
    TupleType,
)
from pcc.ir.compat import ir

_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_I8_PTR = ir.IntType(8).as_pointer()


def parameter_contract_tag(arg, bind_ty, ir_ty):
    """The builtin type tag ``arg``'s annotation requires, or None."""
    if not getattr(arg, "annotation_contract", False):
        return None
    if arg.kind not in ("pos", "pos_only", "kw_only"):
        return None
    if not isinstance(ir_ty, ir.PointerType):
        # An unboxed int lane: the caller already converted the value.
        return None
    if isinstance(bind_ty, StrType):
        return PY_TYPE_STR if bind_ty.name == "str" else None
    if isinstance(bind_ty, IntType):
        return PY_TYPE_INT if bind_ty.name == "int" else None
    if isinstance(bind_ty, ListType):
        return PY_TYPE_LIST
    if isinstance(bind_ty, DictType):
        return PY_TYPE_DICT
    if isinstance(bind_ty, TupleType):
        return PY_TYPE_TUPLE
    if isinstance(bind_ty, SetType):
        # A frozenset shares the set tag; only a set is checked exactly.
        return PY_TYPE_SET if bind_ty.name == "set" else None
    if isinstance(bind_ty, BytesType):
        return PY_TYPE_BYTES if bind_ty.name == "bytes" else None
    if isinstance(bind_ty, ByteArrayType):
        return PY_TYPE_BYTEARRAY
    return None


def emit_exact_type_test(host, value, tag, label):
    """An i1: whether ``value`` is a heap object whose exact type is ``tag``.

    Tested inline (no runtime call): a tagged small int or NULL is not, and
    any other object answers by its header's type tag. A subclass instance
    of the builtin has its own tag, so it fails the test.
    """
    function = host.current_function
    if value.type != _I8_PTR:
        value = host.builder.bitcast(value, _I8_PTR, name=host._fresh(label + ".exact.obj"))
    load_bb = function.append_basic_block(host._fresh(label + ".exact.load"))
    done_bb = function.append_basic_block(host._fresh(label + ".exact.done"))
    bits = host.builder.ptrtoint(value, _I64, name=host._fresh(label + ".exact.bits"))
    tagged = host.builder.icmp_unsigned(
        "!=", host.builder.and_(bits, ir.Constant(_I64, 1)), ir.Constant(_I64, 0),
        name=host._fresh(label + ".exact.tagged"),
    )
    null = host.builder.icmp_unsigned(
        "==", bits, ir.Constant(_I64, 0), name=host._fresh(label + ".exact.null"),
    )
    odd = host.builder.or_(tagged, null, name=host._fresh(label + ".exact.odd"))
    entry_end = host.builder.block
    host.builder.cbranch(odd, done_bb, load_bb)
    host.builder.position_at_end(load_bb)
    tag_ptr = host.builder.bitcast(
        host.builder.gep(value, [ir.Constant(_I64, 8)], name=host._fresh(label + ".exact.at")),
        _I32.as_pointer(), name=host._fresh(label + ".exact.ptr"),
    )
    actual = host.builder.load(tag_ptr, name=host._fresh(label + ".exact.tag"))
    exact = host.builder.icmp_signed(
        "==", actual, ir.Constant(_I32, tag), name=host._fresh(label + ".exact.is"),
    )
    load_end = host.builder.block
    host.builder.branch(done_bb)
    host.builder.position_at_end(done_bb)
    result = host.builder.phi(ir.IntType(1), name=host._fresh(label + ".exact"))
    result.add_incoming(ir.Constant(ir.IntType(1), 0), entry_end)
    result.add_incoming(exact, load_end)
    return result


def load_field(host, value, offset, field, label):
    """The field of type ``field`` at a byte offset of an object."""
    address = host.builder.gep(value, [offset], name=host._fresh(label + ".place"))
    return host.builder.load(host.builder.bitcast(address, field.as_pointer()), name=host._fresh(label))


def continue_if_exact_type(host, value, tags, other_bb, label) -> None:
    """Go on in a new block if the type of ``value`` is one of ``tags``, else in ``other_bb``.

    The test of ``emit_exact_type_test`` as jumps, for a caller that only
    branches on it: a small int, which is an exact int, and NULL have no
    header, and no class but the builtin itself has its tag.
    """
    builder = host.builder
    function = host.current_function
    if value.type != _I8_PTR:
        value = builder.bitcast(value, _I8_PTR, name=host._fresh(label + ".type.obj"))
    some_bb = function.append_basic_block(host._fresh(label + ".type.some"))
    header_bb = function.append_basic_block(host._fresh(label + ".type.header"))
    exact_bb = function.append_basic_block(host._fresh(label + ".type.exact"))
    word = builder.ptrtoint(value, _I64, name=host._fresh(label + ".type.word"))
    low = builder.and_(word, ir.Constant(_I64, 1), name=host._fresh(label + ".type.low"))
    builder.cbranch(builder.icmp_unsigned("!=", low, ir.Constant(_I64, 0), name=host._fresh(label + ".type.small")),
                    exact_bb if PY_TYPE_INT in tags else other_bb, some_bb)
    builder.position_at_end(some_bb)
    builder.cbranch(builder.icmp_unsigned("==", word, ir.Constant(_I64, 0), name=host._fresh(label + ".type.none")), other_bb, header_bb)
    builder.position_at_end(header_bb)
    found = load_field(host, value, ir.Constant(_I64, 8), _I32, label + ".type.tag")
    for index, tag in enumerate(tags):
        same = builder.icmp_signed("==", found, ir.Constant(_I32, tag), name=host._fresh(label + ".type.is"))
        if index == len(tags) - 1:
            builder.cbranch(same, exact_bb, other_bb)
        else:
            next_bb = function.append_basic_block(host._fresh(label + ".type.next"))
            builder.cbranch(same, exact_bb, next_bb)
            builder.position_at_end(next_bb)
    builder.position_at_end(exact_bb)


def emit_parameter_contract_checks(host, fd, checks) -> None:
    """Check each ``(ir_arg, arg, tag)`` of ``checks`` at function entry.

    The exact type is tested inline: a tagged small int for ``int``, else
    the object header's type tag. Only a mismatch calls the runtime, which
    accepts subclass instances and None where admitted, or raises.
    """
    if not checks:
        return
    function_name = getattr(fd, "source_name", "") or fd.name
    function_name = function_name.rsplit(".", 1)[-1]
    name_ptr = None
    for ir_arg, arg, tag in checks:
        function = host.current_function
        ok_bb = function.append_basic_block(host._fresh("param.contract.ok"))
        slow_bb = function.append_basic_block(host._fresh("param.contract.slow"))
        load_bb = function.append_basic_block(host._fresh("param.contract.tag"))
        bits = host.builder.ptrtoint(ir_arg, _I64, name=host._fresh("param.contract.bits"))
        low = host.builder.and_(bits, ir.Constant(_I64, 1), name=host._fresh("param.contract.low"))
        tagged = host.builder.icmp_unsigned(
            "!=", low, ir.Constant(_I64, 0), name=host._fresh("param.contract.tagged"),
        )
        null = host.builder.icmp_unsigned(
            "==", bits, ir.Constant(_I64, 0), name=host._fresh("param.contract.null"),
        )
        if tag == PY_TYPE_INT:
            # A tagged small int is an exact int; NULL takes the runtime's word.
            pointer_bb = function.append_basic_block(host._fresh("param.contract.pointer"))
            host.builder.cbranch(tagged, ok_bb, pointer_bb)
            host.builder.position_at_end(pointer_bb)
            host.builder.cbranch(null, slow_bb, load_bb)
        else:
            odd = host.builder.or_(tagged, null, name=host._fresh("param.contract.odd"))
            host.builder.cbranch(odd, slow_bb, load_bb)
        host.builder.position_at_end(load_bb)
        tag_byte = host.builder.gep(
            ir_arg, [ir.Constant(_I64, 8)], name=host._fresh("param.contract.tag.byte"),
        )
        tag_ptr = host.builder.bitcast(
            tag_byte, _I32.as_pointer(), name=host._fresh("param.contract.tag.ptr"),
        )
        actual = host.builder.load(tag_ptr, name=host._fresh("param.contract.tag.value"))
        exact = host.builder.icmp_signed(
            "==", actual, ir.Constant(_I32, tag), name=host._fresh("param.contract.exact"),
        )
        host.builder.cbranch(exact, ok_bb, slow_bb)

        host.builder.position_at_end(slow_bb)
        if name_ptr is None:
            name_ptr = host._pooled_cstr_ptr(function_name, ".param.contract.function")
        allow_none = 1 if (
            getattr(arg, "has_default", False) and isinstance(arg.default, NoneLit)
        ) else 0
        marker = host.builder.call(
            host.runtime["py_param_annotation_check"],
            [
                ir_arg,
                ir.Constant(_I64, tag),
                ir.Constant(_I64, allow_none),
                name_ptr,
                host._pooled_cstr_ptr(arg.name, ".param.contract.name"),
            ],
            name=host._fresh("param.contract.check"),
        )
        host._emit_post_call_err_check(fd.span, error_value=marker)
        host.builder.branch(ok_bb)
        host.builder.position_at_end(ok_bb)
