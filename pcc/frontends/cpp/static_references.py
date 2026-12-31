"""References with static storage and constexpr references, N4659 [dcl.init.ref], [basic.start.static]/2.1.

The storage of a namespace reference is a pointer. It has a constant initializer
if the reference binds to a function or to an object with static storage duration.
Otherwise code stores the address before main, in the order of the definitions
in the unit (dynamic_initialization.py).

A constexpr reference has a constant initializer ([dcl.constexpr]/9), so its name
denotes the object that it binds to, also in a constant expression ([expr.const]/2.11).
It needs no storage where no other unit can name it: in a block, as a static data
member, as an inline variable and as a specialization of a variable template.

Explicit gaps: a reference that extends the lifetime of a temporary object, and
an inline or thread_local reference that is not constexpr.
"""
import copy

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp import constinit
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.templates import same_type
from pcc.frontends.cpp.types import PointerType, function_type, unqualified


def _gap(message, coord):
    raise CppDiagnostic("cpp.unsupported.references", message, coord)


def _constant(parser, expression, node, dtype, coord):
    """`node`, the address of what the reference binds to, as a constant, or None."""
    from pcc.frontends.cpp.constant_objects import scalar_initializer
    from pcc.frontends.cpp.parser import Expression
    if function_type(expression.dtype):
        return node if isinstance(expression.node, c_ast.ID) else None
    if not expression.lvalue or expression.materialized:
        return None
    if parser._unary_expression("&", expression, coord).static_address is not None:
        return node
    pointer = PointerType(dtype.referent)
    return scalar_initializer(parser, Expression(node, pointer), pointer, coord)


def _address(parser, dtype, coord):
    """The initializer ahead as (referent, address, whether it is constant, storage of its temporary objects)."""
    from pcc.frontends.cpp.class_temporaries import FullExpression, end_value, extended
    from pcc.frontends.cpp.function_pointers import select
    from pcc.frontends.cpp.references import bind, binds_temporary
    enclosing = parser.scope, parser.full_expression, parser.temporary_storage
    parser.scope, parser.full_expression, parser.temporary_storage = Scope(parser.scope), FullExpression(), []
    try:
        closing = None
        if not parser._accept("="):
            closing = ")" if parser._accept("(") else "}" if parser._accept("{") else None
            if closing is None:
                raise CppDiagnostic("cpp.reference-initializer-required", "a reference requires an initializer", coord)
        expression = select(parser, parser._expression(), dtype, coord)
        parser._require_value(expression, allow_class=True, object_address=True)
        if closing is not None:
            parser._expect(closing)
        if binds_temporary(dtype.referent) or dtype.rvalue:
            expression, statements = extended(parser, expression, dtype, coord)
            if statements:
                _gap("a namespace reference to a temporary object is not implemented", coord)
        address = bind(parser, expression, dtype, coord, allow_class=True)
        constant = _constant(parser, expression, address, dtype, coord)
        node = end_value(parser, address, dtype, coord)
        return _referent(expression, node, dtype, coord), node if constant is None else constant, (
            constant is not None), parser.temporary_storage
    finally:
        parser.scope, parser.full_expression, parser.temporary_storage = enclosing


def _referent(expression, address, dtype, coord):
    """The lvalue of the type that `dtype` refers to, for the object at `address`."""
    from pcc.frontends.cpp.parser import Expression
    if function_type(dtype.referent) or same_type(expression.dtype, dtype.referent):
        return expression
    plain = same_type(unqualified(expression.dtype), unqualified(dtype.referent))
    return Expression(c_ast.UnaryOp("*", address, coord), dtype.referent, True, expression.symbol if plain else None,
                      constant_fact=expression.constant_fact if plain else None)


def bind_constant(parser, symbol):
    """Give the constexpr reference `symbol` its initializer, which is ahead. Returns the constant address."""
    enclosing, parser.unevaluated_depth = parser.unevaluated_depth, 0  # The initializer is evaluated.
    try:
        referent, node, constant, _ = _address(parser, symbol.dtype, symbol.coord)
    finally:
        parser.unevaluated_depth = enclosing
    if not constant:
        named = referent.symbol
        if named is not None and named.kind == "value" and not getattr(named, "namespace_object", False):
            raise CppDiagnostic("cpp.invalid-constexpr-object",
                                "a constexpr reference requires an object with static storage duration", symbol.coord)
        _gap("a constexpr reference is not implemented for this initializer", symbol.coord)
    symbol.constant_referent = referent
    symbol.value_only_constant = symbol.initialization_complete = True
    return node


def named(parser, symbol, coord):
    """The object or function that the name of the constexpr reference `symbol` denotes."""
    from pcc.frontends.cpp.static_data_members import constant_value, object_expression
    referent = symbol.constant_referent
    target = referent.symbol
    if getattr(target, "value_only_constant", False) and not isinstance(referent.node, c_ast.UnaryOp):
        result = constant_value(parser, target, coord)
    elif isinstance(referent.node, c_ast.ID) and getattr(target, "inline_object", None) is not None:
        result = object_expression(parser, target, coord)
    else:
        result = copy.copy(referent)
        result.node = copy.deepcopy(referent.node)
    result.decltype_entity = symbol.dtype
    return result


def initializer(parser, symbol, dtype, coord, constexpr=False):
    """The C initializer of the definition of `symbol`, whose initializer is ahead."""
    if constexpr:
        node, constant, temporaries = bind_constant(parser, symbol), True, []
    else:
        _, node, constant, temporaries = _address(parser, dtype, coord)
    constinit.require_constant(symbol, not constant, coord)
    if constant:
        return node
    parser.dynamic_initializers.append(c_ast.Compound(
        [*temporaries, c_ast.Assignment("=", c_ast.ID(symbol.c_name, coord), node, coord)], coord))
    return c_ast.Constant("int", "0", coord)


def parse(parser, name, dtype, storage, implicit_extern, *, inline, constexpr=False):
    """Declare the reference `name`, whose initializer is ahead. Returns its C declarations."""
    from pcc.frontends.cpp.dynamic_initialization import _check_context
    coord = name.coord
    if inline and not constexpr:
        _gap("an inline reference that is not constexpr is not implemented", coord)
    _check_context(parser, coord)
    if constexpr and parser._peek().value not in ("=", "{", "("):
        raise CppDiagnostic("cpp.invalid-constexpr-object", "a constexpr reference requires an initializer", coord)
    specifier = storage.value if storage is not None else "extern" if implicit_extern else None
    definition = specifier != "extern" or parser._peek().value in ("=", "{", "(")
    fresh = Symbol(name.value, "value", coord, dtype=dtype)
    fresh.requested_language_linkage = parser.language_linkage
    symbol = parser.scope.declare_namespace_object(fresh, definition, specifier)
    first = symbol is fresh
    if inline:
        if not first:
            _gap("an inline definition of a reference declared before is not implemented", coord)
        constinit.claim(parser)
        bind_constant(parser, symbol)
        return []
    if first:
        symbol.object_declaration = parser._decl(symbol.c_name, dtype, coord)
        parser.namespace_objects.append(symbol)
    declaration = parser._decl(symbol.c_name, dtype, coord) if definition and not first else symbol.object_declaration
    if not definition:
        symbol.constinit = symbol.constinit or constinit.claim(parser) is not None
        declaration.storage = ["extern"]
        return [declaration] if first else []
    symbol.constinit = symbol.constinit or constinit.claim(parser) is not None
    declaration.init = initializer(parser, symbol, dtype, coord, constexpr)
    declaration.storage = ["static"] if symbol.internal_linkage else []
    symbol.initialization_complete = True
    return [declaration]


