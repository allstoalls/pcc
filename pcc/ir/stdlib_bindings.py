"""Typed, language-independent entry points into the PCC Python runtime.

Frontends resolve names and check source types first. Only the physical
signature crosses this boundary. The current operations consume scalars or
borrow a caller's buffers for one call. An operation that
can retain a pointer, allocate a managed result or block needs its own
ownership and safepoint protocol before it can be added here.
"""
from dataclasses import dataclass

from pcc.ir.compat import ir


@dataclass(frozen=True)
class Provider:
    module: str
    symbol: str
    arguments: tuple[str, ...]
    result: str
    errors: str
    # The providers in this table are available in every program archive.
    # A restricted provider must name its exact supported triples.
    targets: tuple[str, ...] = ()
    allocates: bool = False
    blocks: bool = False


def _providers():
    table = {}

    def add(module, symbol, arguments, result, errors="none"):
        if symbol in table:
            raise ValueError("duplicate standard library provider: " + symbol)
        table[symbol] = Provider(module, symbol, arguments, result, errors)

    for name in ("sqrt", "fabs", "trunc", "floor", "ceil", "exp", "exp2", "log", "log2", "log10",
                 "sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh", "tanh", "asinh", "acosh",
                 "atanh", "log1p", "expm1", "cbrt", "erf", "erfc"):
        add("freestanding_libc_numeric", name, ("f64",), "f64", "floating-point")
    for name in ("atan2", "copysign", "hypot", "fmod", "pow"):
        add("freestanding_libc_numeric", name, ("f64", "f64"), "f64", "floating-point")
    for name, arity in (("ones", 1), ("len", 1), ("trailing", 2), ("swap", 2), ("reverse", 2), ("rotate", 3)):
        add("freestanding_bits", "pcc_bits_" + name, ("i64",) * arity, "i64")
    add("freestanding_crc32", "pcc_zlib_crc32_update", ("i64", "borrowed_bytes", "i64"), "i64")
    span = ("borrowed_bytes", "i64")
    writable = ("mutable_bytes", "i64")
    add("freestanding_mem_str", "pcc_buffer_capacity", ("i64",) * 4, "i64", "negative on overflow")
    add("freestanding_mem_str", "pcc_buffer_concat", writable + span * 2, "i64", "negative on overflow")
    add("freestanding_mem_str", "pcc_buffer_repeat", writable + span + ("i64",), "i64", "negative on overflow")
    add("freestanding_mem_str", "pcc_buffer_join", writable + span * 2, "i64", "negative on overflow")
    add("py_text_buffer", "pcc_utf8_replace", writable + span * 3 + ("i64",), "i64", "negative on overflow")
    add("freestanding_mem_str", "pcc_buffer_replace", writable + span * 3 + ("i64", "i64"), "i64",
        "negative on overflow")
    add("freestanding_mem_str", "pcc_byte_find_from", span * 2 + ("i64", "i64"), "i64")
    add("freestanding_mem_str", "pcc_buffer_move", writable + span, "i64")
    for name in ("fill", "reverse", "byteswap"):
        add("freestanding_mem_str", "pcc_buffer_" + name, writable + ("i64",), "void")
    add("freestanding_mem_str", "pcc_buffer_copy_strided", writable + span + ("i64", "i64"), "void")
    for name in ("compare", "prefix", "suffix", "find", "rfind", "occurrences"):
        add("freestanding_mem_str", "pcc_byte_" + name, span + span, "i64")
    for name in ("count", "index", "last_index"):
        add("freestanding_mem_str", "pcc_byte_" + name, span + ("i64",), "i64")
    for name in ("find", "rfind"):
        add("freestanding_mem_str", "pcc_units_" + name, span + span + ("i64",), "i64")
    for name in ("valid", "rune_count", "full_rune"):
        add("freestanding_text_units", "pcc_utf8_" + name, span, "i64")
    add("freestanding_text_units", "pcc_utf8_boundary", span + ("i64",), "i64")
    add("freestanding_text_units", "pcc_utf8_advance", span + ("i64", "i64"), "i64")
    add("freestanding_text_units", "pcc_utf8_rune_len", ("i64",), "i64")
    # A context and a table are memory of the caller, as the modules describe.
    context = ("mutable_bytes",)
    add("freestanding_digest", "pcc_digest_size", ("i64",), "i64", "0 for an unknown kind")
    add("freestanding_digest", "pcc_digest_init", context + ("i64",), "void")
    add("freestanding_digest", "pcc_digest_update", context + span, "void")
    add("freestanding_digest", "pcc_digest_final", context + ("mutable_bytes",), "i64")
    add("freestanding_digest", "pcc_hmac_init", context + ("i64",) + span, "void")
    add("freestanding_digest", "pcc_hmac_final", context + ("mutable_bytes",), "i64")
    add("freestanding_modular_power", "pcc_modular_power",
        context + ("borrowed_bytes",) + span + span, "i64", "-1 for an even modulus or a base that is not below it")
    integers, integer = "freestanding_integers", "pcc_integer_"
    for name in ("add", "subtract", "multiply"):
        add(integers, integer + name, writable + span * 2, "i64")
    add(integers, integer + "bitwise", writable + span * 2 + ("i64",), "i64")
    add(integers, integer + "divide", writable + span * 2 + ("i64",), "i64", "-1 for a division by zero")
    add(integers, integer + "shift", writable + span + ("i64",), "i64")
    add(integers, integer + "wrap", writable + span + ("i64", "i64"), "i64", "-1 for too little room")
    add(integers, integer + "compare", span * 2, "i64")
    add(integers, integer + "to_text", writable + span + ("i64",), "i64")
    add(integers, integer + "from_text", writable + span + ("i64",), "i64", "-1 for a byte that is no digit")
    add(integers, integer + "from_float", writable + ("f64",), "i64", "-1 for a number that is no integer")
    add(integers, integer + "to_float", span, "f64")
    for half, numbers in (("inflate", 1), ("deflate", 4)):
        module, name = "freestanding_" + half, "pcc_zlib_" + half
        add(module, name + "_open", context + ("i64",) * numbers, "i64", "negative, as in zlib")
        add(module, name + "_step", context + span + writable + ("i64",), "i64", "negative, as in zlib")
        add(module, name + "_close", context, "i64")
        add(module, name + "_dictionary", context + span, "i64", "negative, as in zlib")
    add("freestanding_inflate", "pcc_zlib_left", context + ("i64",), "i64")
    add("freestanding_inflate", "pcc_zlib_message", context + writable, "i64")
    hpack = "freestanding_hpack"
    add(hpack, "pcc_hpack_init", context + ("i64", "i64"), "i64", "-2 for too little memory")
    add(hpack, "pcc_hpack_resize", context + ("i64",), "i64")
    add(hpack, "pcc_hpack_decode", context + span + ("i64",) + writable, "i64", "-1 for bad input, -2 for little room")
    add(hpack, "pcc_hpack_encode", context + span + span + ("i64",) + writable, "i64", "-2 for little room")
    add(hpack, "pcc_hpack_decode_block", context + span + writable + writable, "i64",
        "-1 for bad input, -2 for a field without room, -3 for more fields than fit")
    add(hpack, "pcc_hpack_encode_block", context + span + span + writable, "i64", "-1 for bad sizes, -2 for little room")
    add(hpack, "pcc_hpack_huffman_size", span, "i64")
    add(hpack, "pcc_hpack_huffman_encode", span + writable, "i64", "-2 for little room")
    add(hpack, "pcc_hpack_huffman_decode", span + writable, "i64", "-1 for bad input, -2 for little room")
    add("freestanding_http1", "pcc_http_token", span, "i64")
    add("freestanding_http1", "pcc_http_field_value", span, "i64")
    add("freestanding_http1", "pcc_http1_fields", span + ("i64",) + writable, "i64", "negative for bad input")
    for name in ("request", "response"):
        add("freestanding_http1", "pcc_http1_" + name, span + writable, "i64", "negative for bad input")
    add("freestanding_http1", "pcc_http1_chunk", span + ("mutable_bytes",), "i64", "negative for bad input")
    add("freestanding_platform_files", "pcc_platform_path_status", ("borrowed_bytes", "i64", "mutable_bytes"), "i64",
        "the negative number of an error of the system")
    add("freestanding_platform_files", "pcc_platform_file_status", ("i64", "mutable_bytes"), "i64",
        "the negative number of an error of the system")
    for name in ("encode", "decode"):
        add("freestanding_uri", "pcc_percent_" + name, ("mutable_bytes",) + span + ("i64",), "i64")
    add("freestanding_uri", "pcc_path_normalize", ("mutable_bytes",) + span + ("i64", "i64"), "i64")
    add("freestanding_uri", "pcc_url_parse", ("mutable_bytes", "mutable_bytes") + writable + ("borrowed_bytes",) * 2, "i64",
        "negative for bad input")
    add("freestanding_text_columns", "pcc_character_columns", ("i64",), "i64")
    add("freestanding_text_columns", "pcc_units_columns", span, "i64")
    for name, args, result in (
        ("pcc_units_unit", ("borrowed_bytes", "i64"), "i64"),
        ("pcc_units_put", ("mutable_bytes", "i64", "i64"), "void"),
        ("pcc_units_utf8_size", ("borrowed_bytes", "i64"), "i64"),
        ("pcc_units_sequence", ("borrowed_bytes", "i64", "i64"), "i64"),
        ("pcc_utf8_unfinished", ("borrowed_bytes", "i64"), "i64"),
        ("pcc_units_digit", ("i64",), "i64"),
    ):
        add("freestanding_text_units", name, args, result)
    for name in ("to_utf8", "of_utf8", "to_bytes", "of_bytes", "swap", "of_hex", "to_hex_bytes"):
        count = 2 if name == "of_bytes" else 1
        result = "i64" if name in ("to_utf8", "of_utf8", "to_hex_bytes") else "void"
        add("freestanding_text_units", "pcc_units_" + name, ("mutable_bytes", "borrowed_bytes") + ("i64",) * count,
            result)
    return table


