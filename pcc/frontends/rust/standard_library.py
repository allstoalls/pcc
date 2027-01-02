"""Primitive inherent methods backed by PCC Python.

Resolve the receiver's Rust type before choosing a native word width.
In particular, a count always returns u32, even on a u64 or usize.
"""
from .types import INTEGER_TYPES, RUST_U8, STATIC_STR, TupleType, TypeApplication, is_borrowed_str


_STR_METHODS = {
    "starts_with": "pcc_byte_prefix", "ends_with": "pcc_byte_suffix",
    "contains": "pcc_byte_find", "find": "pcc_byte_find", "rfind": "pcc_byte_rfind",
    "is_char_boundary": "pcc_utf8_boundary",
    "strip_prefix": "pcc_byte_prefix", "strip_suffix": "pcc_byte_suffix",
    "split_once": "pcc_byte_find", "rsplit_once": "pcc_byte_rfind",
    "split_at_checked": "pcc_utf8_boundary",
}


def str_method(checker, expr, callee, receiver, arguments):
    """Resolve byte offsets and borrowed subslices without widening their lifetime."""
    from .semantics import unify
    from .standard_enums import OPTION

    name = callee.value
    if name != "get" and name not in _STR_METHODS:
        return None
    if callee.type_arguments is not None or len(arguments) != 1:
        raise callee.token.error("str::" + name + " expects one value and no explicit type arguments")
    arg = arguments[0]
    if name == "get":
        if arg.kind != "range_argument":
            raise arg.token.error("str::get requires a byte range")
        for bound in arg.children:
            unify("usize", checker.expression(bound), bound.token)
    else:
        ty = checker.expression(arg)
        if name in ("is_char_boundary", "split_at_checked"):
            unify("usize", ty, arg.token)
        elif ty != STATIC_STR and not is_borrowed_str(ty):
            raise arg.token.error("str::" + name + " requires a borrowed str pattern")
    pair = name in ("split_once", "rsplit_once", "split_at_checked")
    piece = pair or name in ("get", "strip_prefix", "strip_suffix")
    if piece or name in ("find", "rfind"):
        checker.generics.ensure_standard_enum(OPTION.identity)
        item = receiver.ty if piece else "usize"
        if pair:
            item = TupleType((item, item))
        result = TypeApplication(OPTION.identity, (item,))
        # A named region here came from the already checked receiver.
        checker.valid_type(result, expr.token, semantic_regions=piece)
        expr.kind = "str_piece" if piece else "str_position"
    else:
        result = "bool"
        expr.kind = "str_predicate"
    expr.value = arg.value if name == "get" else name
    expr.children = [receiver, *arg.children] if name == "get" else [receiver, arg]
    expr.ty = result
    return result


def emit_str_method(lower, expr):
    from pcc.ir import stdlib_bindings
    from pcc.ir.compat import ir

    b = lower.builder
    args = []
    for child in expr.children:
        value = lower.expression(child)
        if b.block.is_terminated:
            return None
        if child.ty == "usize":
            args.append(value)
        else:
            args.extend(stdlib_bindings.span_values(b, value))
    data, size = args[:2]
    zero = ir.Constant(size.type, 0)
    second = None
    if isinstance(expr.value, tuple):
        has_start, has_end, inclusive = expr.value
        start = args[2] if has_start else zero
        end = args[-1] if has_end else size
        if inclusive:
            end = b.add(end, ir.Constant(size.type, 1))
        present = b.icmp_unsigned("<=", start, end)
        if inclusive:
            present = b.and_(present, b.icmp_unsigned("!=", end, zero))
        for bound in (start, end):
            ok = stdlib_bindings.call(lower.module, b, "pcc_utf8_boundary", [data, size, bound])
            present = b.and_(present, b.icmp_unsigned("!=", ok, zero))
    else:
        value = stdlib_bindings.call(lower.module, b, _STR_METHODS[expr.value], args)
        if expr.kind == "str_predicate":
            return b.icmp_signed(">=" if expr.value == "contains" else "!=", value, zero)
        if expr.value in ("split_once", "rsplit_once"):
            present = b.icmp_signed(">=", value, zero)
            start, end, second = zero, value, b.add(value, args[3])
        elif expr.value == "split_at_checked":
            present = b.icmp_signed("!=", value, zero)
            start, end, second = zero, args[2], args[2]
        elif expr.kind == "str_piece":
            present = b.icmp_signed("!=", value, zero)
            start, end = (args[3], size) if expr.value == "strip_prefix" else (zero, b.sub(size, args[3]))
        else:
            present = b.icmp_signed(">=", value, zero)
    storage = lower.temps[id(expr)]
    found, absent, done = (lower.function.append_basic_block("str." + label)
                           for label in ("some", "none", "done"))
    b.cbranch(present, found, absent)
    b.position_at_end(found)
    if expr.kind == "str_piece":
        piece = lower.temps[("str_piece", id(expr))]
        def field(parent, index):
            return b.gep(parent, [ir.Constant(ir.IntType(32), 0), ir.Constant(ir.IntType(32), index)])

        def store_view(slot, lo, hi):
            b.store(b.gep(data, [lo]), field(slot, 0))
            b.store(b.sub(hi, lo), field(slot, 1))

        if second is None:
            store_view(piece, start, end)
        else:
            store_view(field(piece, 0), start, end)
            store_view(field(piece, 1), second, size)
        value = b.load(piece)
    lower.enum_value(expr.ty, "Some", ((0, value),), storage)
    b.branch(done)
    b.position_at_end(absent)
    lower.enum_value(expr.ty, "None", (), storage)
    b.branch(done)
    b.position_at_end(done)
    return b.load(storage)

