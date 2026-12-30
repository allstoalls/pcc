"""GNU vector types: a typedef with the attribute `vector_size`, and the operators of its values.

GCC, "Using Vector Instructions through Built-in Functions". A vector holds a
power of two of integers or floating-point numbers. An operator applies to
each element, without the promotion of small integers. A comparison gives a
vector of signed integers in which every bit of an element is set where it
holds. A scalar operand stands for a vector of its value, if the element type
can hold it.

The C frontend owns the code of these operations. This module checks the
operands and gives each expression its C++ type. The logical operators, a
vector as the condition of `?:` and operands that differ in the sign of their
elements are not implemented.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.constants import KNOWN, unmodeled
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import (
    FLOAT_RANKS, ConstType, PointerType, VectorType, array_type, c_type_names, qualify_const, qualify_volatile, unqualified,
    vector_type, volatile_qualified,
)

_COMPARISONS = ("==", "!=", "<", "<=", ">", ">=")
_ARITHMETIC = ("+", "-", "*", "/")
_INTEGRAL = ("%", "&", "|", "^", "<<", ">>")
_SIGNED = {1: "signed char", 2: "short", 4: "int", 8: "long"}
_REASON = "the elements of a vector are not modeled"


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.vector-types", message, coord)


def _invalid(coord, message):
    raise CppDiagnostic("cpp.invalid-operands", message, coord)


def _value(node, dtype, coord, lvalue=False):
    from pcc.frontends.cpp.parser import Expression
    return Expression(node, dtype, lvalue, constant_fact=unmodeled(unqualified(dtype), _REASON, coord))


def _positive(parser, coord):
    from pcc.frontends.cpp.lowered_unit import constant_argument
    parser._expect("(")
    expression = constant_argument(parser, parser._expression, coord)
    parser._expect(")")
    fact = expression.constant_fact
    if not parser.types.integral_operand(expression.dtype) or fact is None or fact.status != KNOWN or fact.value <= 0:
        raise CppDiagnostic("cpp.invalid-attribute", "the attribute requires a positive integral constant", coord)
    return fact.value


def typedef_attributes(parser, dtype):
    """The type that the GNU attributes after a typedef-name or before the `;` of an alias give it.

    `aligned` is implemented for a vector, and only to lower its alignment.
    """
    from pcc.frontends.c.codegen.c_gnu_attributes import INERT
    from pcc.frontends.cpp.inline_constructors import _balanced
    size = alignment = None
    while parser._peek().value == "__attribute__":
        first = parser.cursor.take()
        parser._expect("(")
        parser._expect("(")
        while not parser._accept(")"):
            if parser._accept(","):
                continue
            token = parser.cursor.take()
            spelling = token.value
            name = spelling[2:-2] if spelling.startswith("__") and spelling.endswith("__") else spelling
            if name == "vector_size":
                size = _positive(parser, token.coord)
            elif name == "aligned" and parser._peek().value == "(":
                alignment = _positive(parser, token.coord)
            elif name not in INERT:
                raise CppDiagnostic("cpp.unsupported.attributes",
                                    "the GNU attribute '" + spelling + "' is not implemented here", first.coord)
            elif parser._peek().value == "(":
                _balanced(parser, "(")
        parser._expect(")")
    if size is not None:
        dtype = _vector(parser, dtype, size, first.coord)
    if alignment is not None:
        plain = unqualified(dtype)
        if not vector_type(plain) or alignment > parser.types.vector_alignment(plain):
            raise CppDiagnostic("cpp.unsupported.attributes",
                                "the GNU attribute 'aligned' is implemented to lower the alignment of a vector only",
                                first.coord)
        if alignment & (alignment - 1):
            raise CppDiagnostic("cpp.invalid-alignment", "alignment must be a power of two", first.coord)
        dtype = _qualified(VectorType(plain.element, plain.count, alignment), dtype)
    return dtype


def _qualified(dtype, source):
    if volatile_qualified(source):
        dtype = qualify_volatile(dtype)
    return qualify_const(dtype) if isinstance(source, ConstType) else dtype


def _vector(parser, dtype, size, coord):
    from pcc.frontends.cpp.templates import dependent
    element = unqualified(dtype)
    if dependent(element):
        unsupported(coord, "a vector of a dependent type is not implemented here")
    if element == "bool" or not (parser.types.integral(element) or element in FLOAT_RANKS and element != "long double"):
        raise CppDiagnostic("cpp.invalid-vector-type", "a vector holds integers or floating-point numbers", coord)
    width = parser.types.width(element) // 8
    count = size // width
    if size % width or count & (count - 1):
        raise CppDiagnostic("cpp.invalid-vector-type",
                            "the size of a vector is a power of two of the size of its elements", coord)
    return _qualified(VectorType(element, count), dtype)


def require_natural_alignment(dtype, coord):
    """The C type of a vector has its natural alignment, which would move a member of a lowered one."""
    dtype = unqualified(dtype)
    while array_type(dtype):
        dtype = unqualified(dtype.element)
    if vector_type(dtype) and dtype.alignment is not None:
        unsupported(coord, "a member whose vector type has a lowered alignment is not implemented")


def c_type(name, dtype, qualifiers, coord):
    """The type in C. Its size is the product of the count and `sizeof` the element."""
    element = c_ast.IdentifierType(c_type_names(dtype.element), coord)
    width = c_ast.UnaryOp("sizeof", c_ast.Typename(None, [], c_ast.TypeDecl(None, [], element, coord), coord), coord)
    size = c_ast.BinaryOp("*", c_ast.Constant("int", str(dtype.count), coord), width, coord)
    return c_ast.TypeDecl(name, qualifiers, c_ast.VectorType(element, size, coord), coord)


def mask_type(dtype, types):
    """The type of a comparison: signed integers of the width of the elements."""
    return VectorType(_SIGNED[types.width(dtype.element) // 8] if types.width("long") == 64
                      or types.width(dtype.element) < 64 else "long long", dtype.count)


def _operand(parser, expression, dtype, coord):
    """The C operand: the vector itself, or a scalar of the element type."""
    source = unqualified(expression.dtype)
    if vector_type(source):
        if source.count != dtype.count or source.element != dtype.element:
            if source.element not in FLOAT_RANKS and dtype.element not in FLOAT_RANKS and (
                    parser.types.vector_size(source) == parser.types.vector_size(dtype)):
                unsupported(coord, "an operation on vectors of different integers is not implemented")
            _invalid(coord, "the operands are vectors of different types")
        return expression.node
    types, element, fact = parser.types, dtype.element, parser._constant_fact(expression)
    if not types.arithmetic_operand(source):
        _invalid(coord, "the other operand of a vector is a vector or an arithmetic value")
    known = fact is not None and fact.status == KNOWN
    integral, floating = types.integral_operand(source), element in FLOAT_RANKS
    if integral and floating:
        exact = known or types.width(source) <= {"__fp16": 11, "float": 24, "double": 53}[element]
    elif integral:
        width = types.width(element)
        exact = -(1 << width - 1) <= fact.value < 1 << width if known else types.width(source) <= width
    else:
        exact = floating and (known or FLOAT_RANKS[source] <= FLOAT_RANKS[element])
    if not exact:
        _invalid(coord, "the element type of the vector cannot hold every value of the scalar operand")
    return parser._convert(expression, element, coord, force=True)


def binary(parser, operator, lhs, rhs, coord):
    left, right = unqualified(lhs.dtype), unqualified(rhs.dtype)
    dtype = left if vector_type(left) else right
    if operator in ("&&", "||"):
        unsupported(coord, "the logical operators of vectors are not implemented")
    if operator not in (*_COMPARISONS, *_ARITHMETIC, *_INTEGRAL):
        _invalid(coord, "a vector has no operator '" + operator + "'")
    if operator in _INTEGRAL and dtype.element in FLOAT_RANKS:
        _invalid(coord, "operator requires vectors of integers")
    # The result of a comparison is a value of its own type, without the alignment of a typedef.
    result = mask_type(dtype, parser.types) if operator in _COMPARISONS else VectorType(dtype.element, dtype.count)
    return _value(c_ast.BinaryOp(operator, _operand(parser, lhs, dtype, coord), _operand(parser, rhs, dtype, coord),
                                 coord), result, coord)


def unary(parser, operator, expression, coord):
    dtype = unqualified(expression.dtype)
    if operator == "!":
        unsupported(coord, "the logical operators of vectors are not implemented")
    if operator not in ("+", "-", "~") or operator == "~" and dtype.element in FLOAT_RANKS:
        _invalid(coord, "a vector of this type has no unary operator '" + operator + "'")
    return _value(c_ast.UnaryOp(operator, expression.node, coord), VectorType(dtype.element, dtype.count), coord)


def cast(parser, target, expression, coord):
    """The same bits as a vector or an integer of the same size. `target` is unqualified."""
    types, source = parser.types, unqualified(expression.dtype)
    sizes = []
    for dtype in (target, source):
        if not vector_type(dtype) and not types.integral_operand(dtype):
            raise CppDiagnostic("cpp.invalid-conversion",
                                "a vector converts to a vector or an integer of its size only", coord)
        sizes.append(types.vector_size(dtype) if vector_type(dtype) else types.width(dtype) // 8)
    if sizes[0] != sizes[1]:
        raise CppDiagnostic("cpp.invalid-conversion", "the sizes of a vector and its converted value differ", coord)
    typename = c_ast.Typename(None, [], parser._scalar_type(None, target, coord), coord)
    return _value(c_ast.Cast(typename, expression.node, coord), target, coord)


def elements(dtype, initializer, types, convert):
    """The C initializer that a braced list gives a vector: its elements, or another vector of the same type."""
    from pcc.frontends.cpp.initializers import ListInitializer, _lower_scalar
    dtype, clauses = unqualified(dtype), initializer.clauses
    if len(clauses) == 1 and not isinstance(clauses[0], ListInitializer) and vector_type(clauses[0].dtype):
        return convert(clauses[0], dtype, initializer.coord)
    if len(clauses) > dtype.count:
        raise CppDiagnostic("cpp.too-many-initializers", "too many initializers for the vector", initializer.coord)
    return c_ast.InitList([_lower_scalar(dtype.element, clause, types, convert, initializer.coord)
                           for clause in clauses]
                          or [c_ast.Constant("int", "0", initializer.coord)], initializer.coord)


def listed(parser, dtype, initializer, coord):
    """The value that a braced list gives a vector."""
    dtype = unqualified(dtype)
    node = elements(dtype, initializer, parser.types, parser._convert)
    if isinstance(node, c_ast.InitList):
        typename = c_ast.Typename(None, [], parser._scalar_type(None, dtype, coord), coord)
        node = c_ast.CompoundLiteral(typename, node, coord)
    return _value(node, dtype, coord)


def functional(parser, dtype, coord):
    """`V(...)` or `V{...}` after the type."""
    from pcc.frontends.cpp.initializers import ListInitializer, parse_initializer_list
    dtype = unqualified(dtype)
    if parser._peek().value == "{":
        return listed(parser, dtype, parse_initializer_list(parser), coord)
    parser._expect("(")
    if parser._accept(")"):
        return listed(parser, dtype, ListInitializer([], coord), coord)
    expression = parser._expression()
    parser._expect(")")
    return cast(parser, dtype, expression, coord)


def subscript(parser, left, right, coord):
    """`v[i]`: the element, which is an lvalue if the vector is one."""
    if vector_type(right.dtype) or not parser.types.integral_operand(right.dtype):
        raise CppDiagnostic("cpp.invalid-subscript", "the subscript of a vector is an integral value", coord)
    dtype = unqualified(left.dtype)
    index_type = parser.types.promote(right.dtype)
    name, index = parser._fresh_projection_name("__pcc_cpp_vector_"), parser._fresh_projection_name("__pcc_cpp_index_")
    position = parser._decl(index, index_type, coord, parser._convert(right, index_type, coord))
    if not left.lvalue:
        element = c_ast.ArrayRef(c_ast.ID(name, coord), c_ast.ID(index, coord), coord)
        body = [parser._decl(name, dtype, coord, left.node), position, element]
        return _value(c_ast.StmtExpr(c_ast.Compound(body, coord), coord), dtype.element, coord)
    address = parser._unary_expression("&", left, coord).node
    pointer = parser._decl(name, PointerType(left.dtype), coord, address)
    element = c_ast.ArrayRef(c_ast.UnaryOp("*", c_ast.ID(name, coord), coord), c_ast.ID(index, coord), coord)
    body = c_ast.StmtExpr(c_ast.Compound([pointer, position, c_ast.UnaryOp("&", element, coord)], coord), coord)
    return _value(c_ast.UnaryOp("*", body, coord), _qualified(dtype.element, left.dtype), coord, True)
