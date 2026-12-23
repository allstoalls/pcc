"""The lvalue that an assignment yields (N4659 [expr.ass]/1).

`a = b` refers to `a`. Most uses only read the value that was stored, which is
what the C assignment expression gives. A use that needs the object, such as
binding a reference, taking the address or assigning again, evaluates the left
operand once, after the right one, and continues with its address.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.constants import not_constant
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import PointerType, unqualified


def record(result, lhs, value):
    """Keep the operands of the simple assignment that `result` holds."""
    result.assigned = lhs.node, value
    return result


def lvalue(parser, expression, coord):
    """`expression` as an lvalue that names the assigned object."""
    from pcc.frontends.cpp.parser import Expression
    if not expression.assignment_result:
        return expression
    if expression.assigned is None or getattr(expression, "bit_field", False):
        raise CppDiagnostic("cpp.unsupported.syntax",
                            "this use of an assignment result as an lvalue is not implemented", coord)
    target, value = expression.assigned
    dtype = expression.dtype
    if isinstance(target, c_ast.ID):
        body = [c_ast.Assignment("=", target, value, coord), c_ast.UnaryOp("&", target, coord)]
    else:
        stored = parser._fresh_projection_name("__pcc_cpp_assigned_")
        pointer = parser._fresh_projection_name("__pcc_cpp_assigned_to_")
        address = (target.expr if isinstance(target, c_ast.UnaryOp) and target.op == "*"
                   else c_ast.UnaryOp("&", target, coord))
        named = c_ast.ID(pointer, coord)
        body = [parser._decl(stored, unqualified(dtype), coord, value),
                parser._decl(pointer, PointerType(dtype), coord, address),
                c_ast.Assignment("=", c_ast.UnaryOp("*", named, coord), c_ast.ID(stored, coord), coord), named]
    return Expression(c_ast.UnaryOp("*", c_ast.StmtExpr(c_ast.Compound(body, coord), coord), coord), dtype, True,
                      constant_fact=not_constant(unqualified(dtype), "modification of a runtime object", coord))
