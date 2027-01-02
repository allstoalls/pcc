"""The compiler-owned package unsafe (https://go.dev/ref/spec#Package_unsafe).

Sizeof, Alignof and Offsetof are constants of the selected target. The other
operations keep the storage region of the pointer they start from: a value of
type unsafe.Pointer, a slice or a string made from one, all keep that storage
in the pointer flow proof (pointer_flow.py). A uintptr is an ordinary integer
and keeps nothing; only unsafe.Pointer(uintptr(p) + offset), written as one
expression, still refers to the storage of p.

There is no heap here yet. A slice made by Slice therefore stays in the
function that made it, and a string made over frame storage cannot leave it.
"""
from pcc.frontends.go.diagnostics import GoDiagnostic, UnsupportedGo
from pcc.frontends.go.records import StructType, underlying
from pcc.frontends.go.types import (
    ArrayType, PointerType, SliceType, UNSAFE_POINTER, integer_bounds, integer_signed,
    is_integer, is_pointer, is_string, is_unsafe_pointer, is_untyped_integer,
)
from pcc.frontends.go.unsafe_layout import layout


ARITY = {"Add": 2, "Alignof": 1, "Offsetof": 1, "Sizeof": 1, "Slice": 2, "SliceData": 1,
         "String": 2, "StringData": 1}


class PointerDeclaration:
    """The declaration of unsafe.Pointer, resolved by UnsafePackage."""
    type_parameters = ()


class UnsafePackage:
    """What an analyzer reads from an imported package; unsafe has no source."""
    package_path = "unsafe"

    def __init__(self):
        self.types = {"Pointer": PointerDeclaration()}
        self.functions = {}
        self.globals = {}

    def resolve_type_declaration(self, declaration, *, signature=False):
        return UNSAFE_POINTER


UNSAFE = UnsafePackage()


def reject_member_value(expr):
    """unsafe.X used as an operand, neither called nor a type."""
    if expr.value in ARITY:
        raise GoDiagnostic(expr.token, "unsafe." + expr.value + " (built-in) must be called")
    if expr.value in UNSAFE.types:
        raise GoDiagnostic(expr.token, "unsafe." + expr.value + " (type) is not an expression")
    raise GoDiagnostic(expr.token, "undefined: unsafe." + expr.value)


def check_call(analyzer, expr):
    """Type one call of an unsafe function and select its lowering kind."""
    name = expr.value
    if name not in ARITY:
        raise GoDiagnostic(expr.token, "undefined: unsafe." + name)
    if name in ("Sizeof", "Alignof", "Offsetof"):
        check_layout_constant(analyzer, expr, name)
        return
    values = analyzer.values(expr.args)
    check_arity(expr, name, values)
    {"Add": check_add, "Slice": check_slice, "SliceData": check_slice_data,
     "String": check_string, "StringData": check_string_data}[name](analyzer, expr, values)


def check_arity(expr, name, values):
    if len(values) != ARITY[name]:
        amount = "not enough" if len(values) < ARITY[name] else "too many"
        raise GoDiagnostic(expr.token, amount + " arguments for unsafe." + name)


def unevaluated(analyzer, expressions):
    """Type operands that are never evaluated, so they reserve no frame storage."""
    function = analyzer.function
    if function is None:
        return analyzer.values(expressions)
    temporaries, packs = len(function.temporaries), len(function.pack_sites)
    sites, payload = function.variadic_alloc_sites, function.variadic_frame_bytes
    values = analyzer.values(expressions)
    del function.temporaries[temporaries:]
    del function.pack_sites[packs:]
    function.variadic_alloc_sites, function.variadic_frame_bytes = sites, payload
    return values


def variable_size(dtype):
    """Whether the size of dtype depends on a type parameter."""
    from pcc.frontends.go.generics import TypeParameter
    if isinstance(dtype, TypeParameter):
        return True
    base = underlying(dtype)
    if isinstance(base, ArrayType):
        return variable_size(base.element)
    return isinstance(base, StructType) and any(variable_size(field.type) for field in base.fields)


