"""Const-qualification casts of pointers and objects, N4659 [expr.const.cast], [conv.qual].

Keep every pointer/array level, bound and nominal terminal type. This is not
reinterpret_cast, a base-class adjustment, an int*/void* conversion, or a
claim to implement volatile or member pointers. A cast to a reference denotes
the object of its operand, which must exist.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.constants import unmodeled
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import (
    ArrayType, ConstType, PointerType, ReferenceType, VolatileType, function_type,
    pointer_type, unqualified,
)


def qualification_shape(dtype):
    """The complete P_i/U shape, ignoring only cv at each represented level."""
    if isinstance(dtype, (ConstType, VolatileType)):
        return qualification_shape(dtype.base)
    if isinstance(dtype, PointerType):
        return ('pointer', qualification_shape(dtype.pointee))
    if isinstance(dtype, ArrayType):
        return ('array', dtype.bound, qualification_shape(dtype.element))
    return ('terminal', dtype)


def convert(parser, dtype, expression, coord):
    from pcc.frontends.cpp.parser import Expression
    if parser.parsing_template or parser.template_function is not None or parser.instantiating_template:
        raise CppDiagnostic('cpp.unsupported.const-cast',
                            'const_cast in template patterns/replay is not implemented', coord)
    if isinstance(dtype, ReferenceType):
        return _convert_reference(parser, dtype, expression, coord)
    target = unqualified(dtype)
    expression = parser._decay_array(expression)
    source = unqualified(expression.dtype)
    if not pointer_type(target) or not pointer_type(source):
        raise CppDiagnostic('cpp.invalid-const-cast',
                            'this const_cast requires pointer operands and a pointer target', coord)
    if function_type(target.pointee) or function_type(source.pointee):
        raise CppDiagnostic('cpp.invalid-const-cast',
                            'const_cast cannot convert function pointers', coord)
    if qualification_shape(source) != qualification_shape(target):
        raise CppDiagnostic('cpp.invalid-const-cast',
                            'const_cast may change cv qualifications, not pointer/array shape or terminal type', coord)
    # Incomplete pointees are deliberately permitted: no layout, pointer
    # arithmetic, dereference, or object copy is performed by this conversion.
    parser._require_value(expression)
    typename = c_ast.Typename(None, [], parser._scalar_type(None, target, coord), coord)
    node = c_ast.Cast(typename, expression.node, coord)
    return Expression(node, target, constant_fact=unmodeled(
        target, 'const_cast constant-address evaluation is not implemented', coord))


def _convert_reference(parser, dtype, expression, coord):
    """/4: an lvalue for `T &`, an xvalue for `T &&`."""
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.types import RvalueReferenceType
    held = expression
    if (dtype.rvalue and is_class_type(expression.dtype) and not expression.lvalue and expression.xvalue_object is None
            and unqualified(expression.dtype) == unqualified(dtype.referent)):
        from pcc.frontends.cpp.static_casts import temporary_reference
        held = temporary_reference(parser, RvalueReferenceType(expression.dtype), expression, coord)
    result = _object_reference(parser, dtype, held, coord)
    if held.temporary_object is not None:
        from pcc.frontends.cpp.class_temporaries import keep_object
        keep_object(result, held, lambda whole: _object_reference(parser, dtype, whole, coord), coord)
    return result


def _object_reference(parser, dtype, expression, coord):
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.references import xvalue
    source = expression.xvalue_object if dtype.rvalue and expression.xvalue_object is not None else expression
    if function_type(dtype.referent) or qualification_shape(source.dtype) != qualification_shape(dtype.referent):
        raise CppDiagnostic('cpp.invalid-const-cast',
                            'const_cast may change cv qualifications, not the type of the object', coord)
    if not source.lvalue:
        raise CppDiagnostic('cpp.invalid-const-cast', 'const_cast to a reference requires an object', coord)
    address = parser._unary_expression('&', source, coord).node
    typename = c_ast.Typename(None, [], parser._scalar_type(None, PointerType(dtype.referent), coord), coord)
    result = Expression(c_ast.UnaryOp('*', c_ast.Cast(typename, address, coord), coord), dtype.referent, True,
                        constant_fact=unmodeled(unqualified(dtype.referent), 'const_cast of an object', coord),
                        discarded_known=source.discarded_known, discarded_node=source.discarded_node)
    return xvalue(result, coord) if dtype.rvalue else result


def parse(parser, token):
    parser._expect('<')
    dtype = parser._type(check_lowering=False)
    declaration = parser._type_declarator().parse_abstract()
    dtype = parser._alias_declarator_type(declaration, dtype)
    parser._expect('>')
    parser._expect('(')
    expression = parser._expression()
    parser._expect(')')
    return convert(parser, dtype, expression, token.coord)
