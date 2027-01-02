"""Go declarations and ABI adapters for PCC Python library functions.

Construct package declarations, not Go source. The ordinary name resolver
still owns file imports, visibility, shadowing, function values and calls.
"""
from dataclasses import dataclass

from pcc.ir import stdlib_bindings
from pcc.ir.compat import ir

from .diagnostics import GoDiagnostic
from .records import underlying
from .syntax import ArraySyntax, Expr, Function, Program, SliceSyntax, Stmt, Token
from .types import ArrayType, SliceType, is_string

BYTES = SliceType("uint8")


@dataclass(frozen=True)
class Binding:
    parameters: tuple
    result: str
    operation: str
    word: bool = False


def _math():
    functions = {}
    for name, symbol in (
        ("Abs", "fabs"), ("Sqrt", "sqrt"), ("Ceil", "ceil"), ("Floor", "floor"), ("Trunc", "trunc"),
        ("Sin", "sin"), ("Cos", "cos"), ("Tan", "tan"), ("Acos", "acos"), ("Asin", "asin"),
        ("Atan", "atan"), ("Atan2", "atan2"), ("Cbrt", "cbrt"), ("Copysign", "copysign"),
        ("Exp", "exp"), ("Exp2", "exp2"), ("Expm1", "expm1"), ("Log", "log"), ("Log10", "log10"),
        ("Log1p", "log1p"), ("Log2", "log2"), ("Hypot", "hypot"), ("Mod", "fmod"), ("Pow", "pow"),
        ("Sinh", "sinh"), ("Cosh", "cosh"), ("Tanh", "tanh"), ("Asinh", "asinh"),
        ("Acosh", "acosh"), ("Atanh", "atanh"), ("Erf", "erf"), ("Erfc", "erfc"),
    ):
        spec = stdlib_bindings.provider(symbol)
        functions[name] = Binding(("float64",) * len(spec.arguments), "float64", symbol)
    return functions


def _bits():
    functions = {}
    for suffix in ("", "8", "16", "32", "64"):
        dtype = "uint" + suffix
        for name, operation in (("Len", "len"), ("OnesCount", "ones"),
                                ("LeadingZeros", "leading"), ("TrailingZeros", "trailing")):
            functions[name + suffix] = Binding((dtype,), "int", operation, True)
        functions["Reverse" + suffix] = Binding((dtype,), dtype, "reverse", True)
        if suffix != "8":
            functions["ReverseBytes" + suffix] = Binding((dtype,), dtype, "swap", True)
        functions["RotateLeft" + suffix] = Binding((dtype, "int"), dtype, "rotate_left", True)
    return functions


PACKAGES = {
    "math": _math(),
    "math/bits": _bits(),
    "hash/crc32": {"ChecksumIEEE": Binding((BYTES,), "uint32", "pcc_zlib_crc32_update")},
}

# Untyped constants keep the precision of their declarations until the Go
# expression checker selects a type. All supported Go targets use 64-bit uint.
CONSTANTS = {
    "math": {
        "Pi": "3.14159265358979323846264338327950288419716939937510582097494459",
        "E": "2.71828182845904523536028747135266249775724709369995957496696763",
        "Sqrt2": "1.41421356237309504880168872420969807856967187537694807317667974",
    },
    "math/bits": {"UintSize": "64"},
    "hash/crc32": {"Size": "4", "IEEE": "0xedb88320"},
}


def package(path):
    declarations = PACKAGES.get(path)
    if declarations is None:
        return None

    def token(name):
        return Token("name", name, "<pcc:" + path + ">", 1, 1)

    functions = []
    for name, binding in declarations.items():
        params = [(token("_"), dtype) for dtype in binding.parameters]
        functions.append(Function(token(name), params, binding.result, [], declaration_only=True,
                                  library_binding=binding))
    constants = []
    for name, spelling in CONSTANTS.get(path, {}).items():
        kind = "float" if "." in spelling else "integer"
        value = Expr(kind, Token(kind, spelling, "<pcc:" + path + ">", 1, 1), spelling)
        constants.append(Stmt("const", token(name), names=[token(name)], exprs=[value], iota=0))
    return Program(token(path.split("/")[-1]), functions, constants)


def byte_argument(checker, arg):
    """An immutable, non-retained view for one read-only library call.

    A conversion of a string to []byte normally copies. Here there is no
    observer of a mutation or identity, even when the string contains NUL.
    Array literals use ordinary array layout and Go's checked keyed indices.
    """
    from .sema import coerce
    from .variadics import borrow

    if (arg.kind == "call" and arg.callee is not None and arg.callee.kind == "type"
            and isinstance(arg.callee.value, SliceSyntax) and len(arg.args) == 1 and arg.spread is None
            and checker.resolve_type(arg.callee.value, signature=True) == BYTES):
        value = arg.args[0]
        checker.expression(value)
        if value.type == "untyped string":
            coerce(value, "string")
        if not is_string(value.type):
            raise GoDiagnostic(value.token, "expected a string in byte conversion")
        kind = "library_string_bytes"
    elif arg.kind == "composite" and isinstance(arg.value, SliceSyntax):
        if checker.resolve_type(arg.value, signature=True) != BYTES:
            raise GoDiagnostic(arg.token, "expected []byte")
        arg.value = ArraySyntax(arg.token, None, arg.value.element)
        checker.expression(arg)
        value, kind = arg, "library_array_bytes"
    elif arg.kind == "slice" and not any(arg.slice_bounds):
        value = arg.args[0]
        checker.expression(value)
        dtype = underlying(value.type)
        if isinstance(dtype, ArrayType) and dtype.element == "uint8" and value.addressable:
            kind = "library_array_bytes"
        else:
            checker.expression(arg)
            coerce(arg, BYTES)
            borrow(arg)
            return arg
    else:
        checker.expression(arg)
        coerce(arg, BYTES)
        borrow(arg)
        return arg
    span = Expr(kind, arg.token, args=[value], type=BYTES, borrowed_slice=True)
    checker.function.temporaries.append(span)
    return span


def byte_view(lower, expr):
    from .unsafe_ops import store_descriptor

    b, value = lower.builder, expr.args[0]
    if expr.kind == "library_string_bytes":
        string = lower.expression(value)
        data, size = b.extract_value(string, 0), b.extract_value(string, 1)
    else:
        if value.addressable:
            address = lower.address(value)
        else:
            address = lower.temps[id(value)]
            b.store(lower.expression(value), address)
        data = b.bitcast(address, ir.IntType(8).as_pointer())
        size = ir.Constant(ir.IntType(64), underlying(value.type).count)
    return store_descriptor(lower, expr, (data, size, size), ir)


def emit_body(function, binding):
    """Make the adapter a normal Go function, also usable as a function value."""
    builder = ir.IRBuilder(function.append_basic_block("entry"))
    args = function.args
    if binding.parameters == (BYTES,):
        data = builder.extract_value(args[0], 0)
        length = builder.extract_value(args[0], 1)
        crc = stdlib_bindings.call(function.module, builder, binding.operation,
                                   [ir.Constant(ir.IntType(64), 0), data, length])
        result = builder.trunc(crc, function.function_type.return_type)
    elif binding.word:
        result = stdlib_bindings.word_call(function.module, builder, binding.operation, args[0],
                                            function.function_type.return_type, args[1] if len(args) > 1 else None)
    else:
        result = stdlib_bindings.call(function.module, builder, binding.operation, args)
    builder.ret(result)
