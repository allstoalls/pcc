"""`return x;` that copies an object into the caller's result storage.

N4659 [stmt.return], [dcl.init], [over.match.copy]. The operand is any lvalue
of the result's class. An object that already is the result is not copied
(class_result_objects).
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import PointerType, unqualified


def eligible(expression):
    return expression.lvalue and is_class_type(expression.dtype) and not expression.assignment_result


def return_copy(parser, expression, destination, final_return, coord):
    from pcc.frontends.cpp.class_result_prvalues import require_context
    from pcc.frontends.cpp.class_result_abi import classify_result
    from pcc.frontends.cpp.class_result_objects import require_copy
    from pcc.frontends.cpp.constructors import (
        convert_constructor_argument, register_pending_construction,
    )
    from pcc.frontends.cpp.default_constructors import request_definition
    from pcc.frontends.cpp.default_arguments import expand
    from pcc.frontends.cpp.class_template_members import request_body
    dtype = unqualified(parser.return_type)
    require_context(parser, expression.dtype, coord)
    if classify_result(parser, dtype, coord) != 'indirect':
        raise CppDiagnostic('cpp.unsupported.class-value-abi', 'copy result needs owned indirect ABI', coord)
    if destination.dtype != PointerType(dtype):
        raise CppDiagnostic('cpp.class-result-destination', 'copy return destination has wrong type', coord)
    if not isinstance(final_return, c_ast.Return):
        raise TypeError('copy result requires the physical ABI return node')
    require_usable_destructor(parser, dtype, coord)
    cleanup = parser.lifetimes.cleanup(0, coord)
    selected = require_copy(parser, expression, coord)
    if selected is None:
        stored = c_ast.Assignment('=', c_ast.UnaryOp('*', destination.node, coord), expression.node, coord)
        return c_ast.Compound([stored] + cleanup + [final_return], coord)
    request_body(parser, selected, coord)
    register_pending_construction(parser, selected)
    arguments = expand(parser, selected, [expression], coord)
    converted = [convert_constructor_argument(parser, arg, target, coord)
                 for arg, target in zip(arguments, selected.parameters)]
    call = c_ast.FuncCall(c_ast.ID(selected.c_name, coord),
                          c_ast.ExprList([destination.node] + converted, coord), coord)
    request_definition(parser, selected)
    return c_ast.Compound([call] + cleanup + [final_return], coord)


def require_usable_destructor(parser, dtype, coord):
    """[class.dtor]/12: the destructor of a returned object is potentially invoked."""
    destructor = dtype.definition.destructor
    if destructor is None:
        from pcc.frontends.cpp.default_destructors import require_implicit_usable
        require_implicit_usable(dtype.definition, coord)
    else:
        from pcc.frontends.cpp.destructors import check_usable
        check_usable(parser.scope, destructor, coord)