PROVIDERS = _providers()


def provider(symbol):
    found = PROVIDERS.get(symbol)
    if found is None:
        raise ValueError("unknown standard library provider: " + symbol)
    return found


def _ir_type(kind):
    if kind == "i64":
        return ir.IntType(64)
    if kind == "f64":
        return ir.DoubleType()
    if kind in ("borrowed_bytes", "mutable_bytes"):
        return ir.IntType(8).as_pointer()
    if kind == "void":
        return ir.VoidType()
    raise ValueError("unsupported standard library ABI type: " + kind)


def signature(spec):
    return ir.FunctionType(_ir_type(spec.result), [_ir_type(arg) for arg in spec.arguments])


def declare(module, symbol):
    """Create a checked external only when needed. Keep a link requirement
    on the module, so a user's same-named function cannot opt into the runtime.
    """
    spec = provider(symbol)
    if spec.targets and module.triple not in spec.targets:
        raise ValueError("no " + symbol + " provider for " + module.triple)
    if spec.blocks or spec.allocates:
        raise ValueError("standard library call needs a safepoint contract: " + symbol)
    expected = signature(spec)
    fn = module.globals.get(symbol)
    if fn is None:
        fn = ir.Function(module, expected, symbol)
    elif not isinstance(fn, ir.Function) or fn.function_type != expected or fn.blocks:
        raise ValueError("incompatible standard library definition or ABI: " + symbol)
    module.requires_stdlib_runtime = True
    return fn


