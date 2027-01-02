"""Go declarations and ABI adapters for PCC Python library functions.

Construct package declarations, not Go source. The ordinary name resolver
still owns file imports, visibility, shadowing, function values and calls.
"""
from dataclasses import dataclass

from pcc.ir import stdlib_bindings
from pcc.ir.compat import ir

from .diagnostics import GoDiagnostic, UnsupportedGo
from .records import underlying
from .syntax import ArraySyntax, Expr, Function, Program, SliceSyntax, Stmt, Token
from .types import Results, SliceType, is_string

BYTES = SliceType("uint8")


@dataclass(frozen=True)
class Binding:
    parameters: tuple
    result: object
    operation: str
    word: bool = False
    borrows_first: bool = False
    owned_text: bool = False

    @property
    def borrows_bytes(self):
        return self.borrows_first and self.parameters[0] == BYTES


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


def _search(dtype):
    functions = {}
    for name, operation, result in (
        ("Index", "find", "int"), ("LastIndex", "rfind", "int"),
        ("Compare", "compare", "int"), ("Contains", "find", "bool"),
        ("HasPrefix", "prefix", "bool"), ("HasSuffix", "suffix", "bool"),
        ("Count", "occurrences", "int"),
    ):
        functions[name] = Binding((dtype, dtype), result, "pcc_byte_" + operation)
    for name, operation in (("IndexByte", "index"), ("LastIndexByte", "last_index")):
        functions[name] = Binding((dtype, "uint8"), "int", "pcc_byte_" + operation)
    if dtype == BYTES:
        functions["Equal"] = Binding((dtype, dtype), "bool", "pcc_byte_compare")
    else:
        for name, parameters, operation in (
            ("Join", (SliceType("string"), "string"), "pcc_buffer_join"),
            ("Repeat", ("string", "int"), "pcc_buffer_repeat"),
            ("Clone", ("string",), "pcc_buffer_repeat"),
            ("Replace", ("string", "string", "string", "int"), "pcc_utf8_replace"),
            ("ReplaceAll", ("string", "string", "string"), "pcc_utf8_replace"),
        ):
            functions[name] = Binding(parameters, "string", operation, owned_text=True)
    for side in ("Prefix", "Suffix"):
        symbol = "pcc_byte_" + side.lower()
        functions["Trim" + side] = Binding((dtype, dtype), dtype, symbol, borrows_first=True)
        functions["Cut" + side] = Binding((dtype, dtype), Results((dtype, "bool")), symbol,
                                          borrows_first=True)
    functions["Cut"] = Binding((dtype, dtype), Results((dtype, dtype, "bool")), "pcc_byte_find",
                               borrows_first=True)
    return functions


def _utf8():
    functions = {}
    for name, operation, result in (
        ("Valid", "valid", "bool"), ("RuneCount", "rune_count", "int"), ("FullRune", "full_rune", "bool")
    ):
        for dtype, suffix in ((BYTES, ""), ("string", "String" if name == "Valid" else "InString")):
            functions[name + suffix] = Binding((dtype,), result, "pcc_utf8_" + operation)
    functions["RuneLen"] = Binding(("int32",), "int", "pcc_utf8_rune_len")
    functions["ValidRune"] = Binding(("int32",), "bool", "pcc_utf8_rune_len")
    return functions


