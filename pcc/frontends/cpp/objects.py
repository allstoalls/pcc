"""Namespace objects with checked identity, linkage and static initialization.

This is not a dynamic-initialization runtime: only target-proven integral/enum
values, zero initialization, null pointers, addresses of declared namespace
objects and static data members, and ordinary string literals (a `const char*`
initialized with the literal's static array, [conv.array]) are admitted. Pure
C++-linkage extern declarations of complete ordinary classes and external
array declarations without initializers create no storage.
Class definitions/lifetime, floating constant evaluation, inline/TLS,
block extern/static and dependent object declarations stay explicit gaps.

Rules: N4659 [basic.def], [basic.link], [basic.start.static], [dcl.init].
ABI: https://itanium-cxx-abi.github.io/cxx-abi/abi.html#mangling
Original implementation; no upstream compiler source is copied.
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type, trivial_special_members
from pcc.frontends.cpp.constants import KNOWN, converted_fact
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.types import ConstType, array_type, is_enum_type, pointer_type, unqualified


def static_initializer(parser, dtype, coord):
    """`= expression` of an object with static storage duration ([basic.start.static]).

    Returns the projected constant initializer and, for integral/enum types,
    its proof. Anything needing dynamic initialization stays explicit.
    """
    equals = parser._accept("=")
    if parser._peek().value == "{":
        raise CppDiagnostic("cpp.unsupported.namespace-object-initialization",
                            "namespace list initialization is not implemented", parser._peek().coord)
    assert equals is not None
    expression = parser._expression()
    parser._require_value(expression)
    return static_value(parser, expression, dtype, coord)


def static_value(parser, expression, dtype, coord):
    """One checked scalar value with static storage: the object or an element."""
    converted = parser._convert(expression, dtype, coord)
    if pointer_type(dtype):
        if expression.null_pointer or expression.static_address is not None:
            # A null pointer is a target pointer constant, not a host int.
            return converted, None
        node = expression.node
        if isinstance(node, c_ast.Constant) and node.type == "string":
            # The literal's array object has static storage; its decayed
            # address is an address constant ([expr.const]/6).
            return converted, None
        raise CppDiagnostic("cpp.unsupported.static-initialization-analysis",
                            "pointer static initializer requires a null constant, a string literal or a namespace object address", coord)
    if parser.types.integral(dtype) or is_enum_type(dtype):
        proof = converted_fact(parser._constant_fact(expression), dtype, parser.types, coord)
        if proof.status != KNOWN:
            raise CppDiagnostic("cpp.unsupported.dynamic-initialization",
                                "initializer is not a modeled target constant; dynamic initialization is not implemented", coord)
        # Static storage needs a typed constant initializer. This does not
        # fold executable expressions or publish a mutable object's proof.
        return parser._enum_constant_expression(dtype, proof.value, coord).node, proof
    raise CppDiagnostic("cpp.unsupported.static-initialization-analysis",
                        "floating static constant evaluation is not implemented", coord)


def static_array_initializer(parser, dtype, coord):
    """`= { ... }` or `{ ... }` of a scalar-element array with static storage.

    Explicit braces only ([dcl.init.aggr]); each element is a static_value and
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
        parser._check_object_type(dtype, coord)

    def element(expression, target, coord):
        parser._require_value(expression)
        return static_value(parser, expression, target, coord)[0]

    return lower_array_initializer(dtype, initializer, parser.types, element), dtype


def zero_initializer(parser, dtype, coord):
    """[dcl.init]/6: a definition without an initializer is zero-initialized."""
    if isinstance(dtype, ConstType):
        raise CppDiagnostic("cpp.const-initializer", "const objects require an initializer", coord)
    zero = c_ast.Constant("int", "0", coord)
    target = c_ast.Typename(None, [], parser._scalar_type(None, dtype, coord), coord)
    return c_ast.Cast(target, zero, coord)


