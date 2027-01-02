"""Primitive inherent methods backed by PCC Python.

Resolve the receiver's Rust type before choosing a native word width.
In particular, a count always returns u32, even on a u64 or usize.
"""
from .types import INTEGER_TYPES, RUST_U8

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
