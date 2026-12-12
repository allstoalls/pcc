"""Bounded compiler-owned Go unsafe.Offsetof, not unsafe.Pointer or a runtime ABI.

The backend's actual aggregate layout is authoritative for this admitted
pointer-free nonzero fixed-size subset.  Exclude all zero-sized fields,
embedded fields and runtime-bearing representations until Go's language
layout differences are explicitly qualified.  The operand is type-checked,
never evaluated, and the result is a constant uintptr.
"""
from pcc.frontends.go.diagnostics import GoDiagnostic, UnsupportedGo
from pcc.frontends.go.records import StructType, underlying
from pcc.frontends.go.syntax import scan
from pcc.frontends.go.types import ArrayType, FLOAT_TYPES, INTEGER_TYPES


def offsetof_only_import(units, filename, alias):
    """Whether the file's only unsafe members are direct Offsetof calls.

    A conservative lexical screen. False keeps every unowned member at the
    import frontier: the binder fails closed at each one it reaches, and the
    analyzer reports the import after the package's earlier blockers. The
    binder still proves exact file-scoped import identity, shadowing and
    field semantics at each call; no token is altered or executed.
    """
    for name, source in units:
        if name != filename:
            continue
        tokens = scan(source, filename, [])
        seen = False
        for index in range(len(tokens) - 1):
            if tokens[index].kind != "name" or tokens[index].text != alias:
                continue
            if tokens[index + 1].text != ".":
                continue
            if (index + 3 >= len(tokens)
                    or tokens[index + 2].text != "Offsetof"
                    or tokens[index + 3].text != "("):
                return False
            seen = True
        return seen
    return False


def _layout(dtype, token):
    """Use the exact shared TypeDesc owner, not host sizeof or guessed offsets."""
    from pcc.backend.self_backend_ir import TypeDesc
    dtype = underlying(dtype)
    if isinstance(dtype, str):
        if dtype == "bool":
            return TypeDesc("int", 1)
        if dtype in INTEGER_TYPES:
            return TypeDesc("int", INTEGER_TYPES[dtype][0])
        if dtype in FLOAT_TYPES:
            return TypeDesc("fp", 32 if dtype == "float32" else 64)
    if isinstance(dtype, ArrayType) and dtype.count > 0:
        return TypeDesc("array", count=dtype.count, elem=_layout(dtype.element, token))
    if isinstance(dtype, StructType) and dtype.fields and not any(
            field.embedded for field in dtype.fields):
        return TypeDesc("struct", fields=tuple(_layout(field.type, token) for field in dtype.fields))
    raise UnsupportedGo(token, 'go.unsupported.unsafe-operations',
                        "unsafe.Offsetof requires a nonzero pointer-free fixed record layout")


def resolve_offsetof(analyzer, expr, binding):
    if expr.value != "Offsetof" or len(expr.args) != 1 or expr.spread is not None:
        raise UnsupportedGo(binding.token, 'go.unsupported.unsafe-operations',
                            "package unsafe operations require pointer and layout semantics, which are not implemented")
    operand = expr.args[0]
    if operand.kind != "selector":
        raise GoDiagnostic(operand.token, "unsafe.Offsetof argument must select a struct field")
    source = operand.args[0]
    if source.kind == "call":
        # Package constants are checked before function signatures. Until
        # that ordering has a separate type-only owner, accept only local
        # body calls with already checked ordinary direct signatures.
        if analyzer.function is None or source.args or source.spread is not None:
            raise UnsupportedGo(operand.token, 'go.unsupported.unsafe-operations',
                                "unsafe.Offsetof call receiver requires an already checked zero-argument direct function")
        function = analyzer.direct_function(source.callee)
        if function is None or function.type_parameters or function.variadic:
            raise UnsupportedGo(operand.token, 'go.unsupported.unsafe-operations',
                                "unsafe.Offsetof call receiver requires an already checked zero-argument direct function")
    # Use the ordinary selector owner for access visibility, declaration
    # identity, type checking and field index. It does not emit code.
    analyzer.expression(operand)
    if operand.kind != "field" or len(operand.indices) != 1:
        raise GoDiagnostic(operand.token, "unsafe.Offsetof argument must select a struct field")
    record = operand.args[0]
    # Do not invent pointer or promoted-field semantics. Direct pointer
    # auto-dereference is already represented by the ordinary selector owner.
    base = record
    while base.kind == "field":
        base = base.args[0]
    if base.kind == "dereference":
        raise UnsupportedGo(operand.token, 'go.unsupported.unsafe-operations',
                            "unsafe.Offsetof pointer selectors are not implemented")
    dtype = underlying(record.type)
    if not isinstance(dtype, StructType):
        raise GoDiagnostic(operand.token, "unsafe.Offsetof argument must select a struct field")
    from pcc.frontends.go.sema import require_bounded_value_layout
    require_bounded_value_layout(dtype, operand.token)
    offset = _layout(dtype, operand.token).field_offset(operand.indices[0])
    binding.used = True
    # No receiver, call, field address or result object survives to lowering.
    # The ordinary constant lowering of uintptr emits only its integer value.
    expr.kind, expr.type, expr.constant = "integer", "uintptr", offset
    expr.value = str(offset)
    expr.args, expr.callee = [], None
