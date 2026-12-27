"""Construction of a class prvalue in the object that it initializes.

N4659 [dcl.init]/17.6.1: a prvalue of the object's own class constructs the
object itself, with no temporary and no copy. The object is a declared local,
the caller's result or a temporary of class_temporaries. The plan of the
prvalue emits the calls; the owner of the object destroys it.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.class_result_guards import pending_node
from pcc.frontends.cpp.classes import is_class_type, require_complete
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import PointerType, unqualified


def unsupported(coord, message):
    raise CppDiagnostic('cpp.unsupported.class-result-lifetime', message, coord)


def construct(parser, expression, dtype, address, coord):
    """The statement that constructs `expression` at `address`, a stable pointer."""
    if parser.template_function is not None or parser.instantiating_template:
        unsupported(coord, 'class result ownership in a template Pattern is not implemented')
    dtype = unqualified(dtype)
    if (not is_class_type(dtype) or unqualified(expression.dtype) is not dtype
            or expression.lvalue or expression.assignment_result or not pending_node(expression.node)):
        unsupported(coord, 'only exact same-class prvalues construct directly in result storage')
    require_complete(dtype, coord)
    if address.dtype != PointerType(dtype):
        raise CppDiagnostic('cpp.class-result-destination', 'result storage pointer type mismatch', coord)
    require_usable_destructor(parser, dtype, coord)
    return expression.node.emit_into(parser, address, coord)


def require_usable_destructor(parser, dtype, coord):
    """[class.dtor]/12: the destructor of a constructed object is potentially invoked."""
    destructor = dtype.definition.destructor
    if destructor is None:
        from pcc.frontends.cpp.default_destructors import require_implicit_usable
        require_implicit_usable(dtype.definition, coord)
    else:
        from pcc.frontends.cpp.destructors import check_usable
        check_usable(parser.scope, destructor, coord)


def initialize_local(parser, symbol, expression, coord):
    """The statements of `T name = prvalue;`, whose `;` is already read.

    The caller registers the one destruction of the object.
    """
    from pcc.frontends.cpp.class_temporaries import end_statement
    from pcc.frontends.cpp.parser import Expression
    if symbol.initialization_complete:
        raise CppDiagnostic('cpp.class-result-destination', 'result local was already initialized', coord)
    if not parser.lifetimes.frames:
        unsupported(coord, 'result local needs an active lexical lifetime frame')
    # An object under construction is not const yet ([class.ctor]/5).
    address = Expression(c_ast.UnaryOp('&', c_ast.ID(symbol.c_name, coord), coord),
                         PointerType(unqualified(symbol.dtype)))
    from pcc.frontends.cpp.aggregate_construction import AggregatePrvalue
    from pcc.frontends.cpp.list_objects import owned
    with owned(parser, by_declaration=isinstance(expression.node, AggregatePrvalue)):
        construction = construct(parser, expression, symbol.dtype, address, coord)
    symbol.initialization_complete = True
    symbol.jump_entry = 'initialized'
    return [parser._decl(symbol.c_name, symbol.dtype, coord), end_statement(parser, construction, coord)]
