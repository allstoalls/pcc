"""GNU builtin functions with C++ result types, lowered by the C owner.

`__builtin_expect` returns its first argument, converted to long. The
classification builtins accept one floating value of any type, never raise a
floating-point exception for a quiet NaN, and return int.

`__builtin_add_overflow(a, b, p)`, and the same for `sub` and `mul`, stores the
wrapped result and returns whether it overflowed. The three types must be one
integer type of at least 32 bits. The C owner converts the operands before the
operation, which would lose an overflow between different types.

The `__atomic_` functions act on an integer or pointer object. The C owner maps
them to atomic instructions, and an order that is not a constant to the
sequentially consistent one. Its compare-exchange takes integers only, so the
one for pointers acts on their integer representation. A signal fence is
lowered as a thread fence, which orders more. The older `__sync_` functions are
the same operations with a fixed order.

The bit builtins convert their operand to an unsigned type of 16, 32 or 64
bits, and have a value in a constant expression. `__builtin_clz(0)` and the
other counts of a zero bit pattern are undefined, so they have none.
`__builtin_prefetch` evaluates its address and requires constant options.
`__builtin_trap` and `__builtin_unreachable` take nothing and do not return.
`__builtin_addressof(x)` is the address of the object x, never a call of an `operator&`.
`__builtin_pcc_pointer_slot(x)` is the address of the stored pointer that x reads,
also behind casts to other pointer types, as in C. `Py_VISIT` gives the
collector the slot that it may rewrite.

`__builtin_constant_p(x)` never evaluates x. It is 1 for a constant expression.
For every other x it is a call, which the C owner answers with 0 and the
evaluation of a constexpr function according to the values that x has there.

`__builtin_huge_val`, `__builtin_inf` and `__builtin_nan`, with `f` for float
and `l` for long double, are constants. The payload of a NaN must be empty.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.c_abi_layout import builtin_scalar_layout, c_size_type_name
from pcc.frontends.cpp import floating_constants
from pcc.frontends.cpp.constants import (
    KNOWN, converted_fact, floating, known, not_constant, null_pointer_fact, operands_fact, unmodeled,
)
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.floating_constants import FLOATING
from pcc.frontends.cpp.types import FLOAT_RANKS, ConstType, PointerType, is_enum_type, pointer_type, unqualified

CLASSIFICATION = frozenset(("__builtin_isnan", "__builtin_isinf", "__builtin_isfinite"))
OVERFLOW = frozenset(("__builtin_add_overflow", "__builtin_sub_overflow", "__builtin_mul_overflow"))
# The operands after the object's address: "v" a value, "p" the address of an
# expected value, "w" whether the exchange may fail spuriously, "o" an order.
ATOMIC = {
    "__atomic_load_n": "o", "__atomic_store_n": "vo", "__atomic_exchange_n": "vo",
    "__atomic_compare_exchange_n": "pvwoo",
    "__atomic_fetch_add": "vo", "__atomic_fetch_sub": "vo", "__atomic_fetch_and": "vo",
    "__atomic_fetch_or": "vo", "__atomic_fetch_xor": "vo",
    # These give the new value.
    "__atomic_add_fetch": "vo", "__atomic_sub_fetch": "vo", "__atomic_and_fetch": "vo",
    "__atomic_or_fetch": "vo", "__atomic_xor_fetch": "vo",
}
FENCES = frozenset(("__atomic_thread_fence", "__atomic_signal_fence"))
ACQUIRE, RELEASE, SEQUENTIAL = 2, 3, 5
# The operation and the order that each of these has. The compare-and-swap keeps its name.
SYNC = {
    "__sync_lock_test_and_set": ("__atomic_exchange_n", ACQUIRE), "__sync_lock_release": ("__atomic_store_n", RELEASE),
    "__sync_val_compare_and_swap": (None, SEQUENTIAL), "__sync_bool_compare_and_swap": (None, SEQUENTIAL),
    **{"__sync_fetch_and_" + operation: ("__atomic_fetch_" + operation, SEQUENTIAL)
       for operation in ("add", "sub", "and", "or", "xor")},
    **{"__sync_" + operation + "_and_fetch": ("__atomic_" + operation + "_fetch", SEQUENTIAL)
       for operation in ("add", "sub", "and", "or", "xor")},
}
# The operand's type and width.
SWAPS = {
    "__builtin_bswap16": ("unsigned short", 16),
    "__builtin_bswap32": ("unsigned int", 32),
    "__builtin_bswap64": ("unsigned long long", 64),
}
# The operand's type. The width of long depends on the target.
COUNTS = {
    "__builtin_clz": "unsigned int", "__builtin_clzl": "unsigned long", "__builtin_clzll": "unsigned long long",
    "__builtin_ctz": "unsigned int", "__builtin_ctzl": "unsigned long", "__builtin_ctzll": "unsigned long long",
    "__builtin_popcount": "unsigned int", "__builtin_popcountl": "unsigned long",
    "__builtin_popcountll": "unsigned long long",
}
MEMORY = {
    "__builtin_memcpy": "memcpy",
    "__builtin_memmove": "memmove",
    "__builtin_memset": "memset",
    "__builtin_memcmp": "memcmp",
}
ENDS = frozenset(("__builtin_trap", "__builtin_unreachable"))
# The value and the type of the result.
SPECIALS = {
    "__builtin_" + name + suffix: (value, dtype)
    for name, value in (("huge_val", "inf"), ("inf", "inf"), ("nan", "nan"))
    for suffix, dtype in (("", "double"), ("f", "float"), ("l", "long double"))
}
FUNCTIONS = (ENDS | frozenset(SPECIALS) | CLASSIFICATION | OVERFLOW | FENCES | frozenset(ATOMIC)
             | frozenset(SYNC) | frozenset(MEMORY) | frozenset(SWAPS) | frozenset(COUNTS)
             | {"__sync_synchronize", "__builtin_expect", "__builtin_prefetch", "__builtin_addressof",
                "__builtin_constant_p", "__builtin_pcc_pointer_slot"})
ONE_ARGUMENT = CLASSIFICATION | FENCES | frozenset(SWAPS) | frozenset(COUNTS)


def has_builtin(name: str, target: str) -> bool:
    """Use the same names and target rules as the primary expression parser."""
    if name in FUNCTIONS or name == "__builtin_offsetof":
        return True
    if name.startswith("__is_"):
        from pcc.frontends.cpp.type_traits_queries import QUERIES

        return name in QUERIES
    from pcc.frontends.cpp.source_positions import NAMES
    from pcc.frontends.cpp.varargs import BUILTINS, supports_varargs

    return name in NAMES or (name in BUILTINS and supports_varargs(target))


def parse(parser, token):
    if (parser.parsing_template or parser.instantiating_template or parser.template_function is not None):
        raise CppDiagnostic("cpp.unsupported.builtin-templates",
                            "builtin calls in template definitions are not implemented", token.coord)
    parser._expect("(")
    arguments = parser._call_arguments()
    name = token.value
    if name in MEMORY:
        return _memory(parser, token, arguments)
    if name in ATOMIC:
        return _atomic(parser, token, arguments, ATOMIC[name])
    if name in SYNC:
        return _sync(parser, token, arguments)
    if name == "__sync_synchronize":
        _require_count(token, arguments, 0)
        return _call(parser, "__atomic_thread_fence", [_order(SEQUENTIAL, token.coord)], "void", token.coord)
    if name == "__builtin_prefetch":
        return _prefetch(parser, token, arguments)
    if name == "__builtin_addressof":
        _require_count(token, arguments, 1)
        if not arguments[0].lvalue:
            raise CppDiagnostic("cpp.not-lvalue", "'__builtin_addressof' requires an lvalue", token.coord)
        return parser._unary_expression("&", arguments[0], token.coord)
    if name == "__builtin_pcc_pointer_slot":
        return _pointer_slot(parser, token, arguments)
    if name == "__builtin_constant_p":
        return _constant(parser, token, arguments)
    if name in ENDS:
        _require_count(token, arguments, 0)
        return _call(parser, name, [], "void", token.coord)
    if name in SPECIALS:
        return _special(parser, token, arguments)
    _require_count(token, arguments, 1 if name in ONE_ARGUMENT else 3 if name in OVERFLOW else 2)
    if name in OVERFLOW:
        return _overflow(parser, token, arguments)
    if name in SWAPS or name in COUNTS:
        return _bits(parser, token, arguments[0])
    if name in FENCES:
        order = parser._convert(arguments[0], "int", token.coord)
        return _call(parser, "__atomic_thread_fence", [order], "void", token.coord)
    if name in CLASSIFICATION:
        dtype, result = unqualified(arguments[0].dtype), "int"
        if dtype not in FLOAT_RANKS:
            raise CppDiagnostic("cpp.invalid-conversion",
                                "'" + name + "' requires a floating-point argument", token.coord)
        dtype = parser.types.promote(dtype)
    else:
        dtype = result = "long"
    return _call(parser, name, [parser._convert(argument, dtype, token.coord) for argument in arguments],
                 result, token.coord)


def _require_count(token, arguments, expected):
    if len(arguments) != expected:
        raise CppDiagnostic("cpp.no-matching-function",
                            "'" + token.value + "' takes " + str(expected) + " argument(s)", token.coord)


def _pointer_slot(parser, token, arguments):
    from pcc.frontends.cpp.parser import Expression
    _require_count(token, arguments, 1)
    node, slot = arguments[0].node, PointerType(PointerType("void"))
    while isinstance(node, c_ast.Cast) and isinstance(node.to_type.type, c_ast.PtrDecl):
        node = node.expr
    stored = isinstance(node, (c_ast.ID, c_ast.StructRef, c_ast.ArrayRef)) or (
        isinstance(node, c_ast.UnaryOp) and node.op == "*")
    if not stored or not pointer_type(unqualified(arguments[0].dtype)):
        raise CppDiagnostic("cpp.not-lvalue", "'" + token.value + "' requires a stored pointer", token.coord)
    address = _cast(parser, c_ast.UnaryOp("&", node, token.coord), slot, token.coord)
    return Expression(address, slot, constant_fact=not_constant(slot, "the address of a pointer slot", token.coord))


def _constant(parser, token, arguments):
    from pcc.frontends.cpp.parser import Expression
    _require_count(token, arguments, 1)
    coord, (argument,) = token.coord, arguments
    if isinstance(argument.node, c_ast.Constant) and argument.node.type == "string":
        fact = known("int", 1, coord)
    elif unqualified(argument.dtype) == "void":
        return Expression(c_ast.Constant("int", "0", coord), "int", constant_fact=known("int", 0, coord))
    else:
        parser._require_value(argument)
        fact = parser._constant_fact(argument)
        if fact.status not in (KNOWN, FLOATING) and not null_pointer_fact(fact):
            return _call(parser, token.value, [argument.node], "int", coord)
        fact = known("int", 1, coord)
    return Expression(c_ast.Constant("int", "1", coord), "int", constant_fact=fact)


def _bits(parser, token, argument):
    from pcc.frontends.cpp.parser import Expression
    coord, name = token.coord, token.value
    if name in SWAPS:
        dtype, width = SWAPS[name]
    else:
        dtype = COUNTS[name]
        width = builtin_scalar_layout(dtype.split(), parser.types.target_triple).size * 8
    result = dtype if name in SWAPS else "int"
    call = _call(parser, name, [parser._convert(argument, dtype, coord)], result, coord)
    source = converted_fact(parser._constant_fact(argument), dtype, parser.types, coord)
    if source.status != KNOWN:
        fact = operands_fact(result, [source], source.reason, coord)
    elif name in SWAPS:
        fact = known(result, int.from_bytes(source.value.to_bytes(width // 8, "little"), "big"), coord)
    elif name.startswith("__builtin_popcount"):
        fact = known(result, bin(source.value).count("1"), coord)
    elif source.value == 0:
        fact = not_constant(result, "the count of a zero bit pattern is undefined", coord)
    elif name.startswith("__builtin_clz"):
        fact = known(result, width - source.value.bit_length(), coord)
    else:
        fact = known(result, (source.value & -source.value).bit_length() - 1, coord)
    return Expression(_cast(parser, call.node, result, coord), result, constant_fact=fact)


def _special(parser, token, arguments):
    from pcc.frontends.cpp.heap_allocation import declare_function
    from pcc.frontends.cpp.parser import Expression
    coord, (value, dtype) = token.coord, SPECIALS[token.value]
    _require_count(token, arguments, 1 if value == "nan" else 0)
    if arguments and not (isinstance(arguments[0].node, c_ast.Constant) and arguments[0].node.value == '""'):
        if dtype == "long double":
            raise CppDiagnostic("cpp.unsupported.nan-payload",
                                "'" + token.value + "' is implemented for an empty payload only", coord)
        text = parser._convert(parser._decay_array(arguments[0]), PointerType(ConstType("char")), coord)
        name = "nan" if dtype == "double" else "nanf"
        declare_function(parser, name, dtype, (PointerType(ConstType("char")),), coord)
        return _call(parser, name, [text], dtype, coord)
    fact = floating(dtype, floating_constants.special(value, dtype, parser.types), coord)
    return Expression(floating_constants.special_node(value, dtype, coord), dtype, constant_fact=fact)


def _prefetch(parser, token, arguments):
    coord = token.coord
    if not 1 <= len(arguments) <= 3:
        raise CppDiagnostic("cpp.no-matching-function", "'__builtin_prefetch' takes 1 to 3 arguments", coord)
    nodes = [parser._convert(arguments[0], PointerType(ConstType("void")), coord)]
    for argument, limit in zip(arguments[1:], (1, 3)):
        fact = converted_fact(parser._constant_fact(argument), "int", parser.types, coord)
        if fact.status != KNOWN or not 0 <= fact.value <= limit:
            raise CppDiagnostic("cpp.invalid-conversion",
                                "this option of '__builtin_prefetch' requires a constant from 0 to " + str(limit), coord)
        nodes.append(c_ast.Constant("int", str(fact.value), coord))
    return _call(parser, token.value, nodes, "void", coord)


def _memory(parser, token, arguments):
    """Convert once against the C++ signature, then use the C ABI owner."""
    _require_count(token, arguments, 3)
    callee = MEMORY[token.value]
    writable = PointerType("void")
    readable = PointerType(ConstType("void"))
    parameters = (
        readable if callee == "memcmp" else writable,
        "int" if callee == "memset" else readable,
        c_size_type_name(parser.types.target_triple),
    )
    nodes = [parser._convert(arg, target, token.coord)
             for arg, target in zip(arguments, parameters)]
    result = "int" if callee == "memcmp" else writable
    return _call(parser, callee, nodes, result, token.coord)


def _call(parser, name, nodes, result, coord):
    from pcc.frontends.cpp.parser import Expression
    call = c_ast.FuncCall(c_ast.ID(name, coord), c_ast.ExprList(nodes, coord), coord)
    fact = (not_constant(result, "a builtin with a side effect", coord) if name.startswith(("__atomic_", "__sync_")) or name in ENDS
            else unmodeled(result, "builtin constant evaluation is not implemented", coord))
    return Expression(call, result, constant_fact=fact)


def _cast(parser, node, dtype, coord):
    return c_ast.Cast(c_ast.Typename(None, [], parser._scalar_type(None, dtype, coord), coord), node, coord)


def _object(parser, token, argument, readable):
    """The address of the object, as a pointer rvalue, and the object's type."""
    argument = parser._decay_array(argument)
    dtype = unqualified(argument.dtype)
    pointee = dtype.pointee if pointer_type(dtype) else None
    held = unqualified(pointee) if pointee is not None else None
    supported = held is not None and (pointer_type(held) or parser.types.integral(held)
                                      or token.value.startswith(("__atomic_", "__sync_")) and is_enum_type(held)
                                      and "fetch" not in token.value)
    if held is not None and not supported and token.value.startswith(("__atomic_", "__sync_")) and held != "void":
        raise CppDiagnostic("cpp.unsupported.atomic-objects",
                            "atomic operations are implemented for integer, enumeration and pointer objects only", token.coord)
    if not supported:
        raise CppDiagnostic("cpp.invalid-conversion", "'" + token.value
                            + "' requires the address of an integer or pointer object", token.coord)
    if isinstance(pointee, ConstType) and not readable:
        raise CppDiagnostic("cpp.const-assignment", "'" + token.value + "' modifies a const object", token.coord)
    return argument.node, unqualified(pointee)


