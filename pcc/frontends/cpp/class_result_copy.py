"""`return x;` that copies or moves an object into the caller's result storage.

N4659 [stmt.return], [dcl.init], [over.match.copy]. The operand is any glvalue
of the result's class. An object that already is the result is not copied
(class_result_objects).
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.types import unqualified


def eligible(expression):
    return ((expression.lvalue or expression.xvalue_object is not None)
            and is_class_type(expression.dtype) and not expression.assignment_result)


def copy_into(parser, expression, destination, coord):
    """The statement that copies `expression` into the result storage."""
    from pcc.frontends.cpp.class_result_lifetimes import require_usable_destructor
    from pcc.frontends.cpp.class_result_objects import require_copy
    from pcc.frontends.cpp.constructors import convert_constructor_argument
    from pcc.frontends.cpp.default_constructors import request_definition
    from pcc.frontends.cpp.exceptions import declare_nonthrowing
    from pcc.frontends.cpp.default_arguments import expand
    from pcc.frontends.cpp.class_template_members import request_body
    from pcc.frontends.cpp.virtual_tables import complete_arguments
    require_usable_destructor(parser, unqualified(expression.dtype), coord)
    selected, expression = require_copy(parser, expression, coord)
    if selected is None:
        return c_ast.Assignment('=', c_ast.UnaryOp('*', destination.node, coord), expression.node, coord)
    request_body(parser, selected, coord)
    declare_nonthrowing(parser, selected)
    arguments = expand(parser, selected, [expression], coord)
    converted = [convert_constructor_argument(parser, arg, target, coord)
                 for arg, target in zip(arguments, selected.parameters)]
    request_definition(parser, selected)
    return c_ast.FuncCall(c_ast.ID(selected.c_name, coord),
                          c_ast.ExprList(
                              [destination.node, *complete_arguments(expression.dtype, coord), *converted], coord), coord)
