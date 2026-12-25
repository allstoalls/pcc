"""References at namespace scope, N4659 [dcl.init.ref], [basic.start.static]/2.1.

The storage of the reference is a pointer. It has a constant initializer if the
reference binds to a function or to an object with static storage duration.
Otherwise code stores the address before main, in the order of the definitions
in the unit (dynamic_initialization.py).

Explicit gaps: a reference that extends the lifetime of a temporary object, and
an inline or thread_local reference.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp import constinit
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.types import function_type


def _gap(message, coord):
    raise CppDiagnostic("cpp.unsupported.references", message, coord)


def _constant(parser, expression, dtype, coord):
    """Whether the address of what the reference binds to is a constant."""
    if function_type(expression.dtype):
        return isinstance(expression.node, c_ast.ID)
    if not expression.lvalue or expression.materialized:
        return False
    return parser._unary_expression("&", expression, coord).static_address is not None


def _address(parser, dtype, coord):
    """The initializer ahead as (address, whether it is constant, storage of its temporary objects)."""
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
        constant = _constant(parser, expression, dtype, coord)
        node = end_value(parser, bind(parser, expression, dtype, coord, allow_class=True), dtype, coord)
        return node, constant, parser.temporary_storage
    finally:
        parser.scope, parser.full_expression, parser.temporary_storage = enclosing


def parse(parser, name, dtype, storage, implicit_extern, *, inline):
    """Declare the reference `name`, whose initializer is ahead. Returns its C declarations."""
    from pcc.frontends.cpp.dynamic_initialization import _check_context
    coord = name.coord
    if inline:
        _gap("an inline reference is not implemented", coord)
    _check_context(parser, coord)
    specifier = storage.value if storage is not None else "extern" if implicit_extern else None
    definition = specifier != "extern" or parser._peek().value in ("=", "{", "(")
    fresh = Symbol(name.value, "value", coord, dtype=dtype)
    fresh.requested_language_linkage = parser.language_linkage
    symbol = parser.scope.declare_namespace_object(fresh, definition, specifier)
    first = symbol is fresh
    if first:
        symbol.object_declaration = parser._decl(symbol.c_name, dtype, coord)
        parser.namespace_objects.append(symbol)
    declaration = parser._decl(symbol.c_name, dtype, coord) if definition and not first else symbol.object_declaration
    if not definition:
        symbol.constinit = symbol.constinit or constinit.claim(parser) is not None
        declaration.storage = ["extern"]
        return [declaration] if first else []
    symbol.constinit = symbol.constinit or constinit.claim(parser) is not None
    node, constant, temporaries = _address(parser, dtype, coord)
    constinit.require_constant(symbol, not constant, coord)
    declaration.storage = ["static"] if symbol.internal_linkage else []
    declaration.init = node if constant else c_ast.Constant("int", "0", coord)
    if not constant:
        parser.dynamic_initializers.append(c_ast.Compound(
            [*temporaries, c_ast.Assignment("=", c_ast.ID(symbol.c_name, coord), node, coord)], coord))
    symbol.initialization_complete = True
    return [declaration]