def call(module, builder, symbol, arguments):
    if tuple(value.type for value in arguments) != signature(provider(symbol)).args:
        raise ValueError("wrong arguments for standard library provider: " + symbol)
    return builder.call(declare(module, symbol), arguments)


def unary_instruction(module, builder, symbol, value):
    """Use the target's single instruction for binary64 square root or floor.

    Some callers, including standalone object observers, have no C library.
    Check the same operation signature there before lowering the instruction.
    """
    spec = provider(symbol)
    if symbol not in ("sqrt", "floor") or (value.type,) != signature(spec).args:
        raise ValueError("invalid binary64 instruction: " + symbol)
    name = "llvm." + symbol + ".f64"
    fn = module.globals.get(name)
    if fn is None:
        fn = ir.Function(module, signature(spec), name)
    elif not isinstance(fn, ir.Function) or fn.function_type != signature(spec) or fn.blocks:
        raise ValueError("incompatible intrinsic ABI: " + name)
    return builder.call(fn, [value])


def span_values(builder, value):
    """Borrow a Go string, a slice's initialized prefix or a Rust str for one call."""
    return [builder.extract_value(value, 0), builder.extract_value(value, 1)]


def word_call(module, builder, operation, value, result_type, distance=None):
    """Adapt a bit pattern, independent of signedness, to the shared word ABI."""
    width = value.type.width
    if width not in (8, 16, 32, 64):
        raise ValueError("unsupported integer width for " + operation)
    i64 = ir.IntType(64)
    bits = ir.Constant(i64, width)
    x = value if width == 64 else builder.zext(value, i64)
    if operation in ("leading", "len"):
        result = call(module, builder, "pcc_bits_len", [x])
        if operation == "leading":
            result = builder.sub(bits, result)
    elif operation in ("ones", "zeros"):
        result = call(module, builder, "pcc_bits_ones", [x])
        if operation == "zeros":
            result = builder.sub(bits, result)
    elif operation in ("rotate_left", "rotate_right"):
        shift = distance if distance.type == i64 else builder.zext(distance, i64)
        if operation == "rotate_right":
            shift = builder.neg(shift)
        result = call(module, builder, "pcc_bits_rotate", [x, bits, shift])
    elif operation in ("swap", "reverse", "trailing"):
        result = call(module, builder, "pcc_bits_" + operation, [x, bits])
    else:
        raise ValueError("unknown word operation: " + operation)
    return result if result_type == i64 else builder.trunc(result, result_type)