_WORD_METHODS = {
    "count_ones": "ones",
    "count_zeros": "zeros",
    "leading_zeros": "leading",
    "trailing_zeros": "trailing",
    "reverse_bits": "reverse",
    "swap_bytes": "swap",
    "rotate_left": "rotate_left",
    "rotate_right": "rotate_right",
}


def word_method(checker, expr, callee, owner, values, *, associated=False):
    from .semantics import unify

    if owner not in INTEGER_TYPES:
        return None
    name = callee.value[1] if associated else callee.value
    operation = _WORD_METHODS.get(name)
    if operation is None:
        return None
    if callee.type_arguments:
        raise callee.token.error(name + " is not generic (rustc E0107)")
    rotate = operation in ("rotate_left", "rotate_right")
    if len(values) != (2 if rotate else 1):
        raise callee.token.error("argument count mismatch for " + name + " (rustc E0061)")
    if associated:
        unify(owner, checker.expression(values[0]), callee.token)
    if rotate:
        unify("u32", checker.expression(values[1]), callee.token)
    result = "u32" if operation in ("ones", "zeros", "leading", "trailing") else owner
    expr.kind, expr.value, expr.children, expr.ty = "word_method", operation, values, result
    return result


_FLOAT_METHODS = {
    "abs": "fabs", "copysign": "copysign", "floor": "floor", "ceil": "ceil", "trunc": "trunc",
    "sqrt": "sqrt", "cbrt": "cbrt", "exp": "exp", "exp2": "exp2", "ln": "log", "log2": "log2",
    "log10": "log10", "ln_1p": "log1p", "exp_m1": "expm1", "hypot": "hypot", "powf": "pow",
    "sin": "sin", "cos": "cos", "tan": "tan", "asin": "asin", "acos": "acos", "atan": "atan",
    "atan2": "atan2", "sinh": "sinh", "cosh": "cosh", "tanh": "tanh", "asinh": "asinh",
    "acosh": "acosh", "atanh": "atanh",
}


def primitive_method(checker, expr, callee, owner, values, *, associated=False):
    from pcc.ir.stdlib_bindings import provider
    from .semantics import unify

    if associated and owner == "u8":
        if not checker.generics.unshadowed_primitive(owner, callee.token, allow_module=True):
            return None
        owner = RUST_U8
    if owner != "f64":
        return word_method(checker, expr, callee, owner, values, associated=associated)
    name = callee.value[1] if associated else callee.value
    symbol = _FLOAT_METHODS.get(name)
    if symbol is None:
        return None
    if callee.type_arguments:
        raise callee.token.error(name + " is not generic (rustc E0107)")
    if len(values) != len(provider(symbol).arguments):
        raise callee.token.error("argument count mismatch for " + name + " (rustc E0061)")
    if not associated:
        receiver = values[0]
        while receiver.kind in ("group", "unary"):
            receiver = receiver.children[0]
        if receiver.kind == "float" and not receiver.token.text.endswith("f64"):
            raise callee.token.error("ambiguous floating-point receiver (rustc E0689)")
    for value in values if associated else values[1:]:
        unify("f64", checker.expression(value), value.token)
    expr.kind, expr.value, expr.children, expr.ty = "float_method", symbol, values, "f64"
    return "f64"
