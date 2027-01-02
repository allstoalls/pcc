"""Typed Go scalar semantics, independent of IR construction.

Go int is 64-bit on this frontend's admitted targets, not a Python integer.
Untyped constants are evaluated exactly before representability checks. Heap,
concurrency and recoverable-panic operations are explicit capability gaps.
"""

from copy import copy
from dataclasses import dataclass, replace
from fractions import Fraction
import re
import unicodedata

from pcc.frontends.go.diagnostics import UnsupportedGo
from pcc.frontends.go.unsafe_ops import (
    UNSAFE, check_call as check_unsafe_call, check_conversion as check_unsafe_conversion, reject_member_value,
)
from pcc.frontends.go.variadics import (borrow as borrow_span, checked_span as require_variadic_element,
                                        check_call as check_variadic_call, reserve as reserve_span)
from pcc.frontends.go.branches import Branches, unlabeled
from pcc.frontends.go.callables import CallableType, CallableTemplate, callable_signature, require_callable_abi
from pcc.frontends.go.interface_methods import (
    basic_interface, interface_type, method_set, require_implements,
)
from pcc.frontends.go.interface_values import (
    boxed_interface_plan, interface_storage_plan, nil_interface_plan, transferred_interface_plan,
)
from pcc.frontends.go.managed_objects import (
    FixedByteExtent, bounded_stack_string_result, byte_backing_plan, value_plan,
)
from pcc.frontends.go.generics import GenericSession, TypeParameter, comparable, contains_parameter, is_byte_sequence_parameter
from pcc.frontends.go.syntax import (
    ArraySyntax, ChannelSyntax, Expr, Function, FunctionTypeSyntax, GoDiagnostic, InterfaceMethodSyntax,
    InterfaceSyntax, MapSyntax, PointerSyntax, SliceSyntax, Stmt, StructSyntax, TypeDeclaration,
    TypeInstantiationSyntax, TypeName,
)
from pcc.frontends.go.records import (
    DefinedType, Field, InterfaceMethod, InterfaceType, MethodSignature, NativeFunctionBinding, StructType,
    underlying, is_named, same_underlying,
)
from pcc.frontends.go.types import (
    ArrayType, PointerType, Results, SliceType, TYPE_NAMES, result_types, integer_bits, integer_bounds, integer_signed, is_integer, is_pointer, is_string,
    is_error_interface, is_float, is_numeric, is_untyped_integer, round_float,
    is_unsafe_pointer, same_underlying_ignoring_tags,
)


PREDECLARED_FUNCTIONS = frozenset(
    "append cap clear close complex copy delete imag len make max min new "
    "panic print println real recover".split()
)
PREDECLARED = PREDECLARED_FUNCTIONS | frozenset(
    "true false nil iota error any comparable float32 float64 complex64 complex128".split()
) | frozenset(TYPE_NAMES)
MAX_SHIFT_COUNT = (1 << 64) - 1
MAX_CONSTANT_BITS = 4096


@dataclass(eq=False)
class Symbol:
    token: object
    type: str | None
    constant: object = None
    declaration: object = None
    resolving: bool = False
    resolved: bool = True
    used: bool = False
    parameter: bool = False
    package_variable: bool = False
    initializer: object = None
    abi_symbol: str = ""
    iota: int | None = None
    depth: int = 0
    iteration_binding: bool = False
    variadic_formal: bool = False
    # The owned runtime object a //go:linkname directive bound, if any.
    linkname: object = None
    # cmd/compile object symbol ("importpath.name"), its //go:linkname, and
    # the variable whose storage this declaration shares after the link.
    object_name: str = ""
    link_directive: object = None
    link_storage: object = None
    static_option_catalog_proof: object = None
    static_catalog_copy: object = None
    # A local slice made by package unsafe over storage it does not own.
    borrowed_slice: bool = False


def integer_literal(expr):
    text = str(expr.value)
    patterns = (
        (r"0[xX]_?[0-9a-fA-F](?:_?[0-9a-fA-F])*", 16),
        (r"0[bB]_?[01](?:_?[01])*", 2),
        (r"0[oO]_?[0-7](?:_?[0-7])*", 8),
        (r"0(?:_?[0-7])+", 8),
        (r"(?:0|[1-9](?:_?[0-9])*)", 10),
    )
    for pattern, base in patterns:
        if re.fullmatch(pattern, text):
            digits = text.replace("_", "")
            if base in (2, 16) or (base == 8 and digits[:2].lower() == "0o"):
                digits = digits[2:]
            value = 0
            for char in digits:
                value = value * base + int(char, base)
                if value.bit_length() > MAX_CONSTANT_BITS:
                    raise UnsupportedGo(expr.token, 'go.unsupported.limit-constant-precision', "integer constant exceeds implementation precision limit (4096 bits)")
            return value
    raise GoDiagnostic(expr.token, "invalid or unsupported integer literal " + repr(text))


DECIMAL = r"[0-9](?:_?[0-9])*"
HEXADECIMAL = r"[0-9a-fA-F](?:_?[0-9a-fA-F])*"
DECIMAL_FLOAT = re.compile(
    rf"(?P<whole>{DECIMAL})\.(?P<fraction>{DECIMAL})?(?:[eE](?P<exponent>[+-]?{DECIMAL}))?"
    rf"|(?P<whole2>{DECIMAL})[eE](?P<exponent2>[+-]?{DECIMAL})"
    rf"|\.(?P<fraction3>{DECIMAL})(?:[eE](?P<exponent3>[+-]?{DECIMAL}))?")
HEX_FLOAT = re.compile(
    rf"0[xX](?:_?(?P<whole>{HEXADECIMAL})\.(?P<fraction>{HEXADECIMAL})?|_?(?P<whole2>{HEXADECIMAL})"
    rf"|\.(?P<fraction3>{HEXADECIMAL}))[pP](?P<exponent>[+-]?{DECIMAL})")
# Exponents beyond this bound exceed the exact-constant budget below anyway.
MAX_FLOAT_EXPONENT = 4 * MAX_CONSTANT_BITS


def check_constant_precision(value, token):
    """Untyped float constants are exact rationals within the integer budget."""
    if isinstance(value, Fraction) and max(abs(value.numerator).bit_length(),
                                            value.denominator.bit_length()) > MAX_CONSTANT_BITS:
        raise UnsupportedGo(token, 'go.unsupported.limit-constant-precision',
                            "constant exceeds implementation precision limit (4096 bits)")


def float_literal(expr):
    """https://go.dev/ref/spec#Floating-point_literals, as an exact rational."""
    text = str(expr.value)
    match = DECIMAL_FLOAT.fullmatch(text)
    base, scale = 10, 10
    if match is None:
        match, base, scale = HEX_FLOAT.fullmatch(text), 16, 2
    if match is None:
        raise GoDiagnostic(expr.token, "invalid floating-point literal " + repr(text))
    groups = match.groupdict()
    whole = groups.get("whole") or groups.get("whole2") or ""
    fraction = groups.get("fraction") or groups.get("fraction3") or ""
    exponent = groups.get("exponent") or groups.get("exponent2") or groups.get("exponent3") or "0"
    whole, fraction = whole.replace("_", ""), fraction.replace("_", "")
    exponent = int(exponent.replace("_", ""))
    if abs(exponent) > MAX_FLOAT_EXPONENT or len(whole) + len(fraction) > MAX_CONSTANT_BITS:
        raise UnsupportedGo(expr.token, 'go.unsupported.limit-constant-precision',
                            "constant exceeds implementation precision limit (4096 bits)")
    mantissa = int(whole + fraction or "0", base)
    # A hexadecimal fraction digit is four binary places.
    places = len(fraction) * (4 if base == 16 else 1)
    value = Fraction(mantissa) * Fraction(scale) ** (exponent - places)
    check_constant_precision(value, expr.token)
    return value


def integral_constant(expr):
    """An untyped float constant with an integer value used where Go wants an
    integer constant (index, shift operand) becomes that untyped integer."""
    if expr.type == "untyped float" and expr.constant is not None and expr.constant.denominator == 1:
        expr.type, expr.constant = "untyped int", int(expr.constant)


def constant_kind(dtype):
    return ("untyped int", "untyped rune", "untyped float").index(dtype)


def is_boolean(dtype):
    return underlying(dtype) in ("bool", "untyped bool")


def check_array_count(token, count):
    if count > 4096:
        raise UnsupportedGo(token, 'go.unsupported.limit-array-elements',
                            "array exceeds implementation limit (4096 elements)")


def checked_array_type(token, count, element, *, layout_only=False):
    """Abstract elements are opaque; every concrete instance rechecks layout.

    Value-record elements reuse the existing aggregate ABI. Their entire
    storage closure is checked even for an empty array or an unused result;
    an array cannot hide a pointer/interface/slice-bearing record. The layout
    of pointer slots is known even when their storage would need GC roots.
    """
    if not isinstance(element, TypeParameter):
        if is_pointer(element) and not layout_only:
            raise UnsupportedGo(token, 'go.unsupported.pointer-storage',
                                "pointer-bearing arrays require aggregate lifetime/storage analysis")
        if isinstance(underlying(element), ArrayType) or is_string(element):
            raise UnsupportedGo(token, 'go.unsupported.array-element-types',
                                "nested arrays and string-element arrays are not implemented")
        if (not isinstance(underlying(element), StructType) and not is_pointer(element) and
                not is_numeric(element) and not is_boolean(element)):
            raise UnsupportedGo(token, 'go.unsupported.array-element-types',
                                "arrays require scalar or admitted value-record elements")
    check_array_count(token, count)
    result = ArrayType(count, element)
    require_bounded_value_layout(result, token)
    if isinstance(underlying(element), StructType):
        require_value_type(element, token, declaration=layout_only)
    return result


def require_bounded_value_layout(dtype, token):
    """Bound expanded values and retained element types without expanding them.

    Keep the existing 4096-slot record budget (including record nodes), and
    multiply it through arrays. Counting only the outer array length would
    otherwise admit arbitrarily large arrays of records containing arrays.
    Empty arrays still retain their element type in semantic checks and IR, so
    charge it once even when they have no runtime storage. Memoize by identity
    rather than structural hashing, which would itself expand a shared DAG.
    Storage eligibility is checked separately, including zero-sized elements.
    """
    costs = {}

    def slots(value):
        value = underlying(value)
        key = id(value)
        if key in costs:
            return costs[key]
        if isinstance(value, ArrayType):
            count = max(1, value.count) * slots(value.element)
        elif isinstance(value, StructType):
            count = 1
            for field in value.fields:
                count += slots(field.type)
                if count > 4096:
                    break
        else:
            count = 1
        if count > 4096:
            raise UnsupportedGo(token, 'go.unsupported.limit-record-layout',
                                "record layout exceeds implementation limit (4096 scalar slots)")
        costs[key] = count
        return count

    slots(dtype)


def default_type(dtype):
    return {"untyped int": "int", "untyped rune": "int32", "untyped float": "float64",
            "untyped bool": "bool", "untyped string": "string"}.get(dtype, dtype)


def has_evaluated_call(expr):
    """Typed constant builtins/conversions do not count as runtime calls.

    Receive expressions are not admitted by this frontend. Do not skip calls
    hidden in a method receiver, array initializer, conversion or index.
    """
    if expr.constant is not None:
        return False
    if expr.kind == "indirect_call" or expr.kind == "call" and expr.symbol is not None:
        return True
    if expr.kind in ("minmax", "variadic_len", "variadic_cap", "generic_sequence_len"):
        # A nonconstant builtin invocation counts for the array len/cap
        # unevaluated-operand rule, even when its inputs are only variables.
        return True
    return (any(has_evaluated_call(arg) for arg in expr.args) or
            (expr.receiver is not None and has_evaluated_call(expr.receiver)))


def check_representable(expr):
    if expr.constant is None:
        return
    if is_float(expr.type):
        # Typed float constants are rounded to their type; untyped ones stay exact.
        value = Fraction(expr.constant)
        check_constant_precision(value, expr.token)
        if expr.type != "untyped float":
            value = round_float(value, expr.type)
            if value is None:
                raise GoDiagnostic(expr.token, f"constant overflows {expr.type}")
        expr.constant = value
        return
    if is_integer(expr.type):
        if abs(expr.constant).bit_length() > MAX_CONSTANT_BITS:
            raise UnsupportedGo(expr.token, 'go.unsupported.limit-constant-precision', "constant exceeds implementation precision limit (4096 bits)")
        if not is_untyped_integer(expr.type):
            minimum, maximum = integer_bounds(expr.type)
            if not minimum <= expr.constant <= maximum:
                raise GoDiagnostic(expr.token, f"constant overflows {expr.type}")


def coerce(expr, dtype):
    if interface_type(dtype) is not None:
        # Only the existing exact Error() string domain has nil-only transport.
        # An equivalent basic declaration does not admit any concrete payload.
        if is_error_interface(dtype) and (expr.type == "untyped nil" or is_error_interface(expr.type)):
            expr.type = dtype
            return
        if expr.type == "untyped nil":
            plan = nil_interface_plan(dtype)
            message = "general interface values require an owned runtime storage contract"
        elif interface_type(expr.type) is not None:
            plan = transferred_interface_plan(expr.type, dtype, expr.token)
            message = "interface conversion requires preserved dynamic identity and runtime storage support"
        else:
            if expr.type == "void":
                raise GoDiagnostic(expr.token, "void function call used as a value")
            if contains_parameter(expr.type):
                require_implements(expr.type, dtype, expr.token)
                raise UnsupportedGo(expr.token, 'go.unsupported.generic-boundaries',
                                    "type-parameter boxing requires abstract dynamic-value checking")
            source_type = default_type(expr.type)
            if source_type != expr.type:
                coerce(expr, source_type)
            plan = boxed_interface_plan(expr.type, dtype, expr.token)
            label = "error" if is_error_interface(dtype) else "interface"
            message = "concrete " + label + " values require interface boxing and runtime identity support"
        failure = UnsupportedGo(expr.token, 'go.unsupported.interface-types', message)
        failure.managed_plan = plan
        raise failure
    if expr.type == "untyped nil":
        if not (is_pointer(dtype) or isinstance(underlying(dtype), (CallableType, SliceType))):
            raise GoDiagnostic(expr.token, "cannot use untyped nil as " + str(dtype))
        expr.type = dtype
        expr.borrowed_slice = isinstance(underlying(dtype), SliceType)
        return
    if expr.type == dtype:
        check_representable(expr)
        return
    if expr.type == "untyped float" and is_integer(dtype) and expr.constant is not None:
        if expr.constant.denominator != 1:
            raise GoDiagnostic(expr.token, f"constant {float(expr.constant)!r} truncated to integer {dtype}")
        expr.type, expr.constant = dtype, int(expr.constant)
        check_representable(expr)
        return
    if (is_untyped_integer(expr.type) or expr.type == "untyped float") and is_float(dtype):
        if expr.constant is None and expr.kind == "binary" and expr.value in ("<<", ">>"):
            raise GoDiagnostic(expr.args[0].token, f"shifted operand has type {dtype} and must be integer")
        expr.type = dtype
        if expr.constant is None and expr.kind in ("unary", "binary") and expr.value not in ("<<", ">>"):
            for argument in expr.args:
                if argument.type in ("untyped int", "untyped rune", "untyped float"):
                    coerce(argument, dtype)
        check_representable(expr)
        return
    if ((is_untyped_integer(expr.type) and is_integer(dtype)) or
            (expr.type == "untyped bool" and is_boolean(dtype)) or
            (expr.type == "untyped string" and is_string(dtype))):
        expr.type = dtype
        # Nonconstant shifts with an untyped left operand acquire their type
        # from the surrounding assignment/conversion/expression, before shift.
        if expr.constant is None and is_integer(dtype) and expr.kind in ("unary", "binary"):
            arguments = expr.args[:1] if expr.value in ("<<", ">>") else expr.args
            for argument in arguments:
                if is_untyped_integer(argument.type):
                    coerce(argument, dtype)
        check_representable(expr)
        return
    if same_underlying(expr.type, dtype) and not (is_named(expr.type) and is_named(dtype)):
        expr.type = dtype
        return
    raise GoDiagnostic(expr.token, f"cannot use {expr.type} as {dtype}")


def fixed_blank_padding(dtype):
    """Only nonempty byte arrays and pure blank-field record trees."""
    # Nominal records may share subtrees. Memoize by node identity so a
    # repeated child never multiplies the traversal, and reject unresolved or
    # cyclic layouts rather than inferring that they contain no references.
    checked, active = {}, set()

    def visit(value):
        base = underlying(value)
        if isinstance(base, ArrayType):
            return base.element == "uint8" and base.count > 0
        if not isinstance(base, StructType) or not base.fields:
            return False
        key = id(base)
        if key in checked:
            return checked[key]
        if key in active:
            return False
        active.add(key)
        result = all(field.name == "_" and not field.embedded and visit(field.type)
                     for field in base.fields)
        active.remove(key)
        checked[key] = result
        return result

    return visit(dtype)


def require_value_type(dtype, token, *, declaration=False):
    """Separate complete semantic metadata from currently admitted storage.

    Declaration-only basic interfaces have no allocation or IR representation.
    Signature-only shapes must pass the same recursive storage checks before
    entering an emitted signature, variable or temporary, including empty arrays.
    """
    if isinstance(dtype, Results):
        for item in dtype.elements:
            require_value_type(item, token)
        return
    if interface_type(dtype) is not None:
        if not declaration and not is_error_interface(dtype):
            failure = UnsupportedGo(token, 'go.unsupported.interface-types',
                                    "general interface values require an owned runtime storage contract")
            failure.managed_plan = interface_storage_plan(dtype)
            raise failure
        return
    base = underlying(dtype)
    if isinstance(base, CallableType):
        if not declaration:
            require_callable_abi(base, token)
        return
    if isinstance(base, SliceType):
        raise UnsupportedGo(token, 'go.unsupported.slice-storage',
                            "signature slice identity does not supply slice storage")
    if isinstance(base, ArrayType):
        checked_array_type(token, base.count, base.element, layout_only=declaration)
    elif isinstance(base, PointerType):
        if callable_signature(base.element) is not None:
            raise UnsupportedGo(token, 'go.unsupported.function-values',
                                'pointer-addressed function storage has not been qualified')
        if interface_type(base.element) is not None:
            raise UnsupportedGo(token, 'go.unsupported.interface-types',
                                "pointers to interface storage require a runtime storage contract")
        if is_pointer(base.element):
            raise UnsupportedGo(token, 'go.unsupported.pointer-storage',
                                "pointer-bearing pointees require a recursive lifetime/storage contract")
        require_value_type(base.element, token, declaration=declaration)
    elif isinstance(base, StructType):
        # Bound shared record/empty-array type graphs before recursively
        # revisiting their storage closures or constructing expanded IR types.
        require_bounded_value_layout(base, token)
        for field in base.fields:
            if not declaration and callable_signature(field.type) is not None:
                raise UnsupportedGo(token, 'go.unsupported.function-values',
                                    'function-valued record storage is not implemented')
            if not declaration and is_pointer(field.type):
                raise UnsupportedGo(token, 'go.unsupported.pointer-storage',
                                    "pointer-bearing records require aggregate lifetime/storage analysis")
            if interface_type(field.type) is not None:
                raise UnsupportedGo(token, 'go.unsupported.interface-types',
                                    "interface-bearing records require a runtime storage contract")
            if declaration and isinstance(underlying(field.type), SliceType):
                # The slice header has a fixed layout independent of backing storage.
                continue
            require_value_type(field.type, token, declaration=declaration)