def check_layout_constant(analyzer, expr, name):
    from pcc.frontends.go.sema import coerce, default_type, require_bounded_value_layout
    if name == "Offsetof":
        dtype, value = field_offset(analyzer, expr)
    else:
        values = unevaluated(analyzer, expr.args)
        check_arity(expr, name, values)
        operand = values[0]
        if operand.type in ("void", "untyped nil"):
            raise GoDiagnostic(operand.token, "unsafe." + name + " requires a value")
        coerce(operand, default_type(operand.type))
        dtype, value = operand.type, None
    expr.type, expr.args, expr.callee = "uintptr", [], None
    variable = analyzer.generics.variable_layouts
    if variable_size(dtype):
        # Such a call is not a constant (the same section). An instance has a
        # concrete type but keeps that rule, found again by source position.
        variable.add(expr.token)
        expr.kind = "generic_layout"
        return
    if value is None:
        require_bounded_value_layout(dtype, expr.token)
        described = layout(dtype, expr.token)
        value = described.slot_size if name == "Sizeof" else described.align
    # No operand survives to lowering, only the uintptr value.
    if expr.token in variable:
        expr.kind, expr.value = "generic_layout", value
    else:
        expr.kind, expr.constant, expr.value = "integer", value, str(value)


def field_offset(analyzer, expr):
    from pcc.frontends.go.sema import require_bounded_value_layout
    check_arity(expr, "Offsetof", expr.args)
    operand = expr.args[0]
    if operand.kind != "selector":
        raise GoDiagnostic(operand.token, "unsafe.Offsetof argument must select a struct field")
    source = operand.args[0]
    if source.kind == "call" and (analyzer.function is None or source.args or source.spread is not None):
        # Package constants are checked before function signatures, so only a
        # function body can ask for the result type of a call.
        raise UnsupportedGo(operand.token, 'go.unsupported.unsafe-operations',
                            "unsafe.Offsetof call receiver requires an already checked zero-argument direct function")
    if source.kind == "call":
        function = analyzer.direct_function(source.callee)
        if function is None or function.type_parameters or function.variadic:
            raise UnsupportedGo(operand.token, 'go.unsupported.unsafe-operations',
                                "unsafe.Offsetof call receiver requires an already checked zero-argument direct function")
    # The ordinary selector owns visibility, field identity and the implicit
    # dereference of a pointer to a record. It emits no code.
    unevaluated(analyzer, [operand])
    record = operand.args[0] if operand.kind == "field" else None
    if record is None or not isinstance(underlying(record.type), StructType):
        raise GoDiagnostic(operand.token, "unsafe.Offsetof argument must select a struct field")
    dtype = record.type
    if variable_size(dtype):
        return dtype, None
    require_bounded_value_layout(dtype, operand.token)
    return dtype, layout(dtype, operand.token).field_offset(operand.indices[0])


def check_length(expr, name, *, negative=False):
    """An integer, or an untyped constant that becomes an int."""
    from pcc.frontends.go.sema import coerce, integral_constant
    integral_constant(expr)
    if not is_integer(expr.type):
        raise GoDiagnostic(expr.token, "unsafe." + name + " length must be an integer")
    if expr.constant is not None:
        minimum, maximum = integer_bounds("int")
        if expr.constant < 0 and not negative:
            raise GoDiagnostic(expr.token, "unsafe." + name + " length must not be negative")
        if not minimum <= expr.constant <= maximum:
            raise GoDiagnostic(expr.token, "unsafe." + name + " length must be representable as int")
    coerce(expr, "int" if is_untyped_integer(expr.type) else expr.type)


def check_add(analyzer, expr, values):
    from pcc.frontends.go.sema import coerce
    pointer, length = values
    coerce(pointer, UNSAFE_POINTER)
    check_length(length, "Add", negative=True)
    expr.kind, expr.type, expr.args = "unsafe_add", UNSAFE_POINTER, values
    expr.pointer_depth = pointer.pointer_depth


def check_slice(analyzer, expr, values):
    pointer, length = values
    source = underlying(pointer.type)
    if not isinstance(source, PointerType):
        raise GoDiagnostic(pointer.token, "unsafe.Slice argument is not a pointer: " + str(pointer.type))
    check_length(length, "Slice")
    expr.kind, expr.type, expr.args = "unsafe_slice", SliceType(source.element), values
    expr.borrowed_slice = True
    if analyzer.function is not None:
        analyzer.function.temporaries.append(expr)