def _atomic(parser, token, arguments, operands):
    _require_count(token, arguments, len(operands) + 1)
    coord, name = token.coord, token.value
    address, dtype = _object(parser, token, arguments[0], name == "__atomic_load_n")
    if "fetch" in name and (pointer_type(dtype) or dtype == "bool"):
        raise CppDiagnostic("cpp.invalid-conversion", "'" + name + "' requires an integer object here", coord)
    target = {"v": dtype, "p": PointerType(dtype), "w": "bool", "o": "int"}
    nodes = [address] + [parser._convert(argument, target[kind], coord)
                         for argument, kind in zip(arguments[1:], operands)]
    if name != "__atomic_compare_exchange_n":
        return _call(parser, name, nodes, "void" if name == "__atomic_store_n" else dtype, coord)
    if pointer_type(dtype):
        for index, integer in enumerate((PointerType("unsigned long long"),) * 2 + ("unsigned long long",)):
            nodes[index] = _cast(parser, nodes[index], integer, coord)
    result = _call(parser, name, nodes, "bool", coord)
    result.node = _cast(parser, result.node, "bool", coord)
    return result


def _order(order, coord):
    return c_ast.Constant("int", str(order), coord)


def _sync(parser, token, arguments):
    """GCC manual, "Legacy __sync Built-in Functions". Arguments that follow the operands are ignored."""
    coord, name = token.coord, token.value
    operation, order = SYNC[name]
    count = 1 if name == "__sync_lock_release" else 2 if operation is not None else 3
    if len(arguments) < count:
        _require_count(token, arguments, count)
    address, dtype = _object(parser, token, arguments[0], False)
    if "fetch" in name and (pointer_type(dtype) or dtype == "bool"):
        raise CppDiagnostic("cpp.unsupported.atomic-objects", "'" + name + "' is implemented for integer objects only",
                            coord)
    nodes = [address] + [parser._convert(argument, dtype, coord) for argument in arguments[1:count]]
    if name == "__sync_lock_release":
        zero = c_ast.Constant("int", "0", coord)
        return _call(parser, operation, [address, _cast(parser, zero, dtype, coord), _order(order, coord)], "void", coord)
    if operation is not None:
        return _call(parser, operation, [*nodes, _order(order, coord)], dtype, coord)
    if pointer_type(dtype):
        integers = (PointerType("unsigned long long"), "unsigned long long", "unsigned long long")
        nodes = [_cast(parser, node, integer, coord) for node, integer in zip(nodes, integers)]
    result = _call(parser, name, nodes, "bool" if "bool" in name else dtype, coord)
    result.node = _cast(parser, result.node, unqualified(result.dtype), coord)
    return result


def _overflow(parser, token, arguments):
    coord = token.coord
    address, dtype = _object(parser, token, arguments[2], False)
    if pointer_type(dtype) or dtype == "bool":
        raise CppDiagnostic("cpp.invalid-conversion", "'" + token.value + "' requires the address of an integer",
                            coord)
    for argument in arguments[:2]:
        if not parser.types.integral(unqualified(argument.dtype)):
            raise CppDiagnostic("cpp.invalid-conversion", "'" + token.value + "' requires integer operands", coord)
        if unqualified(argument.dtype) != dtype:
            raise CppDiagnostic("cpp.unsupported.builtin-overflow",
                                "operands and result of different types are not implemented", coord)
    if parser.types.width(dtype) < 32:
        raise CppDiagnostic("cpp.unsupported.builtin-overflow",
                            "integer types narrower than 32 bits are not implemented", coord)
    nodes = [parser._convert(argument, dtype, coord) for argument in arguments[:2]] + [address]
    result = _call(parser, token.value, nodes, "bool", coord)
    result.node = _cast(parser, result.node, "bool", coord)
    return result