def validate_value_types(program, *, source_only=False, managed_scalar_execution=False):
    """Last semantic boundary over emitted carriers, excluding type declarations."""
    seen = set()
    scalar_owner = None
    byte_owner = None
    count_fallback = None
    byte_equal = None

    def storage(dtype, token):
        if (scalar_owner is not None and dtype == SliceType(getattr(scalar_owner, "element", "uintptr")) or
                byte_owner is not None and dtype == SliceType("uint8")):
            return
        require_value_type(dtype, token)

    def expression(expr):
        if expr is None or id(expr) in seen:
            return
        seen.add(id(expr))
        if byte_equal is not None and expr is byte_equal.equality:
            if expr.kind != "managed_byte_equal" or expr.type != "bool":
                raise UnsupportedGo(expr.token, 'go.unsupported.slice-storage', "unproved Equal source fusion")
            for index, conversion in enumerate(expr.args):
                if (conversion.kind != "managed_equal_conversion" or conversion.type != "string"
                        or len(conversion.args) != 1 or conversion.args[0].type != SliceType("uint8")
                        or conversion.args[0].symbol is not byte_equal.function.parameters[index]):
                    raise UnsupportedGo(expr.token, 'go.unsupported.slice-storage', "unproved Equal full-byte operand")
            return
        if count_fallback is not None and expr is count_fallback.range_expr:
            if expr.kind != "managed_count_range" or expr.type != SliceType("uint8"):
                raise UnsupportedGo(expr.token, 'go.unsupported.slice-storage', "unproved Count fallback range")
            return
        # A type operand denotes metadata, not an evaluated value.
        if getattr(expr, 'variadic_use', False):
            # Marked only at a specific borrow consumer, not on general loads.
            borrow_span(expr)
        elif expr.borrowed_slice:
            require_value_type(underlying(expr.type).element, expr.token)
        elif (expr.kind == "call" and isinstance(expr.type, Results) and expr.symbol is not None
              and expr.symbol.library_binding is not None and expr.symbol.library_binding.borrows_bytes):
            # Only byte views borrow the first argument. Other fields are values.
            for item in expr.type.elements:
                storage(item.element if isinstance(item, SliceType) else item, expr.token)
        elif expr.kind != "type" and not (
                source_only and expr.kind in {
                    "static_catalog_range", "static_catalog_index", "static_catalog_copy_value",
                }):
            storage(expr.type, expr.token)
        for child in expr.args:
            expression(child)
        expression(expr.receiver)
        expression(expr.callee)

    def statement(stmt):
        for symbol in stmt.symbols:
            if not (symbol.borrowed_slice or source_only and (symbol.static_catalog_copy is not None
                                     or symbol.package_variable and symbol.static_option_catalog_proof is not None)):
                storage(symbol.type, symbol.token)
        for expr in stmt.exprs + stmt.targets:
            expression(expr)
        for child in stmt.body + (stmt.otherwise or []) + stmt.cases:
            statement(child)
        if stmt.init is not None:
            statement(stmt.init)
        if stmt.post is not None:
            statement(stmt.post)

    for function in program.functions:
        if source_only and function.byte_append_summary is not None:
            continue  # The proved helper carries no admitted slice value.
        scalar_owner = (function.scalar_slice_owner_proof if source_only else
                        (function.scalar_slice_owner_proof or function.scalar_slice_consumer_proof)
                        if managed_scalar_execution else None)
        byte_owner = function.bounded_byte_proof if source_only else None
        count_fallback = function.managed_count_fallback
        byte_equal = function.managed_byte_equal
        for i, (_, dtype) in enumerate(function.params):
            if function.library_binding is not None:
                continue  # Exact signature checked against the compiler-owned declaration.
            if function.variadic and i == len(function.params)-1:
                require_variadic_element(dtype, function.token)
            elif not ((count_fallback is not None and i == 0 or byte_equal is not None and i < 2)
                      and dtype == SliceType("uint8")) and (
                    (function.native_byte_compare_binding is None and function.native_count_binding is None)
                    or dtype != SliceType("uint8")):
                require_value_type(dtype, function.token)
        if function.library_binding is None or not function.library_binding.borrows_bytes:
            storage(function.result, function.token)
        for symbol in function.locals + function.result_symbols:
            if (byte_equal is not None and any(symbol is formal for formal in function.parameters)
                    and symbol.type == SliceType("uint8")):
                continue
            if (count_fallback is not None and function.parameters
                    and symbol is function.parameters[0] and symbol.type == SliceType("uint8")):
                continue
            if symbol.variadic_formal:
                require_variadic_element(symbol.type, symbol.token)
            elif symbol.borrowed_slice:
                require_value_type(underlying(symbol.type).element, symbol.token)
            elif not (source_only and symbol.static_catalog_copy is not None):
                storage(symbol.type, symbol.token)
        for expr in function.temporaries:
            expression(expr)
        for stmt in function.body:
            statement(stmt)
    scalar_owner = byte_owner = count_fallback = byte_equal = None
    for declaration in program.variables:
        statement(declaration)


def validate_containment_cycles(declarations):
    """Aliases may anchor signature names, never infinitely expand a value.

    Pointers and interface method signatures break memory containment. Interface
    embeddings have their own completion walk in resolve_interface; method
    signatures must not be confused with those embedding edges.
    """
    complete, active = set(), set()

    def visit(dtype, token):
        if not isinstance(dtype, (DefinedType, ArrayType, StructType)):
            return
        identity = id(dtype)
        if identity in active:
            raise GoDiagnostic(token, "invalid recursive type or alias cycle")
        if identity in complete:
            return
        active.add(identity)
        if isinstance(dtype, DefinedType):
            if dtype.underlying is None:
                raise AssertionError("uncompleted Go declaration reached containment checking")
            visit(dtype.underlying, token)
        elif isinstance(dtype, ArrayType):
            visit(dtype.element, token)
        else:
            for field in dtype.fields:
                visit(field.type, token)
        active.remove(identity)
        complete.add(identity)

    for declaration in declarations:
        visit(declaration.resolved, declaration.token)


def linkname_object(target):
    """Split a //go:linkname target into (import path, name) as cmd/link names
    symbols: the first dot after the last slash. (None, target) has no path."""
    slash = target.rfind("/")
    dot = target.find(".", slash + 1)
    if dot <= 0:
        return None, target
    return target[:dot], target[dot + 1:]


def check_init_declaration(function):
    """Go specification, Package initialization, with gc's wording and positions."""
    if function.type_parameters:
        raise GoDiagnostic(function.type_parameters[0][0], "func init must have no type parameters")
    if function.params or function.result != "void":
        raise GoDiagnostic(function.token, "func init must have no arguments and no return values")
    if function.declaration_only:
        raise GoDiagnostic(function.token, "func init must have a body")