def _check_static_const_record_array(parser, dtype, storage, has_initializer, coord):
    """One fixed array of complete, scalar-member trivial aggregate records."""
    element = dtype.element
    if (parser.scope.kind != "namespace" or parser.language_linkage is not None
            or storage != "static" or not has_initializer or dtype.bound is None
            or not isinstance(element, ConstType) or not is_class_type(element)):
        raise CppDiagnostic("cpp.unsupported.namespace-array-objects",
                            "namespace arrays require static aggregate initialization and ODR rules", coord)
    owner = unqualified(element)
    if (not owner.complete or owner.is_union or not owner.definition.aggregate
            or not trivial_special_members(owner)
            or not all(parser.types.integral(member.dtype)
                       or is_enum_type(member.dtype) or pointer_type(member.dtype)
                       for member in owner.definition.members)):
        raise CppDiagnostic("cpp.unsupported.class-array-lifetime",
                            "static record arrays require a trivial scalar-member aggregate", coord)


def _static_record_array_initializer(parser, dtype, coord):
    from pcc.frontends.cpp.initializers import (
        ListInitializer, lower_aggregate_initializer, parse_initializer_list,
    )

    parser._accept("=")
    if parser._peek().value != "{":
        raise CppDiagnostic("cpp.unsupported.static-initialization-analysis",
                            "static record arrays require explicit braces", coord)
    initializer = parse_initializer_list(parser)

    def member_value(expression, target, where):
        parser._require_value(expression)
        return static_value(parser, expression, target, where)[0]

    values = []
    for clause in initializer.clauses:
        if not isinstance(clause, ListInitializer):
            raise CppDiagnostic("cpp.unsupported.aggregate-brace-elision",
                                "a record array element requires explicit braces", clause.node.coord)
        if len(values) >= dtype.bound:
            raise CppDiagnostic("cpp.too-many-initializers",
                                "too many static record array elements", clause.coord)
        values.append(lower_aggregate_initializer(
            dtype.element, clause, parser.types, member_value, scope=parser.scope,
        ))
    # C zero-fills omitted records and scalar members; no lifetime loop.
    return c_ast.InitList(values, initializer.coord)


def parse_namespace_object(parser, name, dtype, storage, implicit_extern=False):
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
            _check_static_const_record_array(parser, dtype, specifier, has_initializer, coord)
        else:
            # [dcl.array] Only the outermost bound can be omitted. There is
            # no aggregate initialization or tentative definition here.
            from pcc.frontends.cpp.arrays import check_array_element
            leaf = dtype
            while array_type(leaf):
                leaf = leaf.element
                check_array_element(leaf, coord)
            parser._check_object_type(leaf, coord)
    elif is_class_type(dtype):
        owner = unqualified(dtype)
        previous = parser.scope.names.get(name.value)
        linkage = parser.language_linkage or getattr(previous, "language_linkage", "C++")
        # [basic.def]: an extern declaration without an initializer does not
        # define an object. Bind its real class/cv/name identity without
        # allocating storage or requesting initialization/destruction. Neither
        # constructor accessibility nor abstractness constrains this declaration.
        # Definitions, C linkage, incomplete/union/template/internal types and
        # dependent contexts retain their separate, unimplemented owners.
        if (definition or linkage != "C++" or parser.scope.kind != "namespace"
                or not owner.complete or owner.is_union or owner.internal_linkage
                or parser.scope.internal_linkage
                or getattr(owner, "template_origin", None) is not None
                or parser.parsing_template or parser.template_function is not None
                or parser.instantiating_template):
            raise CppDiagnostic("cpp.unsupported.static-class-lifetime",
                                "namespace class objects require lifetime/static initialization semantics", coord)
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
    if definition and array_type(dtype):
        init = _static_record_array_initializer(parser, dtype, coord)
    elif has_initializer:
        init, proof = static_initializer(parser, dtype, coord)
    elif definition:
        init = zero_initializer(parser, dtype, coord)
    if parser._peek().value == ",":
        raise CppDiagnostic("cpp.unsupported.init-declarator-list",
                            "multiple object declarators require separate point-of-declaration processing", parser._peek().coord)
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
