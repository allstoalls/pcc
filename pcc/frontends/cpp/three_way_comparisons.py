"""C++20: the built-in `a <=> b` ([expr.spaceship] in N4861).

Integers, enumerations and object pointers give std::strong_ordering, floating values
std::partial_ordering. The owned <compare> defines both classes, and its constructor
takes the order as a number. An operand of class type calls an operator function
(rewritten_comparisons.py).
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import contains_function, is_enum_type, pointer_type, unqualified


def _invalid(coord, message):
    raise CppDiagnostic("cpp.invalid-operands", message, coord)


def category(parser, name, coord):
    """The class std::`name`, which only <compare> declares."""
    std = parser.scope.global_scope().names.get("std")
    symbol = None if std is None else std.namespace_scope.names.get(name)
    if symbol is None:
        raise CppDiagnostic("cpp.missing-comparison-category",
                            "'<=>' needs std::" + name + ", which <compare> defines", coord)
    return symbol.dtype


def _operand_type(parser, lhs, rhs, coord):
    """The type that both operands are converted to, and the category of the result."""
    from pcc.frontends.cpp.initializers import check_list_conversion
    from pcc.frontends.cpp.types import FLOAT_RANKS
    left, right = unqualified(lhs.dtype), unqualified(rhs.dtype)
    if is_enum_type(left) and is_enum_type(right):
        if left is not right:
            _invalid(coord, "'<=>' does not compare values of two enumerations")
        return left.underlying, "strong_ordering"
    if pointer_type(left) or pointer_type(right):
        if left == "nullptr" or right == "nullptr" or lhs.null_pointer or rhs.null_pointer:
            _invalid(coord, "'<=>' does not compare a pointer with a null pointer constant")
        dtype = parser._composite_pointer_type(lhs, rhs, coord)
        if contains_function(dtype):
            _invalid(coord, "'<=>' does not order pointers to functions")
        return dtype, "strong_ordering"
    if not parser.types.arithmetic_operand(left) or not parser.types.arithmetic_operand(right):
        _invalid(coord, "'<=>' has no built-in meaning for these operands")
    if (left == "bool") != (right == "bool"):
        _invalid(coord, "'<=>' compares bool only with bool")
    if left == "bool":
        return "bool", "strong_ordering"
    dtype = parser.types.common(left, right)
    floating = dtype in FLOAT_RANKS
    if floating and (is_enum_type(left) or is_enum_type(right)):
        _invalid(coord, "'<=>' does not compare an enumeration with a floating value")
    for operand in (lhs, rhs):
        # /4: no narrowing except from an integer to a floating type.
        if not (floating and parser.types.integral_operand(operand.dtype)):
            check_list_conversion(operand, dtype, parser.types, coord)
    return dtype, "partial_ordering" if floating else "strong_ordering"


def compare(parser, lhs, rhs, coord):
    from pcc.frontends.cpp.class_values import _from_arguments, value
    from pcc.frontends.cpp.parser import Expression
    if parser.template_function is not None:
        raise CppDiagnostic("cpp.unsupported.three-way-comparison",
                            "'<=>' in this template is not implemented", coord)
    if lhs.array_object is not None and rhs.array_object is not None:
        _invalid(coord, "'<=>' does not compare arrays")
    parser._require_value(lhs)
    parser._require_value(rhs)
    dtype, name = _operand_type(parser, lhs, rhs, coord)
    owner = category(parser, name, coord)
    names = [parser._fresh_projection_name("__pcc_cpp_ordered_") for _ in range(2)]
    first, second = (c_ast.ID(item, coord) for item in names)
    declarations = [parser._decl(item, dtype, coord, _converted(parser, operand, dtype, coord))
                    for item, operand in zip(names, (lhs, rhs))]

    def test(operator):
        return c_ast.BinaryOp(operator, first, second, coord)

    def number(text):
        return c_ast.Constant("int", text, coord)
    unordered = (number("0") if name == "strong_ordering" else
                 c_ast.TernaryOp(test("=="), number("0"), number("2"), coord))
    order = c_ast.TernaryOp(test("<"), c_ast.UnaryOp("-", number("1"), coord),
                            c_ast.TernaryOp(test(">"), number("1"), unordered, coord), coord)
    result = _from_arguments(parser, owner, [Expression(order, "int"), parser._literal("int", "0", "nullptr", coord)], coord)
    body = c_ast.Compound([*declarations, result.node], coord)
    return value(c_ast.StmtExpr(body, coord), owner, coord)


def _converted(parser, operand, dtype, coord):
    from pcc.frontends.cpp.parser import Expression
    source = unqualified(operand.dtype)
    if is_enum_type(source) and source.scoped:
        return parser._convert(Expression(operand.node, source.underlying), dtype, coord)
    return parser._convert(operand, dtype, coord)
