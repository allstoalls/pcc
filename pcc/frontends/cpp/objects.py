"""Namespace objects with checked identity, linkage and initialization.

Static initialization takes target-proven integral, enumeration and floating
values, zero, null pointers, addresses of functions, declared namespace objects
and static data members (also after a cast to another pointer type), and
ordinary string literals (a `const char*` initialized with the literal's static
array, [conv.array]). A class with trivial special members that holds such
scalars, or an array of either, takes explicit braces, which can complete its
bound. dynamic_initialization.py owns a value that is proven not to be constant.
Pure C++-linkage extern declarations of complete ordinary classes and external
array declarations without initializers create no storage.
Other class objects and lifetimes, inline/TLS, block extern/static and
dependent object declarations stay explicit gaps.

Rules: N4659 [basic.def], [basic.link], [basic.start.static], [dcl.init].
ABI: https://itanium-cxx-abi.github.io/cxx-abi/abi.html#mangling
Original implementation; no upstream compiler source is copied.
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type, require_complete, trivial_special_members
from pcc.frontends.cpp import floating_constants
from pcc.frontends.cpp.constants import KNOWN, converted_fact, not_constant
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.dynamic_initialization import Elements, NotStatic, initialize, not_static
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.types import (
    ConstType, array_type, is_enum_type, member_pointer_type, pointer_type, unqualified,
)


def static_initializer(parser, dtype, coord):
    """`= expression` of an object with static storage duration ([basic.start.static]).

    Returns the projected constant initializer and, for arithmetic and enum
    types, its proof. Raises NotStatic for any other value.
    """
    equals = parser._accept("=")
    if parser._peek().value == "{":
        raise CppDiagnostic("cpp.unsupported.namespace-object-initialization",
                            "namespace list initialization is not implemented", parser._peek().coord)
    assert equals is not None
    from pcc.frontends.cpp.function_pointers import select
    expression = select(parser, parser._expression(), dtype, coord)
    parser._require_value(expression)
    return static_value(parser, expression, dtype, coord)


def static_value(parser, expression, dtype, coord):
    """One checked scalar value with static storage: the object or an element."""
    if member_pointer_type(dtype):
        from pcc.frontends.cpp.member_pointers import constant_fields
        return constant_fields(parser, expression, dtype, coord), None
    if array_type(expression.dtype) and expression.symbol is not None:
        expression = parser._decay_array(expression)
    converted = parser._convert(expression, dtype, coord)
    if pointer_type(dtype):
        from pcc.frontends.cpp.function_pointers import names_function
        if (expression.null_pointer or expression.static_address is not None
                or names_function(parser, expression, dtype, coord)):
            # A null pointer is a target pointer constant, not a host int.
            return converted, None
        node = expression.node
        if isinstance(node, c_ast.Constant) and node.type == "string":
            # The literal's array object has static storage; its decayed
            # address is an address constant ([expr.const]/6).
            return converted, None
        raise not_static(parser, expression, converted, "cpp.unsupported.static-initialization-analysis",
                         "pointer static initializer requires a null constant, a string literal or a namespace object address", coord)
    if parser.types.integral(dtype) or is_enum_type(dtype):
        proof = converted_fact(parser._constant_fact(expression), dtype, parser.types, coord)
        if proof.status != KNOWN:
            raise not_static(parser, expression, converted, "cpp.unsupported.dynamic-initialization",
                             "initializer is not a modeled target constant, and dynamic initialization is not "
                             "implemented here", coord)
        # Static storage needs a typed constant initializer. This does not
        # fold executable expressions or publish a mutable object's proof.
        return parser._enum_constant_expression(dtype, proof.value, coord).node, proof
    proof = converted_fact(parser._constant_fact(expression), dtype, parser.types, coord)
    if proof.status != floating_constants.FLOATING:
        raise not_static(parser, expression, converted, "cpp.unsupported.static-initialization-analysis",
                         "this floating initializer is not a modeled constant", coord)
    return floating_constants.node(proof.value, dtype, coord), proof


def static_array_initializer(parser, dtype, coord, element=None):
    """`= { ... }` or `{ ... }` of an array with static storage.

    Explicit braces only ([dcl.init.aggr]); each scalar is a static_value and
    omitted elements are zero-initialized by the shared C aggregate owner. An
    unknown outer bound is completed by the list. Returns (init, dtype).
    """
    from pcc.frontends.cpp.arrays import deduce_list_bound, lower_array_initializer
    from pcc.frontends.cpp.initializers import parse_initializer_list
    parser._accept("=")
    if parser._peek().value != "{":
        raise CppDiagnostic("cpp.unsupported.static-initialization-analysis",
                            "static arrays require explicit brace initialization", parser._peek().coord)
    initializer = parse_initializer_list(parser)
    if dtype.bound is None:
        dtype = deduce_list_bound(dtype, initializer, parser.types)
        if not is_class_type(dtype.element):
            parser._check_object_type(dtype, coord)
    return lower_array_initializer(dtype, initializer, parser.types, element or static_element(parser),
                                   parser.scope), dtype


def braced_clauses(parser, owner, coord):
    """`= {...}`, `{...}` or `= T{...}` as the list that initializes the class `owner`."""
    from pcc.frontends.cpp.initializers import parse_initializer_list
    from pcc.frontends.cpp.variadic_templates import constant_call, constant_call_ahead
    parser._accept("=")
    if parser._peek().value == "{":
        return parse_initializer_list(parser)
    expression = constant_call(parser) if constant_call_ahead(parser) else parser._expression()
    if unqualified(expression.dtype) is not owner or expression.list_value is None:
        raise CppDiagnostic("cpp.unsupported.static-class-lifetime",
                            "this initializer of a static class object is not implemented", coord)
    return expression.list_value


def _record_initializer(parser, dtype, has_initializer, element, coord):
    from pcc.frontends.cpp.initializers import lower_aggregate_initializer
    if has_initializer:
        clauses = braced_clauses(parser, unqualified(dtype), coord)
        return lower_aggregate_initializer(dtype, clauses, parser.types, element, scope=parser.scope)
    _check_default_initialization(dtype, coord)
    # Zero-initialized by the shared C aggregate owner.
    return c_ast.InitList([], coord)


def _check_default_initialization(dtype, coord):
    """[dcl.init]/7: an object without initializer needs a default constructor."""
    definition = unqualified(dtype).definition
    if definition.default_constructor_deleted:
        raise CppDiagnostic("cpp.deleted-default-constructor",
                            "default constructor of '" + definition.dtype.name + "' is deleted", coord)
    if isinstance(dtype, ConstType) and not definition.const_default_constructible:
        raise CppDiagnostic("cpp.const-initializer", "const class requires initialization of its subobjects", coord)


def define(parser, name, dtype, has_initializer, constexpr, coord):
    """The initializer ahead of a checked object with static storage duration.

    Returns (C initializer, completed type, proof of a scalar's value). A value
    that is proven not constant is stored before main, except for a constexpr
    object, which must have a constant one.
    """
    if array_type(dtype) or is_class_type(dtype):
        elements = Elements(static_element(parser))
        if array_type(dtype):
            init, dtype = array_initializer(parser, dtype, has_initializer, coord, elements.convert)
        else:
            init = _record_initializer(parser, dtype, has_initializer, elements.convert, coord)
        if not elements.finish():
            return init, dtype, None
        initialize(parser, name, dtype, init, coord)
        return c_ast.InitList([], coord), dtype, None
    if not has_initializer:
        return zero_initializer(parser, dtype, coord), dtype, None
    try:
        init, proof = static_initializer(parser, dtype, coord)
        return init, dtype, proof
    except NotStatic as error:
        if constexpr or not error.proven:
            raise
        initialize(parser, name, dtype, error.value, coord)
    # Its value is no constant for later initializers either.
    fact = not_constant(unqualified(dtype), "read of a dynamically initialized object", coord)
    return zero_initializer(parser, unqualified(dtype), coord), dtype, fact


def static_element(parser):
    """The conversion of one scalar element of an aggregate with static storage."""
    from pcc.frontends.cpp.function_pointers import select

    def element(expression, target, coord):
        if is_class_type(target):
            raise CppDiagnostic("cpp.unsupported.static-initialization-analysis",
                                "a static class subobject requires explicit braces or a braced temporary", coord)
        expression = select(parser, expression, target, coord)
        parser._require_value(expression)
        return static_value(parser, expression, target, coord)[0]

    return element


def zero_initializer(parser, dtype, coord):
    """[dcl.init]/6: a definition without an initializer is zero-initialized."""
    if isinstance(dtype, ConstType):
        raise CppDiagnostic("cpp.const-initializer", "const objects require an initializer", coord)
    zero = c_ast.Constant("int", "0", coord)
    target = c_ast.Typename(None, [], parser._scalar_type(None, dtype, coord), coord)
    return c_ast.Cast(target, zero, coord)


def is_record_array(dtype):
    while array_type(dtype):
        dtype = dtype.element
    return is_class_type(dtype)


def check_static_array(parser, dtype, has_initializer, coord):
    """Whether an array of this type can have static storage here."""
    from pcc.frontends.cpp.arrays import check_array_element
    if is_record_array(dtype):
        _check_record_array(dtype, has_initializer, coord)
        return
    check_array_element(dtype.element, coord)
    if dtype.bound is not None:
        parser._check_object_type(dtype, coord)


def array_initializer(parser, dtype, has_initializer, coord, element=None):
    """The definition `T a[N] = { ... };` or `T a[N];` of a checked array."""
    from pcc.frontends.cpp.arrays import const_array_elements, require_complete_array
    if has_initializer:
        return static_array_initializer(parser, dtype, coord, element)
    if dtype.bound is None:
        raise CppDiagnostic("cpp.incomplete-array", "an array definition without an initializer requires its bound", coord)
    require_complete_array(dtype, coord)
    if const_array_elements(dtype) and not _const_default_elements(dtype):
        raise CppDiagnostic("cpp.const-initializer", "const array elements require initialization", coord)
    # Zero-initialized by the shared C aggregate owner.
    return c_ast.InitList([], coord), dtype


def _check_record_array(dtype, has_initializer, coord):
    """Elements of a complete class whose special members are all trivial.

    Such an array needs no code before `main` and none at exit. Its members
    are initialized as static_array_initializer describes, or zeroed.
    """
    from pcc.frontends.cpp.arrays import const_array_elements, require_trivial_record_array
    element = dtype
    while array_type(element):
        element = element.element
    require_complete(element, coord)
    if not trivial_special_members(element):
        raise CppDiagnostic("cpp.unsupported.class-array-lifetime",
                            "a static array requires a class with trivial special members", coord)
    if not has_initializer:
        if dtype.bound is not None and const_array_elements(dtype) and not _const_default_elements(dtype):
            raise CppDiagnostic("cpp.const-initializer", "const array elements require initialization", coord)
        require_trivial_record_array(dtype, coord)


def _const_default_elements(dtype):
    while array_type(dtype):
        dtype = dtype.element
    return is_class_type(dtype) and unqualified(dtype).definition.const_default_constructible


def check_static_record(dtype, coord):
    """A complete class whose special members are trivial needs no code at exit."""
    require_complete(dtype, coord)
    if not trivial_special_members(dtype):
        raise CppDiagnostic("cpp.unsupported.static-class-lifetime",
                            "a static class object requires a class with trivial special members", coord)


def parse_namespace_object(parser, name, dtype, storage, implicit_extern=False, constexpr=False):
    """Bind before initialization; merge declarations of the same entity.

    A prior extern declaration and its later definition retain source order,
    sharing one C++ identity and C name. A later initializer must not be moved
    before the declarations it references. Every C++ definition has an initializer,
    so C tentative-definition rules cannot weaken C++'s one-definition check.
    """
    coord = name.coord
    if name.value == "main" and not parser.scope.namespace_path():
        raise CppDiagnostic("cpp.main-object", "main cannot name a global object", coord)
    has_initializer = parser._peek().value in ("=", "{")
    specifier = storage.value if storage is not None else ("extern" if implicit_extern else None)
    definition = specifier != "extern" or has_initializer
    if array_type(dtype):
        if definition:
            check_static_array(parser, dtype, has_initializer, coord)
        else:
            # [dcl.array] Only the outermost bound can be omitted. There is
            # no aggregate initialization or tentative definition here.
            from pcc.frontends.cpp.arrays import check_array_element
            leaf = dtype
            while array_type(leaf):
                leaf = leaf.element
                check_array_element(leaf, coord, allow_class_element=True)
            if not is_class_type(leaf):
                parser._check_object_type(leaf, coord)
    elif is_class_type(dtype):
        owner = unqualified(dtype)
        # [basic.def]: an extern declaration without an initializer does not
        # define an object. Bind its real class/cv/name identity without
        # allocating storage or requesting initialization/destruction. Neither
        # constructor accessibility, abstractness nor completeness constrains
        # this declaration ([basic.types]/5). Template/internal types and
        # dependent contexts retain their separate owners.
        if (parser.scope.kind != "namespace" or parser.parsing_template or parser.template_function is not None
                or parser.instantiating_template or not definition and (
                    owner.internal_linkage or parser.scope.internal_linkage
                    or getattr(owner, "template_origin", None) is not None)):
            raise CppDiagnostic("cpp.unsupported.static-class-lifetime",
                                "namespace class objects require lifetime/static initialization semantics", coord)
        if definition:
            check_static_record(dtype, coord)
    else:
        parser._check_object_type(dtype, coord)
    fresh = Symbol(name.value, "value", coord, dtype=dtype)
    fresh.requested_language_linkage = parser.language_linkage
    symbol = parser.scope.declare_namespace_object(fresh, definition, specifier)
    first = symbol is fresh
    if first:
        symbol.object_declaration = parser._decl(symbol.c_name, dtype, coord)
        parser.namespace_objects.append(symbol)
    elif (array_type(dtype) and symbol.object_declaration.type.dim is None
          and symbol.dtype.bound is not None):
        symbol.object_declaration.type = parser._scalar_type(symbol.c_name, symbol.dtype, coord)
    decl = (parser._decl(symbol.c_name, dtype, coord)
            if definition and not first else symbol.object_declaration)
    init = None
    proof = None
    symbol.constexpr_object = constexpr
    if definition:
        # [dcl.array]/3: an omitted bound is that of an earlier declaration.
        # Otherwise the initializer completes it.
        init, completed, proof = define(parser, symbol.c_name, symbol.dtype if array_type(dtype) else dtype,
                                        has_initializer, constexpr, coord)
        if completed is not dtype:
            dtype = symbol.dtype = completed
            symbol.object_declaration.type = parser._scalar_type(symbol.c_name, dtype, coord)
            decl.type = parser._scalar_type(symbol.c_name, dtype, coord)
    # A `,` is left for the caller: the next declarator is its own declaration.
    if parser._peek().value != ",":
        parser._expect(";")
    if definition:
        decl.init = init
        decl.storage = ["static"] if symbol.internal_linkage else []
        symbol.initialization_complete = True
        if isinstance(dtype, ConstType) and proof is not None:
            symbol.constant_fact = proof
    elif first:
        decl.storage = ["extern"]
    return decl if first or definition else None