def check_slice_data(analyzer, expr, values):
    from pcc.frontends.go.variadics import borrow
    source = underlying(values[0].type)
    if not isinstance(source, SliceType):
        raise GoDiagnostic(values[0].token, "unsafe.SliceData argument is not a slice: " + str(values[0].type))
    borrow(values[0])
    expr.kind, expr.type, expr.args = "unsafe_slice_data", PointerType(source.element), values


def check_string(analyzer, expr, values):
    from pcc.frontends.go.sema import coerce
    pointer, length = values
    coerce(pointer, PointerType("uint8"))
    check_length(length, "String")
    expr.kind, expr.type, expr.args = "unsafe_string", "string", values
    if analyzer.function is not None:
        analyzer.function.temporaries.append(expr)


def check_string_data(analyzer, expr, values):
    from pcc.frontends.go.sema import coerce
    coerce(values[0], "string")
    expr.kind, expr.type, expr.args = "unsafe_string_data", PointerType("uint8"), values


def holds_reference(dtype):
    """Whether stored bytes of dtype contain a reference to other storage."""
    base = underlying(dtype)
    if isinstance(base, ArrayType):
        return holds_reference(base.element)
    if isinstance(base, StructType):
        return any(holds_reference(field.type) for field in base.fields)
    return is_string(base) or is_pointer(base)


def arithmetic_base(expr):
    """The p of uintptr(p), uintptr(p) + x, uintptr(p) - x or uintptr(p) &^ x.

    https://pkg.go.dev/unsafe#Pointer, pattern 3: conversion and arithmetic
    must appear in one expression. An address read back from a variable, and
    a sum of two addresses, have no single source and keep no storage.
    """
    if expr.kind == "call" and expr.symbol is None and len(expr.args) == 1:
        source = expr.args[0]
        if is_unsafe_pointer(source.type):
            return source
        return arithmetic_base(source) if underlying(source.type) == "uintptr" else None
    if expr.kind == "binary" and expr.value in ("+", "-", "&^"):
        left, right = [arithmetic_base(item) for item in expr.args]
        if left is None:
            return right if expr.value == "+" else None
        return left if right is None else None
    return None


def check_conversion(expr, source, target):
    """*T, unsafe.Pointer and uintptr, in the four admitted directions."""
    from pcc.frontends.go.sema import coerce
    if source.type == "untyped nil" and is_unsafe_pointer(target):
        coerce(source, target)
    elif not (is_unsafe_pointer(target) and (is_pointer(source.type) or underlying(source.type) == "uintptr") or
              is_unsafe_pointer(source.type) and (is_pointer(target) or underlying(target) == "uintptr")):
        raise GoDiagnostic(expr.token, f"invalid conversion from {source.type} to {target}")
    for dtype in (source.type, target):
        pointed = underlying(dtype)
        if isinstance(pointed, PointerType) and holds_reference(pointed.element):
            raise UnsupportedGo(expr.token, 'go.unsupported.unsafe-operations',
                                "unsafe access to storage that holds a string or a pointer requires "
                                "reference provenance, which is not implemented")
    if is_unsafe_pointer(target) and underlying(source.type) == "uintptr":
        expr.unsafe_base = arithmetic_base(source)
    expr.type = target
    expr.pointer_depth, expr.pointer_nonnull = source.pointer_depth, source.pointer_nonnull


def lower_pointer_conversion(lower, value, target, ir):
    """Between addresses and integers the bits never change."""
    pointer_source = isinstance(value.type, ir.PointerType)
    if isinstance(target, ir.PointerType):
        return (lower.builder.bitcast if pointer_source else lower.builder.inttoptr)(value, target)
    return lower.builder.ptrtoint(value, target)


def word_operand(lower, expr, ir):
    """An integer operand as one 64-bit word; its sign is kept."""
    value = lower.expression(expr)
    if value.type.width == 64:
        return value
    extend = lower.builder.sext if integer_signed(expr.type) else lower.builder.zext
    return extend(value, ir.IntType(64))


def require_panic_target(lower, expr):
    if not lower.builtin_io.owned:
        raise UnsupportedGo(expr.token, 'go.unsupported.builtin-io',
                            'unsafe length and slice bounds checks require owned Linux, Apple arm64 or wasm64 panic support')


def panic_unless(lower, condition, name, report):
    failed = lower.function.append_basic_block(name + "_bad")
    ready = lower.function.append_basic_block(name + "_ready")
    lower.builder.cbranch(condition, ready, failed)
    lower.builder.position_at_end(failed)
    report()
    lower.builder.position_at_end(ready)