class Analyzer:
    def __init__(self, program, *, imports=None, require_main=True, package_path=None, generics=None,
                 source_only=False, native_functions=None, prove_scalar_slice_owners=False,
                 static_option_catalogs=(), bounded_byte_callers=(), managed_scalar_execution=False,
                 managed_byte_binding=None, managed_byte_consumer=False,
                 managed_compare_binding=None, managed_compare_consumer=False,
                 native_cmpstring_binding=None, native_count_bindings=None, managed_count_consumer=False,
                 managed_count_fallback=None, managed_byte_equal=None):
        self.program = program
        self.imports = imports or {}
        self.dot_imports = {}
        self.require_main = require_main
        self.package_path = package_path
        self.generics = generics if generics is not None else GenericSession()
        self.source_only = source_only
        if source_only and managed_scalar_execution:
            raise ValueError("managed scalar execution is not a source-only probe")
        self.managed_scalar_execution = managed_scalar_execution
        self.managed_byte_binding = managed_byte_binding
        self.managed_compare_binding = managed_compare_binding
        self.native_cmpstring_binding = native_cmpstring_binding
        self.native_count_bindings = native_count_bindings or {}
        self.managed_count_fallback = managed_count_fallback
        self.managed_byte_equal = managed_byte_equal
        if managed_byte_equal is not None:
            from pcc.frontends.go.byte_equal import ByteEqualProof, checked_byte_equal
            if (type(managed_byte_equal) is not ByteEqualProof or package_path != "internal/bytealg"
                    or not any(fn is managed_byte_equal.function for fn in program.functions)
                    or managed_byte_equal.compare != managed_compare_binding
                    or managed_byte_consumer):
                raise ValueError("Equal requires its exact original ordinary source and Compare owner")
            verified_equal = checked_byte_equal(program, managed_byte_equal.original, managed_byte_equal.compare_source,
                managed_byte_equal.assembly, target=managed_byte_equal.target, compare=managed_byte_equal.compare)
            if verified_equal.function is not managed_byte_equal.function or verified_equal.equality is not managed_byte_equal.equality:
                raise ValueError("Equal proof does not identify its exact parsed equality")
        if managed_count_fallback is not None:
            from pcc.frontends.go.native_byte_count import CountFallbackProof, BYTEALG_PACKAGE, checked_count_fallback
            if (type(managed_count_fallback) is not CountFallbackProof or package_path != BYTEALG_PACKAGE
                    or not any(fn is managed_count_fallback.function for fn in program.functions)
                    or managed_count_consumer or managed_byte_consumer):
                raise ValueError("Count fallback requires its exact original ordinary function")
            verified = checked_count_fallback(program, managed_count_fallback.original,
                                              managed_count_fallback.assembly, target=managed_count_fallback.target)
            if verified.function is not managed_count_fallback.function or verified.range_expr is not managed_count_fallback.range_expr:
                raise ValueError("Count fallback proof does not identify its exact parsed range")
        if managed_count_consumer and (not managed_byte_consumer or managed_compare_consumer or self.native_count_bindings):
            raise ValueError("managed Count consumer requires its explicit ordinary component")
        if managed_compare_consumer and (not managed_byte_consumer or managed_compare_binding is not None):
            raise ValueError("managed compare consumer requires the explicit ordinary component")
        if managed_byte_consumer and (not managed_scalar_execution or managed_byte_binding is not None):
            raise ValueError("managed byte consumer requires the explicit ordinary component")
        self.scalar_slice_consumers = {}
        self.scalar_slice_owners = {}
        self.bounded_byte_callers = {}
        if bounded_byte_callers and not source_only:
            raise ValueError("bounded byte caller metadata is source-only")
        if bounded_byte_callers:
            from pcc.frontends.go.slice_proof import BoundedByteCallerRequest, bounded_byte_caller_from_source
            seen_callers = set()
            for request in bounded_byte_callers:
                if (type(request) is not BoundedByteCallerRequest
                        or any(type(value) is not str or not value for value in (request.function, request.local))
                        or request.function in seen_callers):
                    raise ValueError("invalid or repeated bounded byte caller source request")
                seen_callers.add(request.function)
                proof = bounded_byte_caller_from_source(program, request)
                if proof is not None:
                    self.bounded_byte_callers[request.function] = proof
        self.static_option_catalogs = {}
        self.static_catalog_writes = {}
        self.static_catalog_places = {}
        self.static_catalog_copy_token = None
        self.static_catalog_copy_catalog = None
        self.static_catalog_copy_fields = {}
        if static_option_catalogs and not source_only:
            raise ValueError("static option catalog metadata is source-only")
        if static_option_catalogs:
            from pcc.frontends.go.slice_proof import StaticOptionCatalogRequest, bounded_static_option_builder
            seen_catalogs = set()
            for request in static_option_catalogs:
                if (type(request) is not StaticOptionCatalogRequest or
                        any(type(name) is not str or not name for name in (request.slot, request.builder, request.level)) or
                        request.slot in seen_catalogs):
                    raise ValueError("invalid or repeated static option source request")
                seen_catalogs.add(request.slot)
                proof = bounded_static_option_builder(program, request.builder, request.slot, request.level)
                if proof is not None:
                    self.static_option_catalogs[request.slot] = proof
                    self.static_catalog_writes.update({id(site.statement): (request.slot, site)
                                                       for site in proof.writes})
        if (source_only and prove_scalar_slice_owners) or managed_scalar_execution:
            from pcc.frontends.go.slice_proof import scalar_slice_owner_group
            from .standard_library import PACKAGES
            self.scalar_slice_owners = scalar_slice_owner_group(
                program, library_imports=PACKAGES if managed_scalar_execution and require_main else ()) or {}
        if managed_scalar_execution:
            from pcc.frontends.go.slice_proof import scalar_slice_consumer, scalar_byte_compare_consumer
            for function in program.functions:
                if function.token.text not in self.scalar_slice_owners:
                    if managed_count_consumer:
                        from pcc.frontends.go.byte_count_group import scalar_byte_count_consumer
                        proof = scalar_byte_count_consumer(function)
                    elif managed_compare_consumer:
                        proof = scalar_byte_compare_consumer(function)
                    else:
                        proof = scalar_slice_consumer(function, element="uint8" if managed_byte_consumer else "uintptr")
                    if proof is not None:
                        self.scalar_slice_consumers[function.token.text] = proof
        self.linkname_exports = {}
        self.native_functions = native_functions or {}
        self.bound_native_functions = {}
        self.type_bindings = {}
        self.abstract_function = False
        self.functions = {}
        # Go specification, Package initialization: init declares no
        # identifier. Declaration (source) order, across files as presented.
        self.init_functions = []
        self.static_procedures = []
        self.types = {}
        self.declarations_by_identity = {}
        self.globals = {}
        self.scopes = []
        self.function = None
        self.loop_depth = 0
        self.break_depth = 0
        self.allowed_fallthrough = None
        self.iota = None
        self.type_depth = 0
        self.pointer_type_depth = 0
        self.interface_signature_depth = 0
        self.type_stack = []
        self.iteration_binding = False

    def analyze(self):
        from pcc.frontends.go.lowering import function_symbol

        for declaration in self.program.types:
            self.check_name(declaration.token)
            name = declaration.token.text
            if name == "init":
                raise GoDiagnostic(declaration.token, "init is reserved for package initialization function declarations")
            if name != "_" and name in self.types:
                raise GoDiagnostic(declaration.token, "duplicate package declaration " + name)
            # A blank type declares no source binding, but its RHS must still
            # pass the same resolution, cycle and capability checks below.
            # Distinct definition objects retain nominal identity; aliases
            # instead keep their canonical target without reserving "_".
            if name != "_":
                self.types[name] = declaration
            if not declaration.alias and not declaration.type_parameters:
                self.define_type_identity(declaration)
        for index, function in enumerate(self.program.functions):
            if function.receiver is not None:
                continue
            self.check_name(function.token)
            function.abi_symbol = function_symbol(function.token.text, self.package_path)
            name = function.token.text
            function.object_name = (self.package_path or "main") + "." + name
            if name == "_":
                # Blank functions have no source binding, but their signatures
                # and bodies still pass every ordinary check below. Give each
                # declaration a distinct owner for generics, pointer flow and
                # IR; the suffix cannot collide with a hex-encoded Go name.
                function.abi_symbol += "_blank_" + str(index)
                continue
            if name == "init":
                # Any number of init functions, never bound to a name. The
                # suffix cannot collide with a hex-encoded Go name.
                check_init_declaration(function)
                function.abi_symbol += "_init_" + str(len(self.init_functions))
                self.init_functions.append(function)
                continue
            if name in self.functions or name in self.types:
                raise GoDiagnostic(function.token, "duplicate package declaration " + name)
            self.functions[name] = function
        for declaration in self.program.constants + self.program.variables:
            if declaration.exprs and len(declaration.names) != len(declaration.exprs):
                raise GoDiagnostic(declaration.token, "constant declaration count mismatch")
            for index, token in enumerate(declaration.names):
                expr = declaration.exprs[index] if declaration.exprs else None
                self.check_name(token)
                if token.text == "_" and declaration.kind != "const":
                    raise UnsupportedGo(token, 'go.unsupported.blank-package-variables', "blank package variables are not supported")
                if token.text == "init":
                    raise GoDiagnostic(token, "package name init is reserved for init function declarations")
                if token.text in self.globals or token.text in self.functions or token.text in self.types:
                    raise GoDiagnostic(token, "duplicate package declaration " + token.text)
                symbol = Symbol(token, declaration.type, declaration=expr, resolved=False,
                                package_variable=declaration.kind == "var",
                                abi_symbol=function_symbol(token.text, self.package_path), iota=declaration.iota,
                                object_name=(self.package_path or "main") + "." + token.text)
                if token.text != "_":
                    self.globals[token.text] = symbol
                declaration.symbols.append(symbol)
        # The package block spans every source file. An import's file-block
        # name may not collide with any package declaration, including one in
        # a sibling file (Go specification: Declarations and scope).
        package_names = set(self.functions) | set(self.globals) | set(self.types)
        for file_imports in self.imports.values():
            for alias, binding in file_imports.items():
                if alias in package_names:
                    raise GoDiagnostic(binding.token, "import name conflicts with package declaration: " + alias)
        self.prepare_dot_imports(package_names)
        for declaration in self.program.types:
            if declaration.type_parameters:
                self.prepare_callable_template(declaration)
            else:
                self.resolve_type_declaration(declaration)
        validate_containment_cycles(self.program.types)
        for declaration in self.program.types:
            require_value_type(declaration.resolved, declaration.token, declaration=True)
        self.bind_linknames()
        for declaration in self.program.constants:
            for symbol in declaration.symbols:
                self.resolve_constant(symbol)
        for function in self.program.functions:
            if function.receiver is not None and function.type_parameters:
                # Go 1.27 permits method-local type parameters. Free-function
                # monomorphization does not include a receiver in its lookup.
                raise UnsupportedGo(function.token, 'go.unsupported.generic-boundaries',
                                    'generic methods need receiver-aware instantiation')
            owner = None
            if function.library_binding is not None:
                from .standard_library import PACKAGES
                binding = PACKAGES.get(self.package_path, {}).get(function.token.text)
                if (binding is not function.library_binding or not function.declaration_only or function.receiver
                        or function.variadic or function.type_parameters or function.link_directive
                        or tuple(t for _, t in function.params) != binding.parameters or function.result != binding.result):
                    raise GoDiagnostic(function.token, "invalid standard library declaration")
            elif function.declaration_only:
                owner = (self.native_functions.get(function.token.text)
                         if self.source_only or self.managed_scalar_execution or (
                             self.native_cmpstring_binding is not None
                             and function.token.text == "abigen_runtime_cmpstring") or (
                             function.token.text == "CountString" and "CountString" in self.native_count_bindings)
                         else None)
                if owner is None and self.link_resolves(function):
                    # A //go:linkname declaration that a supplied package
                    # may define: packages.link_object_symbols resolves it.
                    function.link_pending = True
                elif type(owner) is not NativeFunctionBinding or function.receiver is not None:
                    raise UnsupportedGo(function.token, 'go.unsupported.external-function-owner',
                                        "bodyless function requires an owned implementation and ABI binding")
            if self.source_only and function.variadic and isinstance(function.result, SliceSyntax):
                from pcc.frontends.go.slice_proof import byte_append_summary

                summary = byte_append_summary(self.program, function.token.text)
                if summary is not None:
                    # This exact closed source shape was checked separately.
                    # Resolve its signature, but do not admit callers or an
                    # executable slice descriptor through this source probe.
                    function.byte_append_summary = summary
                    function.params = [(token, self.resolve_type(dtype, signature=True))
                                       for token, dtype in function.params]
                    function.result = self.resolve_type(function.result, signature=True)
                    continue
            if function.receiver is not None:
                token, raw = function.receiver
                receiver_base = raw.element if isinstance(raw, PointerSyntax) else raw
                if isinstance(receiver_base, TypeInstantiationSyntax):
                    # These identifiers declare fresh receiver type parameters
                    # used in the method signature, not concrete arguments to
                    # which per-instance method implementations may be attached.
                    raise UnsupportedGo(token, 'go.unsupported.generic-boundaries',
                                        'generic receiver declarations need receiver type-parameter scope')
            self.type_bindings = self.generics.prepare(self, function)
            if function.variadic and (function.type_parameters or function.receiver is not None):
                raise UnsupportedGo(function.token, 'go.unsupported.slice-storage',
                                    'variadic methods and generic variadic functions need a qualified call contract')
            if (owner is not None and function.link_directive is not None
                    and function.link_directive.target == "runtime.cmpstring"):
                from pcc.frontends.go.native_cmpstring import CMPSTRING_DECLARATION, CMPSTRING_TARGET, COMPARE_SOURCE
                if (owner != self.native_cmpstring_binding or self.package_path != "internal/bytealg"
                        or function.token.text != CMPSTRING_DECLARATION or function.token.filename != COMPARE_SOURCE
                        or owner.symbol != function_symbol("cmpstring", "runtime")
                        or owner.target != CMPSTRING_TARGET or owner.result_carrier or owner.parameter_carrier):
                    raise UnsupportedGo(function.token, 'go.unsupported.external-function-owner',
                                        "runtime.cmpstring requires the checked original declaration and assembly")
                function.native_cmpstring_binding = owner
            if owner is not None and function.token.text in self.native_count_bindings:
                from pcc.frontends.go.native_byte_count import COUNT_SOURCE, COUNT_CARRIER
                name = function.token.text
                if (owner != self.native_count_bindings[name] or self.package_path != "internal/bytealg"
                        or name not in ("Count", "CountString") or function.token.filename != COUNT_SOURCE
                        or owner.result_carrier or owner.parameter_carrier != (COUNT_CARRIER if name == "Count" else "")
                        or function.link_directive is not None):
                    raise UnsupportedGo(function.token, 'go.unsupported.external-function-owner',
                                        "Count requires its exact checked original owner")
                function.native_count_binding = owner
            if owner is not None and owner.parameter_carrier and function.native_count_binding is None:
                from pcc.frontends.go.native_byte_compare import COMPARE_SOURCE, COMPARE_CARRIER
                if (owner != self.managed_compare_binding or owner.parameter_carrier != COMPARE_CARRIER
                        or self.package_path != "internal/bytealg" or function.token.text != "Compare"
                        or function.token.filename != COMPARE_SOURCE or owner.result_carrier):
                    raise UnsupportedGo(function.token, 'go.unsupported.external-function-owner',
                                        "managed compare requires a checked original read-only owner")
                function.native_byte_compare_binding = owner
            if self.managed_count_fallback is not None and function is self.managed_count_fallback.function:
                function.managed_count_fallback = self.managed_count_fallback
            if self.managed_byte_equal is not None and function is self.managed_byte_equal.function:
                function.managed_byte_equal = self.managed_byte_equal
            function.params = [(token, self.resolve_type(dtype, signature=(function.variadic and i == len(function.params)-1
                                      or function.native_byte_compare_binding is not None
                                      or function.native_count_binding is not None
                                      or function.managed_count_fallback is not None and i == 0
                                      or function.managed_byte_equal is not None and i < 2)))
                               for i, (token, dtype) in enumerate(function.params)]
            function.scalar_slice_owner_proof = self.scalar_slice_owners.get(function.token.text)
            if owner is not None and owner.result_carrier:
                from pcc.frontends.go.native_bytealg import BYTEALG_PACKAGE, BYTEALG_SOURCE, CARRIER
                from pcc.frontends.go.slice_proof import NativeByteSliceOwnerProof
                if (owner != self.managed_byte_binding or owner.result_carrier != CARRIER
                        or self.package_path != BYTEALG_PACKAGE or function.token.text != "MakeNoZero"
                        or function.token.filename != BYTEALG_SOURCE):
                    raise UnsupportedGo(function.token, 'go.unsupported.external-function-owner',
                                        "managed native result requires a checked original owner")
                function.scalar_slice_owner_proof = NativeByteSliceOwnerProof(owner)
            function.scalar_slice_consumer_proof = self.scalar_slice_consumers.get(function.token.text)
            function.bounded_byte_proof = self.bounded_byte_callers.get(function.token.text)
            function.result = self.resolve_type(function.result, signature=function.scalar_slice_owner_proof is not None)
            if owner is not None:
                if (owner.symbol != function.abi_symbol
                        or owner.parameters != tuple(dtype for _, dtype in function.params)
                        or owner.results != tuple(result_types(function.result)) or function.variadic):
                    raise UnsupportedGo(function.token, 'go.unsupported.external-function-owner',
                                        "owned native signature or symbol differs from checked source")
                self.bound_native_functions[function.token.text] = owner
            if any(is_pointer(dtype) for dtype in result_types(function.result)):
                raise UnsupportedGo(function.token, 'go.unsupported.pointer-signatures',
                                    "pointer results require an escaping lifetime contract")
            if function.receiver is not None:
                token, syntax = function.receiver
                if isinstance(syntax, PointerSyntax):
                    # Receiver base validity precedes the general nested-pointer
                    # storage frontier: **T and *P (P a defined pointer) are not
                    # legal receiver types, rather than unsupported Go methods.
                    base = self.resolve_type(syntax.element)
                    if is_pointer(base):
                        raise GoDiagnostic(token, "method receiver base cannot be a defined pointer type")
                    receiver_type = PointerType(base)
                else:
                    receiver_type = self.resolve_type(syntax)
                dtype = receiver_type.element if isinstance(receiver_type, PointerType) else receiver_type
                if is_pointer(dtype):
                    raise GoDiagnostic(token, "method receiver base cannot be a defined pointer type")
                if isinstance(dtype, DefinedType) and dtype.template is not None:
                    raise GoDiagnostic(token, 'cannot define methods on an alias to an instantiated generic type')
                if not isinstance(dtype, DefinedType) or dtype.package != (self.package_path or ""):
                    raise GoDiagnostic(token, "method receiver base must be a defined type in the same package")
                name = function.token.text
                if name == "_":
                    raise UnsupportedGo(function.token, 'go.unsupported.blank-method-declarations', "blank method declarations are not implemented")
                if name in dtype.methods:
                    raise GoDiagnostic(function.token, "duplicate method " + name)
                base = underlying(dtype)
                if interface_type(dtype) is not None:
                    raise GoDiagnostic(token, "method receiver base cannot be an interface type")
                if isinstance(base, StructType) and any(field.name == name for field in base.fields):
                    raise GoDiagnostic(function.token, "method name conflicts with struct field " + name)
                dtype.methods[name] = function
                function.object_name = (self.package_path or "main") + "." + dtype.name + "." + name
                function.receiver = (token, receiver_type)
                function.params.insert(0, (token, receiver_type))
                function.abi_symbol = function_symbol(dtype.name + "." + name, self.package_path)
            for i, (_, dtype) in enumerate(function.params):
                if function.library_binding is not None:
                    continue
                if function.variadic and i == len(function.params)-1:
                    require_variadic_element(dtype, function.token)
                elif not ((function.managed_count_fallback is not None and i == 0
                           or function.managed_byte_equal is not None and i < 2) and dtype == SliceType("uint8")) and (
                        (function.native_byte_compare_binding is None and function.native_count_binding is None)
                        or dtype != SliceType("uint8")):
                    require_value_type(dtype, function.token)
            if (function.scalar_slice_owner_proof is None
                    and not (function.library_binding is not None and function.library_binding.borrows_bytes)):
                require_value_type(function.result, function.token)
        self.type_bindings = {}
        for symbol in self.globals.values():
            self.resolve_constant(symbol)
        main = self.functions.get("main")
        if self.require_main:
            if main is None:
                raise GoDiagnostic(self.program.token, "package main requires func main()")
            if main.params or main.result != "void" or main.type_parameters:
                raise GoDiagnostic(main.token, "main must have no parameters and no result")
        for function in self.program.functions:
            if not function.declaration_only and function.byte_append_summary is None:
                self.analyze_function(function)
        self.program.functions.extend(self.static_procedures)
        for file_imports in self.imports.values():
            for binding in file_imports.values():
                if not binding.used:
                    raise GoDiagnostic(binding.token, "imported and not used: " + binding.alias)
        return self.program

    def imported(self, qualifier, token):
        if any(qualifier in scope for scope in self.scopes) or qualifier in self.type_bindings:
            raise GoDiagnostic(token, "package selector is shadowed by local variable " + qualifier)
        binding = self.imports.get(token.filename, {}).get(qualifier)
        if binding is None:
            raise GoDiagnostic(token, "undefined imported package " + qualifier)
        if not token.text or unicodedata.category(token.text[0]) != "Lu":
            raise GoDiagnostic(token, "cannot access unexported package member " + token.text)
        surface = getattr(binding.analyzer, "owned_surface", None)
        if surface is not None and token.text not in surface:
            raise UnsupportedGo(token, 'go.unsupported.owned-runtime-surface',
                                "the owned " + binding.analyzer.program.token.text + " package does not implement "
                                + token.text + " yet")
        binding.used = True
        return binding.analyzer

    def prepare_dot_imports(self, package_names):
        """Build each file block without copying declarations into the package.

        Entries point to the existing dependency owner. Nominal types, shared
        globals and generic function instances therefore keep their identity.
        """
        for filename, imports in self.imports.items():
            names = {}
            for binding in imports.values():
                if binding.alias != ".":
                    continue
                owner = binding.analyzer
                exported = set(owner.types) | set(owner.functions) | set(owner.globals)
                for name in sorted(exported):
                    if not name or unicodedata.category(name[0]) != "Lu":
                        continue
                    if name in package_names:
                        raise GoDiagnostic(binding.token, "dot-imported name conflicts with package declaration: " + name)
                    if name in imports:
                        raise GoDiagnostic(binding.token, "dot-imported name conflicts with import name: " + name)
                    if name in names:
                        raise GoDiagnostic(binding.token, "duplicate dot-imported name " + name)
                    names[name] = binding
            self.dot_imports[filename] = names

    def dot_imported(self, token, *, use=True):
        binding = self.dot_imports.get(token.filename, {}).get(token.text)
        if binding is None:
            return None
        if use:
            binding.used = True
        return binding.analyzer

    def check_name(self, token, *, local_value=False):
        # A lexical value can hide a builtin function without changing type or
        # predeclared-constant lookup. Package/type-parameter bindings retain
        # their separate, explicit shadowing boundary.
        if token.text in PREDECLARED and not (local_value and token.text in PREDECLARED_FUNCTIONS):
            raise UnsupportedGo(token, "go.unsupported.predeclared-shadowing", "shadowing predeclared names is not implemented in this binding: " + token.text)

    def define_type_identity(self, declaration, *, local_site=()):
        # Complete recursion against the exact defining declaration, not
        # whichever lexical binding happens to share its spelling.
        identity = DefinedType(declaration.token.text, self.package_path or "", local_site=local_site)
        declaration.identity = identity
        self.declarations_by_identity[identity] = declaration

    def lexical_binding(self, name):
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None

    def complete_named_identity(self, dtype):
        if isinstance(dtype, DefinedType) and dtype.underlying is None:
            declaration = self.declarations_by_identity.get(dtype)
            if declaration is None:
                raise AssertionError("incomplete foreign Go declaration identity")
            self.resolve_type_declaration(declaration)
        return dtype

    def prepare_callable_template(self, declaration):
        if declaration.template is not None:
            return declaration.template
        token = declaration.token
        if declaration.resolving or self.type_depth >= 32:
            raise UnsupportedGo(token, 'go.unsupported.limit-type-expansion',
                                "recursive/overdeep generic callable expansion needs a nominal ABI anchor")
        previous = self.type_bindings, self.scopes
        declaration.resolving = True
        self.type_depth += 1
        try:
            # The declaration has its own lexical type parameters, not the
            # caller's local block or another generic's active bindings.
            self.type_bindings, self.scopes = {}, []
            key = ('type', self.package_path or '', token.text, token.filename, token.line, token.column)
            self.type_bindings, parameters = self.generics.parameter_scope(self, declaration.type_parameters, key)
            signature = self.resolve_type(declaration.type, signature=True)
            assert isinstance(signature, CallableType)
            declaration.template = CallableTemplate(token.text, self.package_path or '', parameters, signature, self.generics)
        finally:
            self.type_bindings, self.scopes = previous
            declaration.resolving = False
            self.type_depth -= 1
        return declaration.template

    def named_application(self, name, arguments, *, expressions=False):
        token = name.token
        if name.qualifier:
            owner = self.imported(name.qualifier, token)
        else:
            local = self.lexical_binding(token.text)
            if local is not None or token.text in self.type_bindings:
                return None
            owner = self.dot_imported(token) or self
        declaration = owner.types.get(token.text)
        if declaration is None or not declaration.type_parameters:
            return None
        template = owner.prepare_callable_template(declaration)
        args = (tuple(self.type_operand(a) for a in arguments) if expressions else
                tuple(self.resolve_type(a, signature=True) for a in arguments))
        if any(a is None for a in args):
            raise GoDiagnostic(token, "generic type arguments must denote types")
        return template.instantiate(args, token)

    def resolve_type_declaration(self, declaration, *, signature=False):
        if declaration.type_parameters:
            raise GoDiagnostic(declaration.token, 'cannot use generic type without instantiation: '+declaration.token.text)
        # A named reference is a finite signature anchor, not proof that its
        # underlying type or embedded method set has completed successfully.
        if signature and not declaration.alias:
            return declaration.identity
        if declaration.resolved is not None:
            return (declaration.resolved if signature else
                    self.complete_named_identity(declaration.resolved))
        if declaration.resolving:
            start = next(index for index, item in enumerate(self.type_stack) if item is declaration)
            if all(item.alias for item in self.type_stack[start:]):
                raise GoDiagnostic(declaration.token, "invalid recursive type or alias cycle")
            if self.interface_signature_depth > declaration.signature_depth:
                # Named signature references return their canonical identity
                # above. Re-entering completion here instead expands an
                # anonymous interface's method set through itself, including
                # aliases and pointer/slice/array wrappers. The Go compiler
                # rejects this type cycle (issue 56103); it is not a missing
                # runtime representation or deferred valid method set.
                raise GoDiagnostic(declaration.token,
                                   "invalid recursive type: anonymous interface refers to itself")
            if self.pointer_type_depth > declaration.pointer_depth:
                raise UnsupportedGo(declaration.token, 'go.unsupported.pointer-storage',
                                    "recursive pointer types require recursive lifetime/storage analysis")
            raise GoDiagnostic(declaration.token, "invalid recursive type or alias cycle")
        if self.type_depth >= 32:
            raise UnsupportedGo(declaration.token, 'go.unsupported.limit-type-expansion', "type declaration expansion exceeds implementation limit (32 levels)")
        declaration.resolving = True
        declaration.pointer_depth = self.pointer_type_depth
        declaration.signature_depth = self.interface_signature_depth
        self.type_depth += 1
        self.type_stack.append(declaration)
        try:
            # Aliases preserve a canonical target even through a named
            # signature back-reference. Their value layouts are checked only
            # after all package declarations have completed.
            dtype = self.resolve_type(declaration.type, signature=declaration.alias)
            if declaration.alias:
                declaration.resolved = dtype
            else:
                self.complete_named_identity(dtype)
                declaration.identity.underlying = underlying(dtype)
                declaration.resolved = declaration.identity
        finally:
            declaration.resolving = False
            self.type_stack.pop()
            self.type_depth -= 1
        return (declaration.resolved if signature else
                self.complete_named_identity(declaration.resolved))

    def resolve_interface(self, syntax):
        explicit, embedded = [], []
        for element in syntax.elements:
            if isinstance(element, InterfaceMethodSyntax):
                self.interface_signature_depth += 1
                try:
                    parameters = tuple(self.resolve_type(item, signature=True) for item in element.parameters)
                    result = self.resolve_type(element.result, signature=True)
                finally:
                    self.interface_signature_depth -= 1
                if any(contains_parameter(item) for item in parameters + (result,)):
                    raise UnsupportedGo(element.token, 'go.unsupported.generic-boundaries',
                                        "dependent interface signatures require generic interface checking")
                explicit.append(InterfaceMethod(element.token.text, self.package_path or "<main>",
                                                MethodSignature(parameters, result, element.variadic)))
                continue
            resolved, general = [], len(element.terms) != 1
            for approximate, item in element.terms:
                if isinstance(item, TypeName) and item.qualifier is None and item.token.text == "comparable":
                    general = True
                    continue
                dtype = self.resolve_type(item, signature=True)
                self.complete_named_identity(dtype)
                if contains_parameter(dtype):
                    raise GoDiagnostic(element.token, "interface cannot embed a type parameter")
                general = general or approximate or interface_type(dtype) is None
                resolved.append(dtype)
            if general:
                raise UnsupportedGo(element.token, 'go.unsupported.generic-boundaries',
                                    "general interface type sets require constraint resolution")
            embedded.extend(resolved)
        return basic_interface(explicit, embedded, syntax.token)

    def resolve_type(self, dtype, *, signature=False):
        if isinstance(dtype, FunctionTypeSyntax):
            seen = set()
            for name in dtype.names + dtype.result_names:
                if name is not None and name.text != '_':
                    if name.text in seen:
                        raise GoDiagnostic(name, 'duplicate parameter name '+name.text)
                    seen.add(name.text)
            return CallableType(tuple(self.resolve_type(t, signature=True) for t in dtype.parameters),
                                self.resolve_type(dtype.result, signature=True), dtype.variadic)
        if isinstance(dtype, TypeInstantiationSyntax):
            result = self.named_application(dtype.base, dtype.arguments)
            if result is None:
                raise GoDiagnostic(dtype.base.token, 'type application requires a generic type')
            return result
        if isinstance(dtype, InterfaceSyntax):
            return self.resolve_interface(dtype)
        if isinstance(dtype, MapSyntax):
            # Go's indirect map value can mention its owning named type.
            # Preserve type checking of this syntax before stopping at the
            # shared storage boundary; nothing here creates a runtime map.
            self.pointer_type_depth += 1
            try:
                if isinstance(dtype.key, MapSyntax) or not comparable(self.resolve_type(dtype.key, signature=True)):
                    raise GoDiagnostic(dtype.token, "invalid map key type: key must be comparable")
                self.resolve_type(dtype.element, signature=True)
            finally:
                self.pointer_type_depth -= 1
            raise UnsupportedGo(dtype.token, 'go.unsupported.map-storage',
                                'map types require shared-runtime storage support')
        if isinstance(dtype, ChannelSyntax):
            self.pointer_type_depth += 1
            try:
                self.resolve_type(dtype.element, signature=True)
            finally:
                self.pointer_type_depth -= 1
            raise UnsupportedGo(dtype.token, 'go.unsupported.channel-storage',
                                'channel types require shared-runtime storage and scheduling support')
        if isinstance(dtype, SliceSyntax):
            if not signature:
                failure = UnsupportedGo(dtype.token, 'go.unsupported.slice-storage',
                                        "slice types require shared-runtime backing storage support")
                if dtype.element in ("uint8", "uintptr"):
                    failure.managed_plan = value_plan(SliceType(dtype.element))
                raise failure
            return SliceType(self.resolve_type(dtype.element, signature=True))
        if isinstance(dtype, PointerSyntax):
            # Distinguish valid pointer recursion from invalid recursive value
            # layouts without constructing recursive/untraced storage.
            self.pointer_type_depth += 1
            try:
                element = self.resolve_type(dtype.element, signature=signature)
            finally:
                self.pointer_type_depth -= 1
            if signature:
                return PointerType(element)
            if contains_parameter(element):
                raise UnsupportedGo(dtype.token, 'go.unsupported.generic-boundaries',
                                    'dependent pointer layouts require abstract lifetime checking')
            if interface_type(element) is not None:
                raise UnsupportedGo(dtype.token, 'go.unsupported.interface-types',
                                    "pointers to interface storage require a runtime storage contract")
            if is_pointer(element):
                raise UnsupportedGo(dtype.token, 'go.unsupported.pointer-storage',
                                    "pointer-bearing pointees require a recursive lifetime/storage contract")
            return PointerType(element)
        if isinstance(dtype, Results):
            return Results(tuple(self.resolve_type(item, signature=signature) for item in dtype.elements))
        if isinstance(dtype, TypeName):
            if dtype.qualifier is not None:
                owner = self.imported(dtype.qualifier, dtype.token)
            else:
                local = self.lexical_binding(dtype.token.text)
                if isinstance(local, TypeDeclaration):
                    return self.resolve_type_declaration(local, signature=signature)
                if local is not None:
                    raise GoDiagnostic(dtype.token, "identifier is not a type: " + dtype.token.text)
                if dtype.token.text in self.type_bindings:
                    return self.type_bindings[dtype.token.text]
                owner = self.dot_imported(dtype.token) or self
            declaration = owner.types.get(dtype.token.text)
            if declaration is None:
                raise GoDiagnostic(dtype.token, "undefined type " + dtype.token.text)
            return owner.resolve_type_declaration(declaration, signature=signature)
        if isinstance(dtype, StructSyntax):
            from pcc.frontends.go.strings import literal_bytes

            if len(dtype.fields) > 256:
                raise UnsupportedGo(dtype.token, 'go.unsupported.limit-struct-fields', "struct exceeds implementation limit (256 fields)")
            fields, names = [], set()
            for index, (token, field_type) in enumerate(dtype.fields):
                blank = token.text == "_"
                if blank:
                    if not isinstance(field_type, (ArraySyntax, TypeName, PointerSyntax, str)):
                        raise UnsupportedGo(token, 'go.unsupported.blank-struct-fields',
                                            "blank struct fields require scalars, fixed padding or pointer layout metadata")
                else:
                    if token.text in names:
                        raise GoDiagnostic(token, "duplicate struct field " + token.text)
                    names.add(token.text)
                package = "" if unicodedata.category(token.text[0]) == "Lu" else (self.package_path or "<main>")
                embedded = bool(dtype.embedded and dtype.embedded[index])
                if embedded and isinstance(field_type, PointerSyntax):
                    target = self.resolve_type(field_type, signature=True).element
                    if isinstance(target, DefinedType) and target.underlying is None:
                        declaration = self.declarations_by_identity.get(target)
                        if declaration is not None and not declaration.resolving:
                            self.complete_named_identity(target)
                    if interface_type(target) is not None or is_pointer(target):
                        raise GoDiagnostic(token, "embedded field cannot point to an interface or pointer type")
                    raise UnsupportedGo(token, 'go.unsupported.embedded-fields',
                                        "embedded pointer fields require lifetime storage and receiver adjustment")
                field_type = self.resolve_type(field_type, signature=signature or isinstance(field_type, SliceSyntax))
                if blank and not (is_numeric(field_type) or is_boolean(field_type) or
                                  is_pointer(field_type) or fixed_blank_padding(field_type)):
                    raise UnsupportedGo(token, 'go.unsupported.blank-struct-fields',
                                        "blank struct fields require scalars, fixed padding or pointer layout metadata")
                if embedded and (not isinstance(field_type, DefinedType)
                                 or not isinstance(underlying(field_type), StructType)):
                    raise UnsupportedGo(token, 'go.unsupported.embedded-fields',
                                        "embedded fields require a defined value record")
                if contains_parameter(field_type):
                    raise UnsupportedGo(token, 'go.unsupported.generic-boundaries',
                                        'dependent record layouts require generic data checking')
                # A declaration or an unevaluated layout query needs the field
                # type. require_value_type checks references before any storage.
                if not signature and interface_type(field_type) is not None:
                    raise UnsupportedGo(token, 'go.unsupported.interface-types',
                                        "interface-bearing records require a runtime storage contract")
                tag = dtype.tags[index] if dtype.tags else None
                fields.append(Field(token.text, field_type, package, embedded=embedded,
                                    tag=literal_bytes(tag) if tag else b""))
            result = StructType(tuple(fields))
            require_bounded_value_layout(result, dtype.token)
            return result
        if not isinstance(dtype, ArraySyntax):
            return dtype
        element = self.resolve_type(dtype.element, signature=signature)
        if not signature:
            checked_array_type(dtype.token, 0, element, layout_only=True)
        if dtype.length is None:
            raise GoDiagnostic(dtype.token, "array length inference requires a composite literal")
        count = self.array_index_constant(dtype.length, "array length")
        if signature:
            if count > 4096:
                raise UnsupportedGo(dtype.token, 'go.unsupported.limit-array-elements',
                                    "array exceeds implementation limit (4096 elements)")
            return ArrayType(count, element)
        return checked_array_type(dtype.token, count, element, layout_only=True)

    def static_initializer(self, expr):
        if expr.constant is not None:
            return expr.constant
        if expr.kind in ("array", "struct"):
            dtype = underlying(expr.type)
            count = dtype.count if isinstance(dtype, ArrayType) else len(dtype.fields)
            values = [None] * count
            for index, item in zip(expr.indices, expr.args):
                value = self.static_initializer(item)
                if not isinstance(dtype, StructType) or dtype.fields[index].name != "_":
                    values[index] = value
            return tuple(values)
        if expr.kind == "call" and expr.symbol is None and same_underlying_ignoring_tags(expr.type, expr.args[0].type):
            return self.static_initializer(expr.args[0])
        raise UnsupportedGo(expr.token, 'go.unsupported.package-initialization', "nonconstant package initializer requires shared-runtime initialization support")

    def array_literal_indices(self, expr):
        indices, next_index, used = [], 0, set()
        for key, item in zip(expr.keys, expr.args):
            index = next_index if key is None else self.array_index_constant(key, "array literal index")
            if index in used:
                raise GoDiagnostic(item.token, "duplicate array literal index")
            used.add(index)
            indices.append(index)
            next_index = index + 1
        return indices

    def array_index_constant(self, expr, label):
        self.expression(expr)
        integral_constant(expr)
        if not is_integer(expr.type) or expr.constant is None:
            raise GoDiagnostic(expr.token, label + " must be an integer constant")
        if not 0 <= expr.constant <= (1 << 63) - 1:
            raise GoDiagnostic(expr.token, label + " must be nonnegative and representable as int")
        return expr.constant

    def resolve_constant(self, symbol):
        previous = self.iota
        self.iota = symbol.iota
        try:
            self._resolve_constant(symbol)
        finally:
            self.iota = previous

    def bind_linknames(self):
        """cmd/compile //go:linkname: the local name is a declared package
        function or variable. A target in a supplied package names that
        object symbol, resolved by packages.link_object_symbols. The
        compiler-owned runtime binds only its owned objects and functions."""
        from pcc.frontends.go.lowering import function_symbol
        from pcc.frontends.go.runtime_provider import runtime_object
        from pcc.frontends.go.source_plan import runtime_owner
        named = set()
        for directive in self.program.linknames:
            symbol = self.globals.get(directive.local)
            variable = symbol is not None and symbol.package_variable
            function = None if variable else self.functions.get(directive.local)
            if not variable and function is None:
                raise GoDiagnostic(directive.token, "//go:linkname must refer to declared function or variable")
            if directive.local in named:
                raise GoDiagnostic(directive.token, "duplicate //go:linkname for " + directive.local)
            named.add(directive.local)
            if directive.target is None:
                # Permission for other packages to name this declaration. Its
                # object symbol is unchanged; a bodyless function so marked
                # is resolved by the package graph link.
                self.linkname_exports[directive.local] = "variable" if variable else "function"
                if function is not None:
                    function.link_directive = directive
                continue
            provided = runtime_object(directive.target) if variable else None
            if provided is not None:
                if symbol.declaration is not None:
                    # The target already owns its definition and initializer.
                    raise GoDiagnostic(symbol.token, "duplicated definition of symbol " + provided.symbol)
                if not is_error_interface(self.resolve_type(symbol.type)):
                    raise UnsupportedGo(directive.token, 'go.unsupported.linkname-directives',
                                        "linkname binding requires the runtime object's declared type")
                symbol.linkname = provided
                continue
            path, name = linkname_object(directive.target)
            # No owned symbol namespace for bare or pointer-method symbols,
            # generic code, or runtime storage and definitions. A pulled
            # runtime function needs its owned implementation instead.
            if (path is None or "(" in name or (function is not None and function.type_parameters)
                    or (runtime_owner(path) and (variable or not function.declaration_only))):
                raise UnsupportedGo(directive.token, 'go.unsupported.linkname-directives',
                                    "linkname directives require owned object-symbol binding and runtime ownership")
            owner = symbol if variable else function
            owner.abi_symbol = function_symbol(name, None if path == "main" else path)
            owner.object_name = directive.target
            owner.link_directive = directive

    def link_resolves(self, function):
        """Whether the package graph link may define this bodyless function."""
        from pcc.frontends.go.source_plan import runtime_owner
        return (function.link_directive is not None and function.receiver is None
                and not self.managed_scalar_execution
                and not runtime_owner(linkname_object(function.object_name)[0] or ""))

    def _resolve_constant(self, symbol):
        if symbol.resolved:
            return
        if symbol.resolving:
            raise GoDiagnostic(symbol.token, "package initialization cycle" if symbol.package_variable else "constant initialization cycle")
        symbol.resolving = True
        catalog = self.static_option_catalogs.get(symbol.token.text) if symbol.package_variable else None
        if catalog is not None and symbol.declaration is None and symbol.linkname is None:
            # A bounded source declaration, not a global storage owner. Keep
            # its nominal element identity while denying materialized uses.
            symbol.type = self.resolve_type(symbol.type, signature=True)
            symbol.static_option_catalog_proof = catalog
            symbol.abi_symbol = ""
            symbol.resolved, symbol.resolving = True, False
            return
        symbol.type = self.resolve_type(symbol.type)
        if not symbol.package_variable and interface_type(symbol.type) is not None:
            raise GoDiagnostic(symbol.token, "interface-typed initializer is not a constant")
        if symbol.package_variable and symbol.linkname is not None:
            # cmd/compile //go:linkname: the runtime owns this variable's
            # storage and initializer, so the package declares a reference and
            # never manufactures an ordinary nil global. Each value use stays an
            # explicit gap until the owned runtime provides the error object.
            symbol.resolved = True
            symbol.resolving = False
            return
        if symbol.package_variable and interface_type(symbol.type) is not None:
            raise UnsupportedGo(symbol.token, 'go.unsupported.interface-types',
                                "package interface storage requires runtime initialization and symbol ownership")
        if symbol.package_variable and is_pointer(symbol.type):
            raise UnsupportedGo(symbol.token, 'go.unsupported.pointer-storage',
                                "package pointer storage requires an escape and initialization contract")
        expr = symbol.declaration
        if expr is not None:
            self.expression(expr)
            dtype = symbol.type or (default_type(expr.type) if symbol.package_variable else expr.type)
            coerce(expr, dtype)
            symbol.type = dtype
            if symbol.package_variable:
                if interface_type(dtype) is not None:
                    raise UnsupportedGo(symbol.token, 'go.unsupported.interface-types',
                                        "package interface storage requires runtime initialization and symbol ownership")
                if is_pointer(dtype):
                    raise UnsupportedGo(symbol.token, 'go.unsupported.pointer-storage',
                                        "package pointer storage requires an escape and initialization contract")
                symbol.initializer = self.static_initializer(expr)
            else:
                if expr.constant is None:
                    raise GoDiagnostic(symbol.token, "const initializer is not a constant")
                symbol.constant = expr.constant
        symbol.resolved = True
        symbol.resolving = False

    def require_runtime_owned_value(self, symbol, expr):
        """A runtime-owned error value has no interface representation yet.

        Its only admitted use is the whole operand of a terminal panic: the
        uncaught panic reports Error() of the runtime object, the fixed text
        of runtime/panic.go, so no interface value is materialized.
        """
        if symbol.static_option_catalog_proof is not None or symbol.static_catalog_copy is not None:
            raise UnsupportedGo(expr.token, 'go.unsupported.slice-storage',
                                "proved global record slice needs owned initialization and consumer storage")
        if getattr(symbol, 'linkname', None) is None:
            return
        from .runtime_provider import runtime_object
        value = runtime_object(symbol.linkname.symbol)
        if value is not None and expr is getattr(self, 'panic_operand', None):
            expr.runtime_error = value
            return
        raise UnsupportedGo(expr.token, 'go.unsupported.interface-types',
                            "runtime-owned " + symbol.linkname.symbol
                            + " values require the owned runtime error object and interface values")

    def lookup(self, token):
        local = self.lexical_binding(token.text)
        if isinstance(local, TypeDeclaration):
            raise GoDiagnostic(token, "type is not an expression: " + token.text)
        if local is not None:
            return local
        owner = self.dot_imported(token) or self
        if token.text in owner.globals:
            result = owner.globals[token.text]
            owner.resolve_constant(result)
            return result
        raise GoDiagnostic(token, "undefined name " + token.text)

    def analyze_function(self, function):
        self.function = function
        self.type_bindings = function.type_bindings
        self.abstract_function = bool(function.type_parameters)
        self.scopes = [{}]
        self.loop_depth = 0
        self.break_depth = 0
        self.allowed_fallthrough = None
        self.branches = Branches(function)
        if function.scalar_slice_owner_proof is None:
            require_value_type(function.result, function.token)
        for i, (token, dtype) in enumerate(function.params):
            is_rest = function.variadic and i == len(function.params)-1
            if is_rest:
                require_variadic_element(dtype, token)
            elif not ((function.managed_count_fallback is not None and i == 0
                       or function.managed_byte_equal is not None and i < 2) and dtype == SliceType("uint8")):
                require_value_type(dtype, token)
            self.check_name(token, local_value=True)
            if token.text in self.type_bindings:
                raise GoDiagnostic(token, "parameter redeclares type parameter " + token.text)
            symbol = Symbol(token, dtype, parameter=True, depth=1, variadic_formal=is_rest)
            if token.text != "_":
                if token.text in self.scopes[-1]:
                    raise GoDiagnostic(token, "duplicate parameter " + token.text)
                self.scopes[-1][token.text] = symbol
            function.parameters.append(symbol)
            function.locals.append(symbol)
        for token, dtype in zip(function.result_names, result_types(function.result)):
            if token is None:
                continue
            self.check_name(token, local_value=True)
            if token.text in self.type_bindings:
                raise GoDiagnostic(token, "result redeclares type parameter " + token.text)
            if token.text != "_" and token.text in self.scopes[-1]:
                raise GoDiagnostic(token, "duplicate parameter or result " + token.text)
            symbol = Symbol(token, dtype, parameter=True, depth=1)
            if token.text != "_":
                self.scopes[-1][token.text] = symbol
            function.result_symbols.append(symbol)
            function.locals.append(symbol)
        self.statements(function.body, new_scope=False)
        self.branches.validate()
        if function.result != "void" and not self.terminates(function.body):
            raise GoDiagnostic(function.token, "missing return at end of function")
        for symbol in function.locals:
            if not symbol.used and not symbol.parameter and symbol.token.text != "_":
                raise GoDiagnostic(symbol.token, "declared and not used: " + symbol.token.text)

    def statements(self, statements, new_scope=True):
        if new_scope:
            self.scopes.append({})
        for statement in statements:
            self.statement(statement)
        if new_scope:
            self.scopes.pop()

    def scalar_owner_local(self, name):
        proof = getattr(self.function, "scalar_slice_owner_proof", None)
        consumer = getattr(self.function, "scalar_slice_consumer_proof", None)
        return ((self.source_only or self.managed_scalar_execution) and proof is not None
                and proof.owner == name or self.managed_scalar_execution and consumer is not None
                and name in getattr(consumer, "owners", (getattr(consumer, "owner", None),)))

    def managed_scalar_local(self, dtype, name):
        if not isinstance(dtype, SliceType) or not self.scalar_owner_local(name):
            return False
        proof = (getattr(self.function, "scalar_slice_owner_proof", None)
                 or getattr(self.function, "scalar_slice_consumer_proof", None))
        return dtype.element == getattr(proof, "element", "uintptr")

    def bounded_byte_local(self, name):
        proof = getattr(self.function, "bounded_byte_proof", None)
        return self.source_only and proof is not None and proof.local == name

    def declare(self, token, dtype, constant=None, *, borrowed_slice=False):
        catalog = self.static_catalog_copy_catalog if token is self.static_catalog_copy_token else None
        if borrowed_slice:
            require_value_type(underlying(dtype).element, token)
        elif (catalog is None and not self.managed_scalar_local(dtype, token.text)
                and not (dtype == SliceType("uint8") and self.bounded_byte_local(token.text))):
            require_value_type(dtype, token)
        self.check_name(token, local_value=True)
        if len(self.scopes) == 1 and token.text in self.type_bindings:
            raise GoDiagnostic(token, "redeclaration in this block: " + token.text)
        if token.text != "_" and token.text in self.scopes[-1]:
            raise GoDiagnostic(token, "redeclaration in this block: " + token.text)
        symbol = Symbol(token, dtype, constant=constant, depth=len(self.scopes),
                        iteration_binding=self.iteration_binding or self.branches.reentered(token),
                        static_catalog_copy=catalog, borrowed_slice=borrowed_slice)
        if token.text != "_":
            self.scopes[-1][token.text] = symbol
        if constant is None:
            self.function.locals.append(symbol)
        return symbol

    def pointer_store(self, expr, depth, token):
        """Admitted aliases cannot leave the pointee's lexical region.

        A pointer variable's own region is a conservative bound on everything
        it can hold, independent of branch/loop order. Never infer noalias.
        """
        # Nil is a storable pointer value, not an indirection or a panic.
        # Runtime nullness is checked independently by the typed CFG validator.
        if expr is None or expr.kind == "nil":
            return
        if expr.pointer_depth > depth:
            raise UnsupportedGo(token, 'go.unsupported.pointer-escape',
                                "pointer may outlive its lexical storage region")

    def dereference(self, expr):
        dtype = underlying(expr.type)
        if not isinstance(dtype, PointerType):
            raise GoDiagnostic(expr.token, "indirection requires a pointer")
        # Typing never claims a pointer is nonnull. The separate use-site CFG
        # validator checks only evaluated indirections before any IR is built.
        return Expr("dereference", expr.token, args=[expr], type=dtype.element,
                    addressable=True, storage_depth=expr.pointer_depth)

    def address_of(self, arg, token):
        """Use the same region/identity rules for explicit and receiver addresses."""
        if contains_parameter(arg.type):
            raise UnsupportedGo(token, 'go.unsupported.generic-boundaries',
                                'addresses of type-parameter values require abstract lifetime checking')
        if arg.kind in ("array", "struct"):
            raise UnsupportedGo(token, 'go.unsupported.pointer-composite-address',
                                "addressed composite literals require distinct allocation/lifetime analysis")
        if arg.kind == "managed_scalar_index":
            raise UnsupportedGo(token, 'go.unsupported.pointer-escape',
                                "managed scalar element addresses cannot escape the immediate access")
        if not arg.addressable:
            raise GoDiagnostic(token, "address operator requires an addressable operand")
        if is_pointer(arg.type):
            raise UnsupportedGo(token, 'go.unsupported.pointer-storage',
                                "pointer-bearing pointees require a recursive lifetime/storage contract")
        if interface_type(arg.type) is not None:
            raise UnsupportedGo(token, 'go.unsupported.interface-types',
                                "addresses of interface values require a runtime storage contract")
        if arg.iteration_binding:
            raise UnsupportedGo(token, 'go.unsupported.pointer-iteration-identity',
                                "addressed repeated bindings require distinct storage identity")
        return Expr("address", token, args=[arg], type=PointerType(arg.type),
                    pointer_depth=arg.storage_depth, pointer_nonnull=True)

    def condition(self, expr):
        self.expression(expr)
        if not is_boolean(expr.type):
            raise GoDiagnostic(expr.token, "condition must be bool (Go has no integer truth conversion)")
        if expr.type == "untyped bool":
            coerce(expr, "bool")

    def values(self, expressions):
        for expr in expressions:
            self.expression(expr)
        if len(expressions) == 1 and isinstance(expressions[0].type, Results):
            call = expressions[0]
            if call.kind != "call":
                raise GoDiagnostic(call.token, "multiple values require a function call")
            binding = call.symbol.library_binding if call.symbol is not None else None
            return [Expr("result", call.token, index, [call], type=dtype,
                         borrowed_slice=binding is not None and binding.borrows_bytes and isinstance(dtype, SliceType))
                    for index, dtype in enumerate(call.type.elements)]
        for expr in expressions:
            if isinstance(expr.type, Results):
                raise GoDiagnostic(expr.token, "multiple-value call in single-value context")
        return expressions

    def bind_static_procedure(self, target, expr):
        """Use an ordinary code symbol for a capture-free package procedure."""
        if (expr.kind != "func_literal" or target.kind != "name" or target.symbol is None
                or not target.symbol.package_variable or target.symbol.linkname is not None
                or target.type != CallableType((), "void") or self.type_bindings):
            return
        literal = expr.value
        signature = literal.signature
        if signature.parameters or signature.result != "void" or signature.variadic or not literal.body:
            return
        # Restrict the closed island to direct package places and boolean
        # expressions. Never reinterpret a lexical capture as a package name.
        def place(node):
            while node.kind == "selector" and len(node.args) == 1:
                node = node.args[0]
            if node.kind != "name" or self.lexical_binding(node.value) is not None:
                return False
            symbol = self.globals.get(node.value)
            return symbol is not None and symbol.package_variable and symbol.linkname is None

        def value(node):
            if node.kind == "binary" and node.value in {"&&", "||"} and len(node.args) == 2:
                return all(value(child) for child in node.args)
            if node.kind == "unary" and node.value == "!" and len(node.args) == 1:
                return value(node.args[0])
            return (node.kind == "name" and node.value in {"true", "false"}) or place(node)

        if not all(stmt.kind == "=" and len(stmt.targets) == len(stmt.exprs) == 1
                   and place(stmt.targets[0]) and value(stmt.exprs[0]) for stmt in literal.body):
            return
        body = Function(replace(expr.token, text="_"), [], "void", literal.body)
        body.abi_symbol = (self.function.abi_symbol + "_static_proc_" +
                           str(expr.token.line) + "_" + str(expr.token.column))
        # The normal checker sees a fresh lexical activation and the original
        # package bindings. It type-checks every read/write and boolean op.
        nested = copy(self)
        nested.iteration_binding = False
        nested.analyze_function(body)
        self.static_procedures.append(body)
        self.function_reference(expr, body)

    def check_static_catalog_write(self, statement, key, site):
        from pcc.frontends.go.pointer_flow import static_scalar_field_fact

        catalog = self.globals[key]
        assert catalog.static_option_catalog_proof is not None and not catalog.abi_symbol
        typed_entries = []
        for label, address in site.entries:
            self.expression(label)
            self.expression(address)
            coerce(label, "string")
            coerce(address, PointerType("bool"))
            if address.kind != "address" or static_scalar_field_fact(address.args[0]) is None:
                raise UnsupportedGo(address.token, 'go.unsupported.pointer-storage',
                                    "catalog feature must retain a static package field source")
            typed_entries.extend((label, address))
        statement.kind = "static_catalog_init" if site.reset else "static_catalog_append"
        statement.catalog_symbol = catalog
        statement.exprs, statement.targets = typed_entries, []

    def statement(self, statement):
        site = self.static_catalog_writes.get(id(statement))
        if site is not None:
            self.check_static_catalog_write(statement, *site)
            return
        kind = statement.kind
        if kind == "type_switch":
            selector = statement.exprs[0]
            self.scopes.append({})
            try:
                if statement.init is not None:
                    self.statement(statement.init)
                self.expression(selector)
                if interface_type(selector.type) is None:
                    raise GoDiagnostic(selector.token, "type switch operand is not an interface")
            finally:
                self.scopes.pop()
            raise UnsupportedGo(statement.token, 'go.unsupported.interface-types',
                                "type switches require interface dynamic dispatch and case-local binding")
        if kind == "select":
            raise UnsupportedGo(statement.token, 'go.unsupported.select',
                                "select scheduling and channel readiness are not implemented")
        if kind == "empty":
            return
        if kind == "type":
            for declaration in statement.type_declarations:
                token = declaration.token
                self.check_name(token)
                if token.text != "_" and (token.text in self.scopes[-1] or
                        len(self.scopes) == 1 and token.text in self.type_bindings):
                    raise GoDiagnostic(token, "redeclaration in this block: " + token.text)
                if declaration.type_parameters:
                    raise GoDiagnostic(token, 'local type cannot have type parameters')
                if self.function.type_parameters:
                    raise UnsupportedGo(token, 'go.unsupported.local-type-declarations',
                                        "local types in generic functions require instantiation-local identity")
                if not declaration.alias:
                    site = (self.function.abi_symbol, token.line, token.column)
                    self.define_type_identity(declaration, local_site=site)
                if token.text != "_":
                    # Scope begins at the TypeSpec identifier, including its
                    # own RHS, not at the beginning or end of the whole group.
                    self.scopes[-1][token.text] = declaration
                self.resolve_type_declaration(declaration)
                validate_containment_cycles((declaration,))
                require_value_type(declaration.resolved, token, declaration=True)
            return
        if kind in ("label", "goto"):
            self.branches.capture(statement, self.scopes)
            if kind == "label":
                self.statements(statement.body, new_scope=False)
                statement.terminates = self.terminates(statement.body)
            else:
                statement.terminates = True
            return
        if kind == "=":
            for target in statement.targets:
                self.assignment_target(target, read=False)
            if len(statement.targets) == len(statement.exprs) == 1:
                self.bind_static_procedure(statement.targets[0], statement.exprs[0])
            values = self.values(statement.exprs)
            if len(statement.targets) != len(values):
                raise GoDiagnostic(statement.token, "assignment count mismatch")
            for target, expr in zip(statement.targets, values):
                if expr.type == "void":
                    raise GoDiagnostic(expr.token, "void function call used as a value")
                coerce(expr, default_type(expr.type) if target.value == "_" else target.type)
                if target.value != "_" and is_pointer(target.type):
                    self.pointer_store(expr, target.storage_depth, target.token)
            return
        if kind in ("var", "const", ":="):
            previous = self.iota
            self.iota = statement.iota if kind == "const" else None
            try:
                scalar_owner = (kind == "var" and len(statement.names) == 1
                                and self.scalar_owner_local(statement.names[0].text)
                                and isinstance(statement.type, SliceSyntax)
                                and statement.type.element == "uintptr")
                statement.type = self.resolve_type(statement.type, signature=scalar_owner)
                values = self.values(statement.exprs)
            finally:
                self.iota = previous
            if values and len(statement.names) != len(values):
                raise GoDiagnostic(statement.token, "assignment count mismatch")
            for expr in values:
                if expr.type == "void":
                    raise GoDiagnostic(expr.token, "void function call used as a value")
            if kind in ("var", "const", ":="):
                names = [token.text for token in statement.names if token.text != "_"]
                if len(names) != len(set(names)):
                    raise GoDiagnostic(statement.token, "duplicate declaration name")
            new_count = 0
            for index, token in enumerate(statement.names):
                expr = values[index] if values else None
                if kind == ":=" and token.text in self.scopes[-1]:
                    symbol = self.lookup(token)
                    if symbol.constant is not None:
                        raise GoDiagnostic(token, "cannot assign to constant " + token.text)
                    if expr is not None:
                        coerce(expr, symbol.type)
                else:
                    dtype = statement.type or (expr.type if kind == "const" else default_type(expr.type)) if expr else statement.type
                    if kind == "const" and interface_type(dtype) is not None:
                        raise GoDiagnostic(token, "interface-typed initializer is not a constant")
                    if expr is not None:
                        coerce(expr, dtype)
                    constant = None
                    if kind == "const":
                        if expr.constant is None:
                            raise GoDiagnostic(token, "const initializer is not a constant")
                        constant = expr.constant
                    symbol = self.declare(token, dtype, constant,
                                          borrowed_slice=expr is not None and expr.borrowed_slice)
                    if token.text != "_":
                        new_count += 1
                if is_pointer(symbol.type) and token.text != "_":
                    self.pointer_store(expr, symbol.depth, token)
                statement.symbols.append(symbol)
            if kind == ":=" and not new_count:
                raise GoDiagnostic(statement.token, "short declaration requires at least one new non-blank variable")
            if kind == ":=" or (kind == "var" and statement.names):
                self.branches.declaration(statement, self.scopes[-1])
            return
        if kind in ("++", "--", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "&^=", "<<=", ">>="):
            if len(statement.names) != 1 or (statement.exprs and len(statement.exprs) != 1):
                raise GoDiagnostic(statement.token, "compound assignment requires one variable and value")
            left = statement.targets[0]
            self.assignment_target(left)
            if left.value == "_":
                raise GoDiagnostic(left.token, "cannot use blank identifier as a value")
            right = statement.exprs[0] if statement.exprs else Expr("integer", statement.token, "1")
            operation = kind[0] if kind in ("++", "--") else kind[:-1]
            expr = Expr("binary", statement.token, operation, [left, right])
            self.expression(expr)
            coerce(expr, left.type)
            statement.exprs = [expr]
            return
        if kind == "send":
            channel = statement.exprs[0]
            self.expression(channel)
            # No channel type can reach Sema yet. Any successfully resolved
            # operand has a non-channel type and is an invalid send target.
            raise GoDiagnostic(channel.token, "cannot send to a non-channel value")
        if kind == "expression":
            expr = statement.exprs[0]
            self.expression(expr)
            if expr.kind == "builtin_io":
                statement.terminates = expr.value == "panic"
            elif expr.kind not in ("indirect_call", "variadic_clear", "buffer_copy", "owned_text") and (expr.kind != "call" or expr.symbol is None):
                raise GoDiagnostic(expr.token, "only function calls may be expression statements")
            return
        if kind in ("defer", "go"):
            # Check the operand without treating panic as a caller terminator.
            expr = statement.exprs[0]
            self.expression(expr)
            if expr.kind not in ("builtin_io", "indirect_call") and (expr.kind != "call" or expr.symbol is None):
                raise GoDiagnostic(expr.token, f"{kind} requires a function call")
            if kind == "go":
                raise UnsupportedGo(statement.token, 'go.unsupported.goroutines',
                                    "goroutine scheduling and call-argument lifetime are not implemented")
            # Function exit during panic requires shared unwinding as well.
            raise UnsupportedGo(statement.token, 'go.unsupported.defer',
                                "deferred calls require function-exit sequencing and panic/recover unwinding, "
                                "which are not implemented")
        if kind == "return":
            expected = result_types(self.function.result)
            if not statement.exprs and expected:
                if len(self.function.result_symbols) != len(expected):
                    raise GoDiagnostic(statement.token, "return requires explicit result values")
                for symbol in self.function.result_symbols:
                    if symbol.token.text != "_" and self.lookup(symbol.token) is not symbol:
                        raise GoDiagnostic(statement.token, "named result is shadowed at bare return: " + symbol.token.text)
            else:
                values = self.values(statement.exprs)
                if len(values) != len(expected):
                    message = "void function cannot return a value" if not expected else "return requires " + str(len(expected)) + " result value(s)"
                    raise GoDiagnostic(statement.token, message)
                for value, dtype in zip(values, expected):
                    if (self.function.scalar_slice_owner_proof is not None
                            and dtype == SliceType("uintptr") and value.type == "untyped nil"):
                        value.type = dtype
                    else:
                        coerce(value, dtype)
            statement.terminates = True
            return
        if kind in ("break", "continue"):
            if not (self.break_depth if kind == "break" else self.loop_depth):
                raise GoDiagnostic(statement.token, kind + " outside loop")
            return
        if kind == "fallthrough":
            if statement is not self.allowed_fallthrough:
                raise GoDiagnostic(statement.token, "fallthrough must be the final non-empty statement of a non-final switch clause")
            statement.terminates = True
            return
        if kind == "switch":
            self.scopes.append({})
            if statement.init is not None:
                self.statement(statement.init)
            selector = statement.exprs[0] if statement.exprs else Expr("name", statement.token, "true")
            self.expression(selector)
            coerce(selector, default_type(selector.type))
            if interface_type(selector.type) is not None:
                raise UnsupportedGo(selector.token, 'go.unsupported.interface-types',
                                    "interface switches require dynamic-value comparison support")
            # The equality checker owns assignability, pointer identity and
            # aggregate value comparison. Lowering captures the selector once.
            if not (is_numeric(selector.type) or is_boolean(selector.type) or is_string(selector.type)
                    or is_pointer(selector.type) or isinstance(underlying(selector.type), (ArrayType, StructType))
                    or isinstance(selector.type, TypeParameter) and comparable(selector.type)):
                raise GoDiagnostic(selector.token, "switch requires a comparable type")
            if contains_parameter(selector.type) and not comparable(selector.type):
                raise GoDiagnostic(selector.token, "switch requires a comparable type")
            statement.exprs = [selector]
            defaults, constants = 0, set()
            self.break_depth += 1
            for index, clause in enumerate(statement.cases):
                defaults += clause.kind == "default"
                if defaults > 1:
                    raise GoDiagnostic(clause.token, "multiple default clauses in switch")
                comparisons = []
                for expr in clause.exprs:
                    self.expression(expr)
                    if expr.type in ("untyped int", "untyped rune", "untyped float", "untyped bool", "untyped string"):
                        coerce(expr, selector.type)
                    comparison = Expr("binary", expr.token, "==", [selector, expr])
                    self.expression(comparison)
                    if expr.constant is not None:
                        key = (expr.type, expr.constant)
                        if key in constants:
                            raise GoDiagnostic(expr.token, "duplicate constant switch case")
                        constants.add(key)
                    comparisons.append(comparison)
                clause.exprs = comparisons
                previous = self.allowed_fallthrough
                last = unlabeled(clause.body[-1]) if clause.body else None
                self.allowed_fallthrough = (last if last is not None and index + 1 < len(statement.cases)
                                            and last.kind == "fallthrough" else None)
                self.statements(clause.body)
                self.allowed_fallthrough = previous
            self.break_depth -= 1
            statement.terminates = (bool(defaults) and not self.branches.breaks(statement) and
                                    all(self.terminates(clause.body) for clause in statement.cases))
            self.scopes.pop()
            return
        if kind == "block":
            self.statements(statement.body)
            statement.terminates = self.terminates(statement.body)
            return
        if kind == "range":
            ranged = statement.exprs[0]
            # Resolve the range expression before declaring the iteration
            # variables: `for a := range a` reads the enclosing a.
            catalog, places, copied = None, None, None
            if ranged.kind == "name" and ranged.token.text in self.static_option_catalogs:
                from pcc.frontends.go.slice_proof import static_catalog_copied_fields, static_catalog_index_places

                symbol = self.lookup(ranged.token)
                if symbol.static_option_catalog_proof is not None:
                    record = underlying(symbol.type.element)
                    fields = {field.name for field in record.fields
                              if not field.embedded and field.type in ("bool", "string")}
                    places = static_catalog_index_places(statement, ranged.token.text, fields)
                    feature = [field.name for field in record.fields if field.type == PointerType("bool")]
                    if places is None and len(feature) == 1:
                        copied = static_catalog_copied_fields(statement, ranged.token.text, fields, feature[0])
                    if places is not None or copied is not None:
                        catalog = symbol
                        ranged.kind, ranged.type, ranged.symbol = "static_catalog_range", symbol.type, symbol
            if catalog is None:
                self.expression(ranged)
            dtype = underlying(ranged.type)
            if is_integer(ranged.type):
                if len(statement.targets) > 1:
                    raise GoDiagnostic(statement.token, "integer range permits at most one iteration variable")
                # An untyped bound is assigned to the preexisting iteration
                # target's type, not defaulted to int before that assignment.
                # Resolve target types here without evaluating their operands;
                # ordinary assignment lowering evaluates them each iteration.
                iteration_type = default_type(ranged.type)
                if is_untyped_integer(ranged.type) and statement.targets and not statement.range_declaration:
                    target = statement.targets[0]
                    self.assignment_target(target, read=False)
                    if not (target.kind == "name" and target.value == "_"):
                        if not is_integer(target.type):
                            raise GoDiagnostic(target.token, "integer range requires an integer iteration variable")
                        iteration_type = target.type
                coerce(ranged, iteration_type)
                statement.evaluate_range = ranged.constant is None
                value_types = (iteration_type,)
            elif (isinstance(dtype, ArrayType) or
                  isinstance(dtype, PointerType) and isinstance(underlying(dtype.element), ArrayType)):
                array_type = underlying(dtype.element) if isinstance(dtype, PointerType) else dtype
                if len(statement.targets) > 2:
                    raise GoDiagnostic(statement.token, "array range permits at most two iteration variables")
                uses_element = len(statement.targets) == 2 and not (
                    statement.targets[-1].kind == "name" and statement.targets[-1].value == "_")
                # len(array-or-array-pointer) is constant only in the absence
                # of evaluated calls. A blank second variable does not read an
                # element; never turn a real call into an unevaluated operand.
                statement.evaluate_range = uses_element or has_evaluated_call(ranged)
                if uses_element:
                    # The temporary holds an array snapshot OR the captured
                    # pointer, never a snapshot of the pointed-to array.
                    self.function.temporaries.append(ranged)
                value_types = ("int", array_type.element)
            elif catalog is not None:
                statement.evaluate_range = True
                value_types = ("int",) if copied is None else ("int", dtype.element)
            elif isinstance(dtype, SliceType):
                count_fallback = self.function.managed_count_fallback
                if (count_fallback is not None and ranged is count_fallback.range_expr
                        and ranged.kind == "name" and ranged.symbol is self.function.parameters[0]
                        and dtype == SliceType("uint8")):
                    ranged.kind = "managed_count_range"
                elif dtype == SliceType("uint8") and self.bounded_byte_local(ranged.token.text):
                    ranged.kind = "bounded_byte_range"
                else:
                    borrow_span(ranged)
                if len(statement.targets) > 2:
                    raise GoDiagnostic(statement.token, "slice range permits at most two iteration variables")
                statement.evaluate_range = True
                value_types = ("int", dtype.element)
            elif is_string(ranged.type):
                if len(statement.targets) > 2:
                    raise GoDiagnostic(statement.token, "string range permits at most two iteration variables")
                # Capture the immutable byte descriptor once. Decoding needs
                # neither allocation nor the arbitrary-index panic contract.
                statement.evaluate_range = True
                value_types = ("int", "int32")
            else:
                raise GoDiagnostic(ranged.token, "range currently requires a fixed array or integer, a string, or a pointer to a fixed array; other iterator/runtime contracts are not implemented")
            statement.range_index = Expr("range_index", statement.token, type=value_types[0])
            self.function.temporaries.append(statement.range_index)
            values = [Expr("range_value", statement.token, type=typ) for typ in value_types][:len(statement.targets)]
            self.scopes.append({})
            if statement.targets:
                statement.init = Stmt(":=" if statement.range_declaration else "=", statement.token,
                                      exprs=values, names=statement.names, targets=statement.targets)
                self.iteration_binding = True
                if copied is not None:
                    values[1].kind = "static_catalog_copy_value"
                    self.static_catalog_copy_token, self.static_catalog_copy_catalog = copied[0], catalog
                try:
                    self.statement(statement.init)
                finally:
                    self.static_catalog_copy_token = self.static_catalog_copy_catalog = None
                    self.iteration_binding = False
            self.loop_depth += 1
            self.break_depth += 1
            previous_places = self.static_catalog_places
            previous_fields = self.static_catalog_copy_fields
            if places is not None:
                self.static_catalog_places = {**previous_places, **{id(place): catalog for place in places}}
            if copied is not None:
                self.static_catalog_copy_fields = {
                    **previous_fields, **{id(field): is_pointer for field, is_pointer in copied[1]},
                }
            try:
                self.statements(statement.body)
            finally:
                self.static_catalog_places = previous_places
                self.static_catalog_copy_fields = previous_fields
            self.break_depth -= 1
            self.loop_depth -= 1
            self.scopes.pop()
            # Even a known nonempty range is not a terminating statement
            # under Go's syntactic missing-return rule.
            return
        if kind in ("if", "for"):
            self.scopes.append({})
            if statement.init is not None:
                self.iteration_binding = kind == "for"
                self.statement(statement.init)
                self.iteration_binding = False
            if kind == "for":
                self.loop_depth += 1
                self.break_depth += 1
            if statement.exprs:
                self.condition(statement.exprs[0])
            self.statements(statement.body)
            if statement.post is not None:
                self.statement(statement.post)
            if kind == "for":
                self.loop_depth -= 1
                self.break_depth -= 1
                statement.terminates = not statement.exprs and not self.branches.breaks(statement)
            elif statement.otherwise is not None:
                self.statements(statement.otherwise)
                statement.terminates = self.terminates(statement.body) and self.terminates(statement.otherwise)
            self.scopes.pop()
            return
        raise GoDiagnostic(statement.token, "unsupported statement " + kind)

    def assignment_target(self, expr, *, read=True):
        if expr.kind == "name" and expr.value == "_":
            return
        was_used = self.lookup(expr.token).used if expr.kind == "name" else None
        self.expression(expr)
        if expr.kind == "name" and not read:
            expr.symbol.used = was_used
        if not expr.addressable:
            raise GoDiagnostic(expr.token, "cannot assign to constant or non-addressable value")

    def index_upper_bound(self, expr):
        """Conservative, type-based proof; never assumes a runtime array index."""
        if expr.constant is not None:
            return expr.constant if expr.constant >= 0 else None
        if expr.kind == "binary" and expr.value == "&":
            masks = [arg.constant for arg in expr.args if arg.constant is not None and arg.constant >= 0]
            if masks:
                return min(masks)
        if not integer_signed(expr.type):
            maximum = (1 << integer_bits(expr.type)) - 1
            if expr.kind == "binary" and expr.value == ">>" and expr.args[1].constant is not None:
                maximum >>= min(expr.args[1].constant, integer_bits(expr.type))
            return maximum
        return None

    def terminates(self, statements):
        return bool(statements and statements[-1].terminates)

    def byte_array_view(self, base):
        """Preserve the address and lexical region for a checked byte access."""
        view = Expr("library_array_bytes", base.token, args=[base],
                    type=SliceType("uint8"), borrowed_slice=True)
        self.function.temporaries.append(view)
        return view

    def expression(self, expr):
        if expr.type is not None:
            return
        if (self.function is not None and self.function.managed_byte_equal is not None
                and expr is self.function.managed_byte_equal.equality):
            from pcc.frontends.go.byte_equal import type_byte_equal
            type_byte_equal(self, expr, self.function.managed_byte_equal)
            return
        kind = expr.kind
        if (kind == "call" and expr.spread is not None
                and not getattr(self.direct_function(expr.callee), 'variadic', False)):
            # Preserve the final expansion operand rather than treating the
            # call as if the slice were a single ordinary value.
            raise UnsupportedGo(expr.spread, 'go.unsupported.slice-storage',
                                "variadic slice expansion requires a backed slice value")
        literal = expr.callee if kind == "call" and expr.callee is not None else expr
        if literal.kind == "func_literal":
            raise UnsupportedGo(literal.token, 'go.unsupported.function-values',
                                "function literals require closure values and captured-variable storage")
        if kind == "type_assert":
            # https://go.dev/ref/spec#Type_assertions: x must be of interface
            # type. Interface values (and so any dynamic type check) remain the
            # explicit interface-types boundary.
            operand = expr.args[0]
            self.expression(operand)
            if not isinstance(underlying(operand.type), InterfaceType):
                raise GoDiagnostic(operand.token, "invalid operation: " + operand.token.text
                                   + " (of type " + str(operand.type) + ") is not an interface")
            self.resolve_type(expr.value)
            raise UnsupportedGo(expr.token, 'go.unsupported.interface-types',
                                "type assertions require interface dynamic types and a runtime type check")
        if kind in ("index", "type_apply"):
            base = expr.args[0] if kind == "index" else expr.callee
            function = self.direct_function(base)
            if function is not None and function.type_parameters:
                raise UnsupportedGo(expr.token, 'go.unsupported.generic-boundaries',
                                    'instantiated function values require function-value support')
            if kind == "type_apply":
                raise GoDiagnostic(expr.token, "multiple indices require a generic function instantiation")
        if kind in ("array", "composite"):
            syntax = expr.value
            if syntax is None:
                # Only an array/slice/map element may elide its literal type.
                if expr.elided_type is None:
                    raise GoDiagnostic(expr.token, "missing type in composite literal")
                if isinstance(underlying(expr.elided_type), PointerType):
                    raise UnsupportedGo(expr.token, 'go.unsupported.pointer-composite-address',
                                        "an elided &T composite literal requires distinct allocation/lifetime analysis")
                expr.type = expr.elided_type
                dtype = underlying(expr.type)
            elif isinstance(syntax, ArraySyntax) and syntax.length is None:
                element = self.resolve_type(syntax.element)
                if (not isinstance(element, TypeParameter) and not is_integer(element)
                        and not is_boolean(element) and not isinstance(underlying(element), StructType)):
                    raise UnsupportedGo(syntax.token, 'go.unsupported.array-element-types',
                                        "nested arrays and non-scalar array elements are not implemented")
                checked_array_type(syntax.token, 0, element)
                dtype = None
            else:
                expr.type = self.resolve_type(syntax)
                dtype = underlying(expr.type)
            if isinstance(dtype, StructType):
                expr.kind = "struct"
                keyed = any(key is not None for key in expr.keys)
                if keyed and any(key is None for key in expr.keys):
                    raise GoDiagnostic(expr.token, "cannot mix keyed and unkeyed struct elements")
                if not keyed and expr.args and len(expr.args) != len(dtype.fields):
                    raise GoDiagnostic(expr.token, "unkeyed struct literal requires one value for every field")
                indices, used = [], set()
                names = [field.name for field in dtype.fields]
                for position, (key, item) in enumerate(zip(expr.keys, expr.args)):
                    if key is not None:
                        if key.kind == "name" and key.value == "_":
                            raise GoDiagnostic(key.token, "blank field cannot be a struct literal key")
                        if key.kind != "name" or key.parenthesized or key.value not in names:
                            raise GoDiagnostic(key.token, "unknown or invalid struct literal field")
                        index = names.index(key.value)
                    else:
                        index = position
                    if index in used:
                        raise GoDiagnostic(item.token, "duplicate struct literal field")
                    used.add(index)
                    field = dtype.fields[index]
                    self.field_access(field, item.token)
                    self.expression(item)
                    coerce(item, field.type)
                    indices.append(index)
                expr.indices = indices
            else:
                if dtype is not None and not isinstance(dtype, ArrayType):
                    raise GoDiagnostic(expr.token, "composite literal requires an array or struct type")
                expr.kind = "array"
                indices = self.array_literal_indices(expr)
                if dtype is None:
                    count = max(indices, default=-1) + 1
                    expr.type = dtype = checked_array_type(syntax.token, count, element)
                expr.indices = indices
                for index, item in zip(indices, expr.args):
                    if index >= dtype.count:
                        raise GoDiagnostic(item.token, "array literal index out of bounds")
                    if item.kind == "composite" and item.value is None:
                        item.elided_type = dtype.element
                    self.expression(item)
                    coerce(item, dtype.element)
            if self.function is not None:
                self.function.temporaries.append(expr)
            return
        if kind == "slice":
            base, *provided = expr.args
            self.expression(base)
            values = iter(provided)
            low, high, maximum = (next(values) if present else None for present in expr.slice_bounds)
            for operand in provided:
                self.expression(operand)
                integral_constant(operand)
                if not is_integer(operand.type):
                    raise GoDiagnostic(operand.token, "slice index must be an integer")
                if operand.constant is not None and not 0 <= operand.constant <= (1 << 63) - 1:
                    raise GoDiagnostic(operand.token, "slice index must be nonnegative and representable as int")
                coerce(operand, default_type(operand.type))
            if is_byte_sequence_parameter(base.type):
                assert self.abstract_function, "abstract byte sequence escaped declaration checking"
                # Only two-index slicing is valid for every member because the
                # type set contains string. Result remains the parameter type,
                # not a fabricated backed slice or representative string.
                if maximum is not None:
                    raise GoDiagnostic(maximum.token, "three-index slicing is not valid for a byte sequence constraint")
                if (low is not None and high is not None and low.constant is not None
                        and high.constant is not None and low.constant > high.constant):
                    raise GoDiagnostic(expr.token, "slice indices are not in ascending order")
                expr.kind, expr.type = "generic_sequence_slice", base.type
                return
            if not is_string(base.type):
                dtype = underlying(base.type)
                if (isinstance(dtype, ArrayType) and dtype.element == "uint8" and maximum is None
                        and base.addressable and self.function is not None):
                    # Borrow the original address. The region checker rejects
                    # every use that could outlive the array's frame.
                    if any(v is not None and v.constant is not None and v.constant > dtype.count
                           for v in (low, high)):
                        raise GoDiagnostic(expr.token, "array slice index out of bounds")
                    base = self.byte_array_view(base)
                    expr.args[0] = base
                    dtype = base.type
                if isinstance(dtype, PointerType):
                    dtype = underlying(dtype.element)
                    valid = isinstance(dtype, ArrayType)
                else:
                    valid = isinstance(dtype, (ArrayType, SliceType))
                if not valid:
                    raise GoDiagnostic(base.token, "cannot slice a value of type " + str(base.type))
                if dtype == SliceType("uint8") and self.bounded_byte_local(base.token.text):
                    if maximum is not None:
                        raise UnsupportedGo(maximum.token, 'go.unsupported.slice-storage',
                                            "bounded byte owner only admits two-index views")
                    if (low is not None and high is not None and low.constant is not None
                            and high.constant is not None and low.constant > high.constant):
                        raise GoDiagnostic(expr.token, "slice indices are not in ascending order")
                    expr.kind, expr.type = "bounded_byte_view", dtype
                    return
                if base.borrowed_slice and maximum is None:
                    if (low is not None and high is not None and low.constant is not None
                            and high.constant is not None and low.constant > high.constant):
                        raise GoDiagnostic(expr.token, "slice indices are not in ascending order")
                    borrow_span(base)
                    expr.kind, expr.type, expr.borrowed_slice = "slice_view", base.type, True
                    if self.function is not None:
                        self.function.temporaries.append(expr)
                    return
                if (isinstance(dtype, SliceType) and maximum is None and
                        all(n is None or n.constant == 0 for n in (low,high))):
                    # [:] and [:0] need no panic path on any slice, including
                    # nil. Preserve a nonnil original data pointer and its cap.
                    borrow_span(base)
                    expr.type, expr.kind = base.type, 'variadic_view'
                    if high is not None:
                        reserve_span(self.function,0,expr.token)
                        self.function.temporaries.append(expr)
                    return
                if isinstance(underlying(base.type), ArrayType) and not base.addressable:
                    raise GoDiagnostic(base.token, "cannot slice an unaddressable array")
                raise UnsupportedGo(expr.token, 'go.unsupported.slice-storage',
                                    "slicing arrays and slices requires a backed slice value")
            if maximum is not None:
                raise GoDiagnostic(maximum.token, "three-index slicing is not valid for strings")
            # Owned strings currently have immutable, process-lifetime byte
            # backing. A slice only changes the {data,len} view. Reuse
            # static bounds facts or emit an explicit checked borrowed view.
            const_extent = len(base.constant) if base.constant is not None else None
            extent = base.value if const_extent is None and base.kind == "string_slice" else const_extent
            lo = 0 if low is None else low.constant
            hi = extent if high is None else high.constant
            if (lo is not None and hi is not None and lo > hi
                    and (high is not None or const_extent is not None)):
                raise GoDiagnostic(expr.token, "slice indices are not in ascending order")
            if const_extent is not None and any(v is not None and v > const_extent for v in (lo, hi)):
                raise GoDiagnostic(expr.token, "string slice index out of bounds")
            # If checking high against unknown len is required, only constant
            # zero is universally valid. Omitted high denotes the exact len.
            max_lo = 0 if low is None else self.index_upper_bound(low)
            max_hi = None if high is None else self.index_upper_bound(high)
            safe_hi = high is None or (max_hi is not None and max_hi <= (extent or 0))
            # A dynamic proven nonnegative high can be bounded below by zero,
            # but not by its upper bound. Keep low <= high as a separate proof.
            lower_hi = hi if hi is not None else 0
            if not safe_hi or max_lo is None or max_lo > lower_hi:
                if base.kind != "name" or base.constant is not None:
                    raise UnsupportedGo(expr.token, 'go.unsupported.string-bounds-panic',
                                        "unproven string slice bounds require shared-runtime bounds-panic support")
                # A loaded string already owns an immutable descriptor; only
                # its bounds must be checked, not materialized or copied.
                expr.kind = "checked_string_slice"
            else:
                expr.kind = "string_slice"
            expr.type = default_type(base.type)
            # This is a length fact, not a Go constant expression.
            expr.value = hi - lo if hi is not None and lo is not None else None
            if self.function is not None:
                self.function.temporaries.append(expr)
            return
        if kind == "index":
            base, index = expr.args
            catalog = self.static_catalog_places.get(id(expr))
            if catalog is not None:
                self.expression(index)
                if index.type != "int":
                    raise GoDiagnostic(index.token, "source catalog index must be its int range variable")
                base.kind, base.type, base.symbol = "static_catalog_range", catalog.type, catalog
                expr.kind, expr.type = "static_catalog_index", catalog.type.element
                expr.addressable = True
                return
            self.expression(base)
            self.expression(index)
            integral_constant(index)
            if is_byte_sequence_parameter(base.type):
                assert self.abstract_function, "abstract byte sequence escaped declaration checking"
                if not is_integer(index.type):
                    raise GoDiagnostic(index.token, "byte sequence index must be an integer")
                if index.constant is not None and not 0 <= index.constant <= integer_bounds("int")[1]:
                    raise GoDiagnostic(index.token, "constant byte sequence index must be nonnegative and representable as int")
                coerce(index, default_type(index.type))
                # Both members have byte elements; since one is string, this
                # is never an addressable/assignable element in an abstract body.
                expr.kind, expr.type = "generic_sequence_index", "uint8"
                expr.addressable = False
                return
            if is_string(base.type):
                if not is_integer(index.type):
                    raise GoDiagnostic(index.token, "string index must be an integer")
                if index.constant is not None and not 0 <= index.constant <= (1 << 63) - 1:
                    raise GoDiagnostic(index.token, "constant string index must be nonnegative and representable as int")
                if base.constant is None:
                    if base.kind != "name":
                        raise UnsupportedGo(index.token, 'go.unsupported.string-bounds-panic',
                                            "unproven string bounds require shared-runtime bounds-panic support")
                    coerce(index, default_type(index.type))
                    expr.kind, expr.type = "checked_string_index", "uint8"
                    return
                if index.constant is not None:
                    value = self.array_index_constant(index, "string index")
                    if value >= len(base.constant):
                        raise GoDiagnostic(index.token, "string index out of bounds")
                else:
                    upper = self.index_upper_bound(index)
                    if upper is None or upper >= len(base.constant):
                        raise UnsupportedGo(index.token, 'go.unsupported.string-bounds-panic', "unproven string bounds require shared-runtime bounds-panic support")
                coerce(index, default_type(index.type))
                # A string index is a byte value, but is not a Go constant
                # expression even when both operands happen to be constant.
                expr.type = "uint8"
                return
            if base.borrowed_slice:
                if not is_integer(index.type):
                    raise GoDiagnostic(index.token, "slice index must be an integer")
                if index.constant is not None and not 0 <= index.constant <= integer_bounds("int")[1]:
                    raise GoDiagnostic(index.token, "slice index must be nonnegative and representable as int")
                coerce(index, default_type(index.type))
                borrow_span(base)
                # The element is storage of the slice's source, whatever the
                # slice variable is; pointer flow knows that storage's region.
                expr.kind, expr.type, expr.addressable = "slice_index", underlying(base.type).element, True
                return
            if (self.managed_scalar_execution and self.function.scalar_slice_consumer_proof is not None
                    and self.managed_scalar_local(base.type, base.token.text)):
                if not is_integer(index.type):
                    raise GoDiagnostic(index.token, "managed scalar index must be an integer")
                if index.constant is not None and not 0 <= index.constant <= integer_bounds("int")[1]:
                    raise GoDiagnostic(index.token, "managed scalar index must be nonnegative and representable as int")
                coerce(index, default_type(index.type))
                expr.kind, expr.type = "managed_scalar_index", base.type.element
                expr.addressable = base.type.element == "uint8"
                return
            if base.type == SliceType("uint8") and self.bounded_byte_local(base.token.text):
                if not is_integer(index.type):
                    raise GoDiagnostic(index.token, "bounded byte index must be an integer")
                if index.constant is not None and not 0 <= index.constant <= integer_bounds("int")[1]:
                    raise GoDiagnostic(index.token, "bounded byte index must be nonnegative and representable as int")
                coerce(index, default_type(index.type))
                expr.kind, expr.type = "bounded_byte_index", "uint8"
                return
            array_type = underlying(base.type)
            if isinstance(array_type, PointerType) and isinstance(underlying(array_type.element), ArrayType):
                base = self.dereference(base)
                expr.args[0] = base
                array_type = underlying(base.type)
            if not isinstance(array_type, ArrayType):
                raise GoDiagnostic(expr.token, "indexing requires an array or string (slices/maps are not implemented)")
            if not is_integer(index.type):
                raise GoDiagnostic(index.token, "array index must be an integer")
            if index.constant is not None:
                value = self.array_index_constant(index, "array index")
                if value >= array_type.count:
                    raise GoDiagnostic(index.token, "array index out of bounds")
            else:
                upper = self.index_upper_bound(index)
                if upper is None or upper >= array_type.count:
                    if array_type.element == "uint8" and base.addressable and self.function is not None:
                        # Reuse the slice bounds panic, including delayed checks
                        # for assignment targets and a single evaluation of i.
                        coerce(index, default_type(index.type))
                        expr.args[0] = self.byte_array_view(base)
                        borrow_span(expr.args[0])
                        expr.kind, expr.type, expr.addressable = "slice_index", "uint8", True
                        expr.storage_depth, expr.iteration_binding = base.storage_depth, base.iteration_binding
                        return
                    raise UnsupportedGo(index.token, 'go.unsupported.array-bounds-panic', "unproven array bounds require shared-runtime bounds-panic support")
            coerce(index, default_type(index.type))
            expr.type, expr.addressable = array_type.element, base.addressable
            expr.storage_depth, expr.iteration_binding = base.storage_depth, base.iteration_binding
            if not base.addressable and self.function is not None:
                self.function.temporaries.append(base)
            return
        if kind == "string":
            from pcc.frontends.go.strings import literal_bytes
            expr.type, expr.constant = "untyped string", literal_bytes(expr.token)
            return
        if kind == "integer":
            expr.type, expr.constant = "untyped int", integer_literal(expr)
            return
        if kind == "float":
            expr.type, expr.constant = "untyped float", float_literal(expr)
            return
        if kind == "rune":
            from pcc.frontends.go.runes import literal_value
            expr.type, expr.constant = "untyped rune", literal_value(expr.token)
            return
        if kind == "name":
            if expr.value in self.type_bindings and not any(expr.value in scope for scope in self.scopes):
                raise GoDiagnostic(expr.token, "type parameter is not an expression: " + expr.value)
            function = self.direct_function(expr)
            if function is not None and function.type_parameters:
                raise UnsupportedGo(expr.token, 'go.unsupported.generic-boundaries',
                                    'generic function values require direct instantiation calls')
            if function is not None:
                self.function_reference(expr, function)
                return
            if expr.value == "iota":
                if self.iota is None:
                    raise GoDiagnostic(expr.token, "iota is only defined within a constant declaration")
                expr.type, expr.constant = "untyped int", self.iota
            elif expr.value == "nil":
                expr.kind, expr.type = "nil", "untyped nil"
            elif expr.value in ("true", "false"):
                expr.type, expr.constant = "untyped bool", expr.value == "true"
            else:
                symbol = self.lookup(expr.token)
                symbol.used = True
                self.require_runtime_owned_value(symbol, expr)
                expr.type, expr.constant, expr.symbol = symbol.type, symbol.constant, symbol
                expr.addressable = symbol.constant is None
                expr.storage_depth, expr.iteration_binding = symbol.depth, symbol.iteration_binding
                expr.borrowed_slice = symbol.borrowed_slice
                if is_pointer(symbol.type):
                    expr.pointer_depth = symbol.depth
            return
        if kind == "selector":
            base = expr.args[0]
            if id(expr) in self.static_catalog_copy_fields:
                symbol = self.lookup(base.token)
                catalog = symbol.static_catalog_copy
                if catalog is None:
                    raise GoDiagnostic(base.token, "catalog copy no longer names its range binding")
                symbol.used = True
                record = underlying(symbol.type)
                index, field = next((i, field) for i, field in enumerate(record.fields)
                                    if field.name == expr.value)
                expr.type, expr.symbol, expr.indices = field.type, symbol, [index]
                if self.static_catalog_copy_fields[id(expr)]:
                    names = tuple(dict.fromkeys(owner for owner, _ in catalog.static_option_catalog_proof.feature_fields))
                    expr.kind = "static_catalog_feature"
                    expr.catalog_pointees = tuple(self.globals[name] for name in names)
                else:
                    expr.kind = "static_catalog_scalar"
                # The proved pointer fact comes from the package field source,
                # never from an address into the copied record's local frame.
                expr.args = []
                return
            bindings = self.imports.get(expr.token.filename, {})
            local = base.kind == "name" and (any(base.value in scope for scope in self.scopes) or base.value in self.type_bindings)
            if base.kind == "name" and base.value in bindings and not local:
                if base.parenthesized:
                    raise GoDiagnostic(base.token, "selector requires an unparenthesized imported package name")
                imported = self.imported(base.value, expr.token)
                if imported is UNSAFE:
                    reject_member_value(expr)
                if expr.value in imported.functions and imported.functions[expr.value].type_parameters:
                    raise UnsupportedGo(expr.token, 'go.unsupported.generic-boundaries',
                                        'generic function values require direct instantiation calls')
                if expr.value in imported.functions:
                    self.function_reference(expr, imported.functions[expr.value])
                    return
                symbol = imported.globals.get(expr.value)
                if symbol is None:
                    raise GoDiagnostic(expr.token, "undefined imported constant or variable " + expr.value)
                imported.resolve_constant(symbol)
                self.require_runtime_owned_value(symbol, expr)
                expr.type, expr.constant, expr.symbol = symbol.type, symbol.constant, symbol
                expr.addressable = symbol.constant is None
                return
            if (base.kind == "name" and not local and base.value not in self.globals
                    and base.value not in self.types and base.value not in TYPE_NAMES
                    and self.dot_imported(base.token, use=False) is None):
                raise GoDiagnostic(base.token, "undefined imported package " + base.value)
            type_operand = self.type_operand(base)
            if interface_type(type_operand) is not None:
                if method_set(type_operand).lookup(expr.value, self.package_path or "<main>") is not None:
                    raise UnsupportedGo(expr.token, 'go.unsupported.interface-types',
                                        "interface method expressions require dynamic dispatch support")
                raise GoDiagnostic(expr.token, "no method " + expr.value + " on " + str(type_operand))
            if (isinstance(type_operand, PointerType) and isinstance(type_operand.element, DefinedType)
                    and expr.value in type_operand.element.methods):
                raise UnsupportedGo(expr.token, 'go.unsupported.method-values',
                                    "stored pointer method expressions require function-value support")
            if isinstance(type_operand, DefinedType) and expr.value in type_operand.methods:
                if isinstance(type_operand.methods[expr.value].receiver[1], PointerType):
                    raise GoDiagnostic(expr.token, "invalid method expression: pointer receiver requires *" + str(type_operand))
                raise GoDiagnostic(expr.token, "first-class method expressions require function-value support")
            self.expression(base)
            if interface_type(base.type) is not None:
                if method_set(base.type).lookup(expr.value, self.package_path or "<main>") is not None:
                    raise UnsupportedGo(expr.token, 'go.unsupported.interface-types',
                                        "interface method values require dynamic dispatch support")
                raise GoDiagnostic(expr.token, "no method " + expr.value + " on " + str(base.type))
            method_type = base.type.element if isinstance(base.type, PointerType) else base.type
            if isinstance(method_type, DefinedType) and expr.value in method_type.methods:
                method = method_type.methods[expr.value]
                if (isinstance(method.receiver[1], PointerType)
                        and not isinstance(base.type, PointerType) and not base.addressable):
                    raise GoDiagnostic(expr.token, "cannot call pointer method on a non-addressable value")
                raise UnsupportedGo(expr.token, 'go.unsupported.method-values', "stored method values require shared closure and bound-receiver support")
            dtype = underlying(base.type)
            if isinstance(dtype, PointerType) and isinstance(underlying(dtype.element), StructType):
                base = self.dereference(base)
                expr.args[0] = base
                dtype = underlying(base.type)
            if not isinstance(dtype, StructType):
                raise GoDiagnostic(expr.token, "field selector requires a struct value")
            if expr.value == "_":
                raise GoDiagnostic(expr.token, "blank field cannot be selected")
            names = [field.name for field in dtype.fields]
            if expr.value not in names:
                if any(field.embedded for field in dtype.fields):
                    raise UnsupportedGo(expr.token, 'go.unsupported.embedded-fields',
                                        "promoted field and method selectors are not implemented")
                raise GoDiagnostic(expr.token, "unknown struct field " + expr.value)
            index = names.index(expr.value)
            field = dtype.fields[index]
            self.field_access(field, expr.token)
            expr.kind, expr.indices = "field", [index]
            expr.type, expr.addressable = field.type, base.addressable
            expr.storage_depth, expr.iteration_binding = base.storage_depth, base.iteration_binding
            return
        if kind == "call":
            name = expr.value
            callee = expr.callee
            if callee is not None and callee.kind in ("call", "type_assert", "receive"):
                self.indirect_call(expr)
                return
            if callee is not None and callee.kind in ("index", "type_apply"):
                base = callee.args[0] if callee.kind == "index" else callee.callee
                explicit = callee.args[1:] if callee.kind == "index" else callee.args
                target = self.applied_operand(callee)
                if target is not None:
                    self.conversion(expr, target)
                    return
                function = self.direct_function(base)
                if function is None:
                    raise GoDiagnostic(expr.token, "type application requires a direct generic function")
                expr.value = function.token.text
                selected = self.generics.select(self, function, expr.args, explicit)
                self.call(expr, selected)
                return
            if callee is not None and callee.kind in ("unary", "type"):
                dtype = self.type_operand(callee)
                if dtype is None:
                    raise GoDiagnostic(callee.token, "call requires a function or type")
                self.conversion(expr, dtype)
                return
            if callee is not None and callee.kind == "selector":
                base = callee.args[0]
                binding = (self.imports.get(expr.token.filename, {}).get(base.value)
                           if base.kind == "name" else None)
                shadowed = base.kind == "name" and (any(base.value in scope for scope in self.scopes) or base.value in self.type_bindings)
                if binding is not None and not shadowed:
                    if base.parenthesized:
                        raise GoDiagnostic(base.token, "selector requires an unparenthesized imported package name")
                    owner = self.imported(base.value, expr.token)
                    if name in owner.types:
                        self.conversion(expr, owner.resolve_type_declaration(owner.types[name]))
                        return
                    if owner is UNSAFE:
                        check_unsafe_call(self, expr)
                        return
                    function = owner.functions.get(name)
                    if function is None and name in owner.globals:
                        self.indirect_call(expr)
                        return
                    if function is None:
                        raise GoDiagnostic(expr.token, "undefined imported function " + name)
                    self.call(expr, function)
                    return
                dtype = self.type_operand(base)
                method_expression = dtype is not None
                if not method_expression:
                    self.expression(base)
                    dtype = base.type
                if interface_type(dtype) is not None:
                    if method_set(dtype).lookup(name, self.package_path or "<main>") is not None:
                        raise UnsupportedGo(expr.token, 'go.unsupported.interface-types',
                                            "interface calls require dynamic dispatch and nil-panic support")
                    raise GoDiagnostic(expr.token, "no method " + name + " on " + str(dtype))
                pointer_receiver_type = dtype if method_expression and isinstance(dtype, PointerType) else None
                if isinstance(dtype, PointerType):
                    dtype = dtype.element
                method = dtype.methods.get(name) if isinstance(dtype, DefinedType) else None
                if method is None:
                    if binding is not None and shadowed:
                        raise GoDiagnostic(expr.token, "package selector is shadowed by local variable " + base.value)
                    raise GoDiagnostic(expr.token, "no method " + name + " on " + str(dtype))
                if unicodedata.category(name[0]) != "Lu" and dtype.package != (self.package_path or ""):
                    raise GoDiagnostic(expr.token, "cannot access unexported method " + name)
                pointer_method = isinstance(method.receiver[1], PointerType)
                if method_expression:
                    if pointer_method and pointer_receiver_type is None:
                        raise GoDiagnostic(expr.token, "invalid method expression: pointer receiver requires *" + str(dtype))
                elif pointer_method:
                    if not isinstance(base.type, PointerType):
                        if not base.addressable:
                            raise GoDiagnostic(expr.token, "cannot call pointer method on a non-addressable value")
                        base = self.address_of(base, expr.token)
                elif isinstance(base.type, PointerType):
                    base = self.dereference(base)
                self.call(expr, method, receiver=None if method_expression else base,
                          pointer_receiver_type=pointer_receiver_type if not pointer_method else None)
                return
            local = self.lexical_binding(name)
            if isinstance(local, TypeDeclaration):
                self.conversion(expr, self.resolve_type_declaration(local))
                return
            # Local values shadow builtin and package type/function names.
            owner = (self.dot_imported(expr.token) if name not in self.type_bindings
                     and local is None else None) or self
            if local is not None or name in owner.globals and name not in self.type_bindings:
                self.indirect_call(expr)
                return
            if (name == "make" and name not in owner.functions and name not in owner.types
                    and name not in self.type_bindings and expr.args and expr.args[0].kind == "type"):
                syntax = expr.args[0].value
                if isinstance(syntax, SliceSyntax):
                    self.check_make_slice(expr)
                    return
                if isinstance(syntax, (MapSyntax, ChannelSyntax)):
                    make_form = "make(map)" if isinstance(syntax, MapSyntax) else "make(chan)"
                    if len(expr.args) > 2 or expr.spread is not None:
                        raise GoDiagnostic(expr.token, f"{make_form} requires a type and at most one size")
                    if len(expr.args) == 2:
                        self.make_size(expr.args[1], make_form)
                    self.resolve_type(syntax)  # Storage rejects before lowering.
            if name == "append" and getattr(self.function, "scalar_slice_owner_proof", None) is not None:
                values = self.values(expr.args)
                if (len(values) != 2 or expr.spread is not None or values[0].type != SliceType("uintptr")
                        or not self.scalar_owner_local(values[0].token.text)):
                    raise GoDiagnostic(expr.token, "append requires the proved scalar slice owner")
                coerce(values[1], "uintptr")
                expr.kind, expr.type = "managed_scalar_append", values[0].type
                return
            if name in ("min", "max"):
                self.minmax(expr)
                return
            if name == "copy":
                from .standard_library import check_copy
                check_copy(self, expr)
                return
            if name == "clear" and len(expr.args) == 1:
                arg = expr.args[0]
                self.expression(arg)
                if isinstance(underlying(arg.type), SliceType):
                    borrow_span(arg)
                    expr.kind, expr.type = "variadic_clear", "void"
                    return
            if name in ("len", "cap"):
                if len(expr.args) != 1:
                    raise GoDiagnostic(expr.token, name + " requires one argument")
                arg = expr.args[0]
                self.expression(arg)
                dtype = underlying(arg.type)
                if isinstance(dtype, PointerType):
                    dtype = underlying(dtype.element)
                expr.type = "int"  # Both builtins are typed int, including constants.
                if is_byte_sequence_parameter(arg.type):
                    assert self.abstract_function, "abstract byte sequence escaped declaration checking"
                    if name != "len":
                        raise GoDiagnostic(expr.token, "cap is not permitted by the byte sequence constraint")
                    expr.kind = "generic_sequence_len"
                    return
                if isinstance(dtype, SliceType):
                    if (self.managed_scalar_local(dtype, arg.token.text)
                            and (name == "len" or self.managed_scalar_execution
                                 and self.function.scalar_slice_consumer_proof is not None)):
                        expr.kind = "managed_scalar_" + name
                    elif name == "len" and dtype == SliceType("uint8") and self.bounded_byte_local(arg.token.text):
                        expr.kind = "bounded_byte_len"
                    else:
                        borrow_span(arg)
                        expr.kind = 'variadic_'+name
                elif isinstance(dtype, ArrayType):
                    expr.kind = "array_len"
                    expr.constant = None if has_evaluated_call(arg) else dtype.count
                elif name == "len" and is_string(arg.type):
                    expr.kind = "string_len"
                    expr.constant = len(arg.constant) if arg.constant is not None else None
                else:
                    raise GoDiagnostic(expr.token, name + " requires an admitted array" + (" or string" if name == "len" else ""))
                return
            if name in ("print", "println", "panic"):
                # Parentheses are a flag on the same node, so (e) is the operand too.
                operand = expr.args[0] if name == "panic" and len(expr.args) == 1 else None
                previous, self.panic_operand = getattr(self, 'panic_operand', None), operand
                try:
                    values = self.values(expr.args)
                finally:
                    self.panic_operand = previous
                if name == "panic" and len(values) != 1:
                    raise GoDiagnostic(expr.token, "panic requires exactly one argument")
                for argument in values:
                    if argument.type == "void":
                        raise GoDiagnostic(argument.token, "void function call used as a value")
                    if argument.type == "untyped nil" and name != "panic":
                        raise GoDiagnostic(argument.token, "cannot print untyped nil")
                    if getattr(argument, 'runtime_error', None) is not None:
                        continue
                    if is_float(argument.type):
                        raise UnsupportedGo(argument.token, 'go.unsupported.floating-types',
                                            "printing floating values requires runtime floating-point formatting")
                    if not (is_integer(argument.type) or is_boolean(argument.type) or is_string(argument.type)):
                        raise UnsupportedGo(argument.token, 'go.unsupported.builtin-io',
                                            "non-scalar or nil builtin payload requires shared interface/runtime support")
                    if name == "panic" and isinstance(argument.type, DefinedType):
                        for method_name in ("Error", "String"):
                            method = argument.type.methods.get(method_name)
                            if (method is not None and len(method.params) == 1 and
                                    method.result == "string" and
                                    not isinstance(method.receiver[1], PointerType)):
                                raise UnsupportedGo(argument.token, 'go.unsupported.builtin-io',
                                                    "panic formatting methods require shared interface/runtime support")
                    coerce(argument, default_type(argument.type))
                expr.kind, expr.type = "builtin_io", "void"
                return
            if name in TYPE_NAMES or name in owner.types or name in self.type_bindings:
                target = (self.type_bindings[name] if name in self.type_bindings else
                          TYPE_NAMES[name] if name in TYPE_NAMES else owner.resolve_type_declaration(owner.types[name]))
                self.conversion(expr, target)
                return
            function = owner.functions.get(name)
            if function is None:
                label = "unsupported builtin " if name in PREDECLARED else "undefined function "
                raise GoDiagnostic(expr.token, label + name)
            self.call(expr, function)
            return
        for arg in expr.args:
            self.expression(arg)
        if kind == "receive":
            channel = expr.args[0]
            self.expression(channel)
            # Like send, no successfully typed operand can be a channel yet.
            raise GoDiagnostic(channel.token, "cannot receive from a non-channel value")
        if kind == "unary":
            arg = expr.args[0]
            if expr.value == "&":
                checked = self.address_of(arg, expr.token)
                expr.kind, expr.type = checked.kind, checked.type
                expr.pointer_depth, expr.pointer_nonnull = checked.pointer_depth, checked.pointer_nonnull
                return
            if expr.value == "*":
                checked = self.dereference(arg)
                expr.kind, expr.type = checked.kind, checked.type
                expr.addressable, expr.storage_depth = True, checked.storage_depth
                return
            expr.type = arg.type
            if expr.value == "!":
                if not is_boolean(arg.type):
                    raise GoDiagnostic(expr.token, "logical not requires bool")
            elif expr.value in ("+", "-") and is_float(arg.type):
                pass
            elif is_float(arg.type):
                raise GoDiagnostic(arg.token, f"operator {expr.value} not defined on {arg.type}")
            elif not is_integer(arg.type):
                raise GoDiagnostic(expr.token, "integer unary operation requires integer")
            if arg.constant is not None:
                value = arg.constant
                mask = -1 if not is_integer(arg.type) or integer_signed(arg.type) else (1 << integer_bits(arg.type)) - 1
                expr.constant = {"+": lambda: value, "-": lambda: -value,
                                 "^": lambda: value ^ mask, "!": lambda: not value}[expr.value]()
            check_representable(expr)
            return
        if kind == "binary":
            self.binary(expr)
            return
        raise GoDiagnostic(expr.token, "unsupported expression " + kind)

    def applied_operand(self, expr):
        base = expr.args[0] if expr.kind == 'index' else expr.callee
        if base.kind == 'name':
            name = TypeName(base.token)
        elif (base.kind == 'selector' and base.args[0].kind == 'name' and
              base.args[0].value in self.imports.get(base.token.filename, {}) and
              self.lexical_binding(base.args[0].value) is None):
            if base.args[0].parenthesized:
                raise GoDiagnostic(base.token, 'selector requires an unparenthesized imported package name')
            name = TypeName(base.token, base.args[0].value)
        else:
            return None
        return self.named_application(name, expr.args[1:] if expr.kind == 'index' else expr.args,
                                      expressions=True)

    def type_operand(self, expr):
        if expr.kind in ('index', 'type_apply'):
            return self.applied_operand(expr)
        if expr.kind == "type":
            return self.resolve_type(expr.value)
        if expr.kind == "unary" and expr.value == "*":
            element = self.type_operand(expr.args[0])
            if element is None:
                return None
            if contains_parameter(element):
                raise UnsupportedGo(expr.token, 'go.unsupported.generic-boundaries',
                                    'dependent pointer layouts require abstract lifetime checking')
            if interface_type(element) is not None:
                raise UnsupportedGo(expr.token, 'go.unsupported.interface-types',
                                    "pointers to interface storage require a runtime storage contract")
            if is_pointer(element):
                raise UnsupportedGo(expr.token, 'go.unsupported.pointer-storage',
                                    "pointer-bearing pointees require a recursive lifetime/storage contract")
            return PointerType(element)
        if expr.kind == "name":
            local = self.lexical_binding(expr.value)
            if isinstance(local, TypeDeclaration):
                return self.resolve_type_declaration(local)
            if local is not None:
                return None
            if expr.value in self.type_bindings:
                return self.type_bindings[expr.value]
            owner = self.dot_imported(expr.token) or self
            if expr.value in owner.globals:
                return None
            if expr.value in owner.types:
                return owner.resolve_type_declaration(owner.types[expr.value])
            return TYPE_NAMES.get(expr.value)
        if expr.kind == "selector":
            base = expr.args[0]
            if (base.kind == "name" and base.value in self.imports.get(expr.token.filename, {})
                    and not any(base.value in scope for scope in self.scopes)):
                if base.parenthesized:
                    raise GoDiagnostic(base.token, "selector requires an unparenthesized imported package name")
                owner = self.imported(base.value, expr.token)
                declaration = owner.types.get(expr.value)
                return owner.resolve_type_declaration(declaration) if declaration else None
        return None

    def field_access(self, field, token):
        if field.package and field.package != (self.package_path or "<main>"):
            raise GoDiagnostic(token, "cannot access unexported struct field " + field.name)

    def make_size(self, size, form):
        self.expression(size)
        value = size.constant
        untyped_real = (isinstance(size.type, str) and size.type.startswith("untyped ")
                        and is_float(size.type) and value is not None)
        if not (is_integer(size.type) or untyped_real):
            raise GoDiagnostic(size.token, f"{form} size must be an integer")
        if value is not None and not (0 <= value <= integer_bounds("int")[1] and value == int(value)):
            raise GoDiagnostic(size.token, f"{form} size must be a nonnegative int")
        return int(value) if value is not None else None

    def check_make_slice(self, expr):
        if len(expr.args) not in (2, 3):
            raise GoDiagnostic(expr.token, "make(slice) requires a type, length and optional capacity")
        dtype = self.resolve_type(expr.args[0].value, signature=True)
        length = self.make_size(expr.args[1], "make(slice)")
        capacity = self.make_size(expr.args[2], "make(slice)") if len(expr.args) == 3 else length
        known = length is not None and capacity is not None
        if known and length > capacity:
            raise GoDiagnostic(expr.args[1].token, "make(slice) length cannot exceed capacity")
        proof = getattr(self.function, "bounded_byte_proof", None)
        if proof is not None and expr is proof.allocation and known and dtype == SliceType("uint8"):
            expr.kind, expr.type = "bounded_byte_make", dtype
            return
        failure = UnsupportedGo(expr.token, 'go.unsupported.slice-storage',
                                "make(slice) requires owned slice backing storage")
        failure.byte_span_extent = (FixedByteExtent(length, capacity, byte_backing_plan())
                                    if known and dtype.element == "uint8" else None)
        raise failure

    def minmax(self, expr):
        """Ordered scalar builtins, with one common source type for all inputs.

        Do not fold pairwise before checking every operand: a later typed
        argument must still constrain an earlier, non-selected constant.
        A sole multi-result call is expanded once by the ordinary value owner.
        """
        arguments = self.values(expr.args)
        if not arguments:
            raise GoDiagnostic(expr.token, expr.value + " requires at least one argument")
        for argument in arguments:
            if is_float(argument.type):
                raise UnsupportedGo(argument.token, 'go.unsupported.floating-types',
                                    expr.value + " of floating values requires NaN and signed-zero ordering")
            if not (is_integer(argument.type) or is_string(argument.type)):
                raise GoDiagnostic(argument.token, expr.value + " requires ordered integer or string arguments")
        first = arguments[0]
        numeric = is_integer(first.type)
        common = first.type
        untyped = ("untyped int", "untyped rune") if numeric else ("untyped string",)
        for argument in arguments[1:]:
            dtype = argument.type
            if is_integer(dtype) != numeric:
                raise GoDiagnostic(argument.token, "mismatched " + expr.value + " argument types")
            if common == dtype:
                continue
            if common in untyped:
                common = ("untyped rune" if numeric and dtype in untyped
                          and "untyped rune" in (common, dtype) else dtype)
            elif dtype not in untyped:
                raise GoDiagnostic(argument.token, "mismatched " + expr.value + " argument types")
        constant = all(argument.constant is not None for argument in arguments)
        # Nonconstant min/max values are typed here, not by an enclosing
        # assignment. This includes min(1 << s), the issue61486 original.
        if not constant:
            common = default_type(common)
        for argument in arguments:
            coerce(argument, common)
        expr.kind, expr.type = "minmax", common
        if constant:
            operation = min if expr.value == "min" else max
            expr.constant = operation(argument.constant for argument in arguments)
            check_representable(expr)
        elif is_string(common) and self.function is not None:
            # Selection reuses immutable descriptors. No concatenation,
            # allocation, aggregate select instruction or runtime helper.
            self.function.temporaries.append(expr)

    def conversion(self, expr, target):
        if len(expr.args) != 1:
            raise GoDiagnostic(expr.token, "conversion requires one argument")
        arg = expr.args[0]
        self.expression(arg)
        if interface_type(target) is not None:
            coerce(arg, target)
            expr.type = target
            return
        if callable_signature(target) is not None:
            if arg.type == 'untyped nil':
                coerce(arg, target)
            elif not same_underlying(target, arg.type):
                raise GoDiagnostic(expr.token, f"invalid conversion from {arg.type} to {target}")
            expr.type = target
            return
        if is_unsafe_pointer(target) or is_unsafe_pointer(arg.type):
            check_unsafe_conversion(expr, arg, target)
            return
        if isinstance(underlying(target), PointerType):
            if arg.type == "untyped nil":
                coerce(arg, target)
            elif not same_underlying(target, arg.type):
                source = underlying(arg.type)
                if (same_underlying_ignoring_tags(target, arg.type) or
                        isinstance(source, PointerType) and not is_named(target) and not is_named(arg.type)
                        and same_underlying_ignoring_tags(source.element, underlying(target).element)):
                    raise UnsupportedGo(expr.token, 'go.unsupported.pointer-conversions',
                                        "pointer conversions between distinct base types are not implemented")
                raise GoDiagnostic(expr.token, f"invalid conversion from {arg.type} to {target}")
            expr.type = target
            expr.pointer_depth, expr.pointer_nonnull = arg.pointer_depth, arg.pointer_nonnull
            return
        if is_string(target) and is_byte_sequence_parameter(arg.type):
            assert self.abstract_function, "abstract byte sequence escaped declaration checking"
            # Conversion is legal for both exact members. This checks only
            # source meaning; the concrete []byte path still needs its own
            # allocation/copy and backing-storage proof. The existing generic
            # session reanalyzes the original body before emitting an instance.
            expr.kind, expr.type = "generic_sequence_string", target
            return
        if is_string(target) and arg.type == SliceType("uint8") and self.bounded_byte_local(arg.token.text):
            proof = self.function.bounded_byte_proof
            if any(expr is returned for returned in proof.copy_returns):
                expr.kind, expr.type = "bounded_byte_string_copy", target
                expr.bounded_string_result = bounded_stack_string_result(proof.capacity)
                return
            raise UnsupportedGo(expr.token, 'go.unsupported.dynamic-string-conversion',
                                "returning bounded bytes requires an independently owned string copy")
        if is_string(target) and is_integer(arg.type):
            if arg.constant is None:
                raise UnsupportedGo(expr.token, 'go.unsupported.dynamic-string-conversion', "integer-to-string conversion requires shared-runtime allocation support")
            codepoint = arg.constant
            if codepoint < 0 or codepoint > 0x10ffff or 0xd800 <= codepoint <= 0xdfff:
                codepoint = 0xfffd
            expr.type, expr.constant = target, chr(codepoint).encode("utf-8")
            return
        source = underlying(arg.type)
        if is_string(target) and isinstance(source, SliceType) and underlying(source.element) in ("uint8", "int32"):
            raise UnsupportedGo(expr.token, 'go.unsupported.dynamic-string-conversion',
                                "slice-to-string conversion requires shared-runtime allocation support")
        if not (same_underlying_ignoring_tags(target, arg.type) or
                is_numeric(target) and is_numeric(arg.type) or
                is_boolean(target) and is_boolean(arg.type) or
                is_string(target) and is_string(arg.type)):
            raise GoDiagnostic(expr.token, f"invalid conversion from {arg.type} to {target}")
        if arg.constant is None and is_untyped_integer(arg.type):
            coerce(arg, target)
        constant = arg.constant
        if constant is not None and is_float(arg.type) and is_integer(target):
            # A constant conversion never truncates (https://go.dev/ref/spec#Conversions).
            if constant.denominator != 1:
                raise GoDiagnostic(arg.token, f"cannot convert constant {float(constant)!r} to {target} (truncated)")
            constant = int(constant)
        expr.type, expr.constant = target, constant
        check_representable(expr)

    def direct_function(self, expression):
        if expression.kind == "name":
            if (any(expression.value in scope for scope in self.scopes) or
                    expression.value in self.type_bindings or expression.value in self.globals):
                return None
            owner = self.dot_imported(expression.token) or self
            return owner.functions.get(expression.value)
        if expression.kind == "selector" and expression.args[0].kind == "name":
            base = expression.args[0]
            if base.value in self.imports.get(expression.token.filename, {}) and not any(base.value in scope for scope in self.scopes):
                if base.parenthesized:
                    raise GoDiagnostic(base.token, "selector requires an unparenthesized imported package name")
                return self.imported(base.value, expression.token).functions.get(expression.value)
        return None

    def require_copied_result_boundary(self, expr, function):
        proof = function.bounded_byte_proof
        if proof is not None and proof.string_copies:
            raise UnsupportedGo(expr.token, 'go.unsupported.dynamic-string-conversion',
                                "copied string result requires an owned call boundary")

    def function_reference(self, expr, function):
        if function.library_binding is not None and function.library_binding.owned_text:
            raise UnsupportedGo(expr.token, "go.unsupported.dynamic-string-concatenation",
                                "an allocating string operation needs a direct call with a result owner")
        if function.managed_byte_equal is not None:
            raise UnsupportedGo(expr.token, 'go.unsupported.slice-storage',
                                "Equal requires exact owned full-byte operands")
        if function.managed_count_fallback is not None:
            raise UnsupportedGo(expr.token, 'go.unsupported.slice-storage',
                                "Count fallback has only its exact owned direct invocation")
        function.references.append(expr)
        self.require_copied_result_boundary(expr, function)
        sig = CallableType(tuple(t for _, t in function.params), function.result, function.variadic)
        require_callable_abi(sig, expr.token)
        expr.kind, expr.type, expr.symbol = "function_ref", sig, function

    def indirect_call(self, expr):
        self.expression(expr.callee)
        sig = callable_signature(expr.callee.type)
        if sig is None:
            raise GoDiagnostic(expr.token, "cannot call non-function " + (expr.value or 'expression'))
        require_callable_abi(sig, expr.token)
        values = self.values(expr.args)
        if len(values) != len(sig.parameters):
            raise GoDiagnostic(expr.token, 'argument count mismatch for function value')
        for argument, parameter in zip(values, sig.parameters):
            coerce(argument, parameter)
        expr.kind, expr.type = 'indirect_call', sig.result

    def call(self, expr, function, *, receiver=None, pointer_receiver_type=None):
        if function.library_binding is not None and function.library_binding.owned_text:
            from .owned_text import check
            check(self, expr, function)
            return
        if function.managed_count_fallback is not None:
            raise UnsupportedGo(expr.token, 'go.unsupported.slice-storage',
                                "Count fallback has only its exact owned direct invocation")
        function.references.append(expr)
        self.require_copied_result_boundary(expr, function)
        if function.library_binding is not None and SliceType("uint8") in function.library_binding.parameters:
            from .standard_library import check_byte_call
            check_byte_call(self, expr, function)
            return
        consumer = getattr(self.function, "scalar_slice_consumer_proof", None)
        producer_call = ((self.source_only or self.managed_scalar_execution)
                         and getattr(self.function, "scalar_slice_owner_proof", None) is not None
                         and self.functions.get(function.token.text) is function)
        consumer_call = (self.managed_scalar_execution and consumer is not None
                         and any(expr is acquisition for acquisition in getattr(
                             consumer, "acquisitions", (getattr(consumer, "acquisition", None),)))
                         and receiver is None and function.result == SliceType(consumer.element))
        if function.native_count_binding is not None and function.token.text == "Count":
            if (not self.managed_scalar_execution or consumer is None
                    or getattr(consumer, "count_call", None) is not expr or receiver is not None):
                raise UnsupportedGo(expr.token, 'go.unsupported.slice-storage',
                                    "Count requires an exact nonescaping full byte owner")
            values = self.values(expr.args)
            if (len(values) != 2 or not (values[0].type == "untyped nil" or
                    values[0].kind == "name" and values[0].type == SliceType("uint8")
                    and self.scalar_owner_local(values[0].token.text))):
                raise UnsupportedGo(expr.token, 'go.unsupported.slice-storage',
                                    "Count first operand must be a proved full byte owner or nil")
            coerce(values[0], SliceType("uint8"))
            coerce(values[1], "uint8")
            expr.type, expr.symbol = function.result, function
            return
        if function.native_byte_compare_binding is not None or function.managed_byte_equal is not None:
            if (not self.managed_scalar_execution or consumer is None
                    or getattr(consumer, "comparison", None) is not expr or receiver is not None):
                raise UnsupportedGo(expr.token, 'go.unsupported.slice-storage',
                                    "managed comparison requires exact nonescaping full byte owners")
            values = self.values(expr.args)
            if (len(values) != 2 or any(
                    not (arg.type == "untyped nil" or arg.kind == "name"
                         and arg.type == SliceType("uint8") and self.scalar_owner_local(arg.token.text))
                    for arg in values)):
                raise UnsupportedGo(expr.token, 'go.unsupported.slice-storage',
                                    "comparison operands must be the proved full byte owners or nil")
            for arg in values:
                coerce(arg, SliceType("uint8"))
            expr.type, expr.symbol = function.result, function
            return
        if function.scalar_slice_owner_proof is not None and not (producer_call or consumer_call):
            raise UnsupportedGo(expr.token, 'go.unsupported.slice-storage',
                                "scalar slice result outside a proved scalar slice owner")
        if getattr(function, "byte_append_summary", None) is not None:
            proof = getattr(self.function, "bounded_byte_proof", None)
            if proof is not None and any(expr is call for call in proof.append_calls):
                values = self.values(expr.args)
                if not values or values[0].type != SliceType("uint8") or not self.bounded_byte_local(values[0].token.text):
                    raise GoDiagnostic(expr.token, "bounded append requires its original local byte owner")
                for value in values[1:]:
                    coerce(value, "uint32")
                expr.kind, expr.type, expr.symbol = "bounded_byte_append", SliceType("uint8"), function
                return
            raise UnsupportedGo(expr.token, 'go.unsupported.slice-storage',
                                "bounded byte helper requires a proved byte-span caller and storage binding")
        if function.type_parameters:
            function = self.generics.select(self, function, expr.args)
        values = self.values(expr.args)
        parameters = function.params[1:] if receiver is not None else function.params
        if pointer_receiver_type is not None:
            # The derived (*T).M function has a *T source receiver, even
            # though the implementation uses the already-owned value ABI.
            parameters = [(parameters[0][0], pointer_receiver_type), *parameters[1:]]
        if function.variadic:
            check_variadic_call(self, expr, function, values, parameters)
            expr.type, expr.symbol = function.result, function
            return
        if len(values) != len(parameters):
            raise GoDiagnostic(expr.token, "argument count mismatch for " + expr.value)
        if receiver is not None:
            coerce(receiver, function.params[0][1])
        for arg, (_, dtype) in zip(values, parameters):
            coerce(arg, dtype)
        if pointer_receiver_type is not None:
            # Keep the source pointer argument unchanged. The CFG validator
            # proves its nullness at the delayed wrapper load after arguments.
            self.dereference(values[0])
        expr.type, expr.symbol, expr.receiver = function.result, function, receiver
        expr.indirect_receiver = pointer_receiver_type is not None

    def binary(self, expr):
        left, right = expr.args
        op = expr.value
        if isinstance(underlying(left.type), SliceType) or isinstance(underlying(right.type), SliceType):
            if op not in ('==','!=') or 'untyped nil' not in (left.type,right.type):
                raise GoDiagnostic(expr.token, 'slice can only be compared to nil')
            view = right if left.type == 'untyped nil' else left
            if (view.type == SliceType("uint8") and self.managed_scalar_execution
                    and self.function.scalar_slice_consumer_proof is not None
                    and self.managed_scalar_local(view.type, view.token.text)):
                expr.kind, expr.type = "managed_scalar_nil_compare", "untyped bool"
                return
            borrow_span(view)
            expr.kind, expr.type = 'variadic_nil_compare', 'untyped bool'
            return
        if callable_signature(left.type) is not None or callable_signature(right.type) is not None:
            if op not in ('==', '!=') or 'untyped nil' not in (left.type, right.type):
                raise GoDiagnostic(expr.token, 'func can only be compared to nil')
            if left.type == 'untyped nil':
                coerce(left, right.type)
            else:
                coerce(right, left.type)
            expr.kind, expr.type = 'func_nil_compare', 'untyped bool'
            return
        if is_error_interface(left.type) or is_error_interface(right.type):
            if op not in ("==", "!="):
                raise GoDiagnostic(expr.token, "interfaces permit only equality and inequality operators")
            target = left.type if is_error_interface(left.type) else right.type
            coerce(left, target)
            coerce(right, target)
            # The admitted domain has no dynamic value: concrete boxing is
            # rejected by coerce. Evaluate both operands, never fold a call.
            expr.kind, expr.type = "error_nil_compare", "untyped bool"
            return
        if isinstance(left.type, TypeParameter) or isinstance(right.type, TypeParameter):
            if left.type != right.type:
                raise GoDiagnostic(expr.token, "mismatched type-parameter operands")
            if op not in ("==", "!=") or not comparable(left.type):
                raise GoDiagnostic(expr.token, "operation is not permitted by the type parameter constraint")
            expr.kind, expr.type = "generic_compare", "untyped bool"
            return
        if (isinstance(underlying(left.type), (ArrayType, StructType)) or
                isinstance(underlying(right.type), (ArrayType, StructType))):
            if op not in ("==", "!="):
                raise GoDiagnostic(expr.token, "aggregates permit only equality and inequality operators")
            if left.type != right.type:
                if same_underlying(left.type, right.type) and not (is_named(left.type) and is_named(right.type)):
                    coerce(right, left.type)
                else:
                    raise GoDiagnostic(expr.token, "mismatched aggregate operand types")
            # First diagnose incompatible operand types (including nil), not
            # a generic constraint on an ordinary concrete array comparison.
            if not comparable(left.type) or not comparable(right.type):
                raise GoDiagnostic(expr.token, "operation is not permitted by the type parameter constraint")
            # Abstract array elements must be comparable independently of
            # concrete calls. Concrete storage still uses admitted leaves;
            # pointer/interface/slice aggregates fail during type resolution.
            if self.function is not None:
                self.function.temporaries.extend((left, right))
            expr.kind, expr.type = "aggregate_compare", "untyped bool"
            return
        if is_pointer(left.type) or is_pointer(right.type):
            if op not in ("==", "!="):
                raise GoDiagnostic(expr.token, "pointers permit only equality and inequality operators")
            if left.type == "untyped nil":
                coerce(left, right.type)
            elif right.type == "untyped nil":
                coerce(right, left.type)
            elif left.type != right.type:
                if same_underlying(left.type, right.type) and not (is_named(left.type) and is_named(right.type)):
                    coerce(right, left.type)
                else:
                    raise GoDiagnostic(expr.token, "mismatched pointer operand types")
            expr.type = "untyped bool"
            return
        if is_string(left.type) or is_string(right.type):
            if not (is_string(left.type) and is_string(right.type)):
                raise GoDiagnostic(expr.token, "mismatched string operand types")
            if left.type != right.type:
                if left.type == "untyped string":
                    coerce(left, right.type)
                elif right.type == "untyped string":
                    coerce(right, left.type)
                else:
                    raise GoDiagnostic(expr.token, "mismatched string operand types")
            if op not in ("+", "==", "!=", "<", "<=", ">", ">="):
                raise GoDiagnostic(expr.token, "unsupported string operator " + op)
            if left.constant is None or right.constant is None:
                if op == "+":
                    raise UnsupportedGo(expr.token, 'go.unsupported.dynamic-string-concatenation', "dynamic string concatenation requires shared-runtime allocation support")
                expr.kind, expr.type = "string_compare", "untyped bool"
                return
            a, b = left.constant, right.constant
            if op == "+":
                from pcc.frontends.go.strings import MAX_STRING_BYTES
                if len(a) + len(b) > MAX_STRING_BYTES:
                    raise UnsupportedGo(expr.token, 'go.unsupported.limit-string-bytes', "string exceeds implementation limit (1 MiB)")
                expr.type, expr.constant = left.type, a + b
            else:
                expr.type = "untyped bool"
                expr.constant = {"==": a == b, "!=": a != b, "<": a < b,
                                 "<=": a <= b, ">": a > b, ">=": a >= b}[op]
            return
        if op in ("<<", ">>"):
            integral_constant(left)
            integral_constant(right)
            for operand in (left, right):
                if is_float(operand.type):
                    raise GoDiagnostic(operand.token, f"shift operand has type {operand.type} and must be integer")
            if not is_integer(left.type) or not is_integer(right.type):
                raise GoDiagnostic(expr.token, "shifts require integer operands")
            if right.constant is not None:
                if right.constant < 0:
                    raise GoDiagnostic(expr.token, "negative shift count")
                if right.constant > MAX_SHIFT_COUNT:
                    raise GoDiagnostic(expr.token, "shift count overflows uint64")
            expr.type = left.type
        else:
            numeric = ("untyped int", "untyped rune", "untyped float")
            untyped = numeric + ("untyped bool",)
            if left.type in untyped and right.type not in untyped:
                coerce(left, right.type)
            elif right.type in untyped and left.type not in untyped:
                coerce(right, left.type)
            elif left.type in numeric and right.type in numeric:
                # Rune follows int and float follows both (constant kinds).
                # Shifts deliberately use only their left operand's kind and
                # do not take this path.
                common = max(left.type, right.type, key=constant_kind)
                coerce(left, common)
                coerce(right, common)
            if left.type != right.type:
                raise GoDiagnostic(expr.token, f"mismatched operand types {left.type} and {right.type}")
            expr.type = left.type
            if op in ("==", "!=", "<", "<=", ">", ">=") and (left.constant is None or right.constant is None):
                if is_untyped_integer(left.type):
                    target = default_type(left.type)
                    coerce(left, target)
                    coerce(right, target)
            if op in ("&&", "||"):
                if not is_boolean(left.type):
                    raise GoDiagnostic(expr.token, "logical operators require bool")
            elif op in ("==", "!="):
                if not is_numeric(left.type) and not is_boolean(left.type):
                    raise GoDiagnostic(expr.token, "unsupported comparison operands")
                expr.type = "untyped bool"
            elif op in ("<", "<=", ">", ">="):
                if not is_numeric(left.type):
                    raise GoDiagnostic(expr.token, "ordered comparison requires integer or floating operands")
                expr.type = "untyped bool"
            elif is_float(left.type) and op not in ("+", "-", "*", "/"):
                raise GoDiagnostic(left.token, f"operator {op} not defined on {left.type}")
            elif not is_numeric(left.type):
                raise GoDiagnostic(expr.token, "arithmetic and bitwise operators require integers")
        if op in ("/", "%"):
            # A constant zero divisor is an error unless a floating dividend
            # is evaluated at run time (IEEE 754 division).
            if right.constant == 0 and (left.constant is not None or is_integer(left.type)):
                raise GoDiagnostic(expr.token, "division by zero")
            # A dynamic divisor is checked at run time: zero panics with
            # runtime.divideError (lowering), never a hardware trap.
        if left.constant is not None and right.constant is not None:
            a, b = left.constant, right.constant
            if op == "<<" and b > MAX_CONSTANT_BITS:
                if a != 0:
                    raise UnsupportedGo(expr.token, 'go.unsupported.limit-constant-precision', "constant exceeds implementation precision limit (4096 bits)")
                expr.constant = 0
            elif op == "/" and is_float(left.type):
                expr.constant = Fraction(a) / Fraction(b)
            elif op in ("/", "%"):
                quotient = abs(a) // abs(b)
                if (a < 0) != (b < 0):
                    quotient = -quotient
                expr.constant = quotient if op == "/" else a - quotient * b
            else:
                operations = {
                    "+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b,
                    "&": lambda: a & b, "|": lambda: a | b, "^": lambda: a ^ b,
                    "&^": lambda: a & ~b, "<<": lambda: a << b, ">>": lambda: a >> b,
                    "==": lambda: a == b, "!=": lambda: a != b, "<": lambda: a < b,
                    "<=": lambda: a <= b, ">": lambda: a > b, ">=": lambda: a >= b,
                    "&&": lambda: a and b, "||": lambda: a or b,
                }
                expr.constant = operations[op]()
            check_representable(expr)