PACKAGES = {
    "math": _math(),
    "math/bits": _bits(),
    "strings": _search("string"),
    "bytes": _search(BYTES),
    "unicode/utf8": _utf8(),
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
    "unicode/utf8": {"RuneError": "65533", "RuneSelf": "128", "MaxRune": "1114111", "UTFMax": "4"},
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
    else:
        checker.expression(arg)
        coerce(arg, BYTES)
        borrow(arg)
        return arg
    span = Expr(kind, arg.token, args=[value], type=BYTES, borrowed_slice=True)
    checker.function.temporaries.append(span)
    return span


def check_copy(checker, expr):
    """copy into borrowed bytes from another byte window or a string."""
    from .sema import coerce
    from .variadics import borrow

    if len(expr.args) != 2 or expr.spread is not None or checker.function is None:
        raise GoDiagnostic(expr.token, "copy requires a destination and a source")
    dst, src = expr.args
    if dst.kind == "composite" and isinstance(dst.value, SliceSyntax):
        dst = byte_argument(checker, dst)
    else:
        checker.expression(dst)
        if underlying(dst.type) != BYTES:
            raise GoDiagnostic(dst.token, "copy destination requires []byte")
        borrow(dst)
    if ((src.kind == "composite" and isinstance(src.value, SliceSyntax))
            or (src.kind == "call" and src.callee is not None and isinstance(src.callee.value, SliceSyntax))):
        src = byte_argument(checker, src)
    else:
        checker.expression(src)
        if src.type == "untyped string":
            coerce(src, "string")
        if underlying(src.type) == BYTES:
            borrow(src)
        elif not is_string(src.type):
            raise GoDiagnostic(src.token, "copy source requires []byte or string")
    expr.args, expr.kind, expr.type = [dst, src], "buffer_copy", "int"


def check_byte_call(checker, expr, function):
    from .sema import coerce

    types = function.library_binding.parameters
    if len(expr.args) != len(types) or checker.function is None:
        raise GoDiagnostic(expr.token, "argument count mismatch for " + function.token.text)
    for index, (arg, dtype) in enumerate(zip(expr.args, types)):
        if dtype == BYTES:
            expr.args[index] = byte_argument(checker, arg)
        else:
            checker.expression(arg)
            coerce(arg, dtype)
    expr.type, expr.symbol = function.result, function
    if function.library_binding.borrows_bytes:
        source = expr.args[0]
        if source.kind == "library_string_bytes":
            raise UnsupportedGo(source.token, "go.unsupported.slice-storage",
                                "writable cut results require independently backed bytes")
        expr.borrowed_slice = function.result == BYTES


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


def _cut(builder, function, binding, args, match):
    """Return views of the original input. A missed bytes.Cut has a nil tail."""
    data, size, _, width = args
    i32, i64 = ir.IntType(32), ir.IntType(64)
    zero = ir.Constant(i64, 0)
    slot = builder.alloca(function.function_type.return_type)
    capacity = builder.extract_value(function.args[0], 2) if binding.borrows_bytes else None

    def store(value, *indices):
        builder.store(value, builder.gep(slot, [ir.Constant(i32, i) for i in (0, *indices)]))

    if binding.operation == "pcc_byte_find":
        found = builder.icmp_signed(">=", match, zero)
        after = builder.select(found, builder.add(match, width), size)
        store(data, 0, 0)
        store(builder.select(found, match, size), 0, 1)
        tail = builder.gep(data, [after])
        if capacity is not None:
            store(capacity, 0, 2)
            tail = builder.select(found, tail, ir.Constant(data.type, None))
            store(builder.select(found, builder.sub(capacity, after), zero), 1, 2)
        store(tail, 1, 0)
        store(builder.sub(size, after), 1, 1)
        store(found, 2)
    else:
        found = builder.icmp_signed("!=", match, zero)
        removed = builder.select(found, width, zero)
        if binding.operation == "pcc_byte_prefix":
            data = builder.gep(data, [removed])
            if capacity is not None:
                capacity = builder.sub(capacity, removed)
        path = (0,) if isinstance(binding.result, Results) else ()
        store(data, *path, 0)
        store(builder.sub(size, removed), *path, 1)
        if capacity is not None:
            store(capacity, *path, 2)
        if path:
            store(found, 1)
    return builder.load(slot)


def _text_body(builder, function, binding):
    """Go counts the gaps around runes for an empty pattern, even for []byte."""
    module = function.module
    i64 = ir.IntType(64)
    zero = ir.Constant(i64, 0)
    args = []
    for dtype, argument in zip(binding.parameters, function.args):
        if dtype in (BYTES, "string"):
            args.extend(stdlib_bindings.span_values(builder, argument))
        elif dtype == "uint8":
            args.append(builder.zext(argument, i64))
        else:
            args.append(builder.sext(argument, i64))
    op = binding.operation
    if op == "pcc_byte_occurrences":
        empty = function.append_basic_block("empty")
        search = function.append_basic_block("search")
        builder.cbranch(builder.icmp_unsigned("==", args[3], zero), empty, search)
        builder.position_at_end(empty)
        count = stdlib_bindings.call(module, builder, "pcc_utf8_rune_count", args[:2])
        builder.ret(builder.add(count, ir.Constant(i64, 1)))
        builder.position_at_end(search)
    value = stdlib_bindings.call(module, builder, op, args)
    if binding.result in ("string", BYTES) or isinstance(binding.result, Results):
        return _cut(builder, function, binding, args, value)
    if binding.result != "bool":
        return value
    if op in ("pcc_byte_find", "pcc_utf8_rune_len"):
        return builder.icmp_signed(">=", value, zero)
    return builder.icmp_signed("==" if op == "pcc_byte_compare" else "!=", value, zero)


def emit_body(function, binding):
    """Make the adapter a normal Go function, also usable as a function value."""
    builder = ir.IRBuilder(function.append_basic_block("entry"))
    args = function.args
    if binding.operation == "pcc_zlib_crc32_update":
        data = builder.extract_value(args[0], 0)
        length = builder.extract_value(args[0], 1)
        crc = stdlib_bindings.call(function.module, builder, binding.operation,
                                   [ir.Constant(ir.IntType(64), 0), data, length])
        result = builder.trunc(crc, function.function_type.return_type)
    elif binding.operation.startswith(("pcc_byte_", "pcc_utf8_")):
        result = _text_body(builder, function, binding)
    elif binding.word:
        result = stdlib_bindings.word_call(function.module, builder, binding.operation, args[0],
                                            function.function_type.return_type, args[1] if len(args) > 1 else None)
    else:
        result = stdlib_bindings.call(function.module, builder, binding.operation, args)
    builder.ret(result)