def check_extent(lower, expr, pointer, length, size, ir):
    """The run-time checks of runtime/unsafe.go, before any memory is reached.

    The length must not be negative, and length*size bytes must fit between
    the pointer and the end of the address space, which also fails for a nil
    pointer with a nonzero length. Dividing the space avoids the overflow.
    """
    from pcc.frontends.go.runtime_provider import RuntimeErrorValue
    require_panic_target(lower, expr)
    b, word = lower.builder, ir.IntType(64)
    zero = ir.Constant(word, 0)
    name = "unsafe." + ("String" if expr.kind == "unsafe_string" else "Slice")
    is_nil = b.icmp_unsigned("==", pointer, ir.Constant(pointer.type, None))
    nonnegative = b.icmp_signed(">=", length, zero)

    def report(text):
        return lambda: lower.builtin_io.runtime_panic(RuntimeErrorValue(name, name + ": " + text))

    panic_unless(lower, nonnegative, "unsafe_length", report("len out of range"))
    nil_extent = b.and_(is_nil, b.icmp_unsigned("!=", length, zero))
    panic_unless(lower, b.not_(nil_extent), "unsafe_nil", report("ptr is nil and len is not zero"))
    if size:
        # A nil pointer has length zero here, so an empty space is correct.
        space = b.sub(zero, b.ptrtoint(pointer, word))
        limit = space if size == 1 else b.udiv(space, ir.Constant(word, size))
        panic_unless(lower, b.icmp_unsigned("<=", length, limit), "unsafe_extent", report("len out of range"))


def store_descriptor(lower, expr, words, ir):
    """Build a string or slice value from its words in its own frame slot."""
    slot, index = lower.temps[id(expr)], ir.IntType(32)
    for position, value in enumerate(words):
        lower.builder.store(value, lower.builder.gep(slot, [ir.Constant(index, 0), ir.Constant(index, position)]))
    return lower.builder.load(slot)


def lower_expression(lower, expr, ir):
    if expr.kind == "generic_layout":
        return ir.Constant(ir.IntType(64), expr.value)
    if expr.kind == "unsafe_add":
        pointer = lower.expression(expr.args[0])
        return lower.builder.gep(pointer, [word_operand(lower, expr.args[1], ir)])
    if expr.kind in ("unsafe_slice_data", "unsafe_string_data"):
        return lower.builder.extract_value(lower.expression(expr.args[0]), 0)
    pointer = lower.expression(expr.args[0])
    length = word_operand(lower, expr.args[1], ir)
    size = layout(underlying(expr.args[0].type).element, expr.token).slot_size
    check_extent(lower, expr, pointer, length, size, ir)
    return store_descriptor(lower, expr, (pointer, length) if expr.kind == "unsafe_string"
                            else (pointer, length, length), ir)


def lower_slice_view(lower, expr, ir):
    """s[low:high] of a borrowed slice: the same storage, a checked window."""
    require_panic_target(lower, expr)
    b, word = lower.builder, ir.IntType(64)
    span = lower.expression(expr.args[0])
    operands = iter(expr.args[1:])
    bounds = [next(operands) if present else None for present in expr.slice_bounds[:2]]
    low, high = [None if operand is None else word_operand(lower, operand, ir) for operand in bounds]
    signed = [operand is not None and integer_signed(operand.type) for operand in bounds]
    data, length, capacity = [b.extract_value(span, index) for index in range(3)]
    panic = lower.builtin_io.string_bounds_panic
    if high is not None:
        extent = b"length" if expr.args[0].kind == "library_array_bytes" else b"capacity"
        panic_unless(lower, b.icmp_unsigned("<=", high, capacity), "slice_high",
                     lambda: panic(high, capacity, signed=signed[1], mode="slice_high", extent=extent))
    else:
        high = length
    if low is None:
        return store_descriptor(lower, expr, (data, high, capacity), ir)
    panic_unless(lower, b.icmp_unsigned("<=", low, high), "slice_low",
                 lambda: panic(low, high, signed=signed[0], mode="slice_low"))
    return store_descriptor(lower, expr, (lower.span_element_address(data, expr.type.element, low),
                                          b.sub(high, low), b.sub(capacity, low)), ir)
