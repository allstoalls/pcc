"""static_cast to a pointer or reference type.

N4659 [expr.static.cast]/4: it performs any implicit conversion, which also
selects one of several overloaded functions. /11: a pointer to a base class
converts to a pointer to a class derived from it, when the base is accessible.
Every base subobject is at offset 0 (inheritance.py), so the address stays.
/13: a pointer to void converts to a pointer to an object type. No conversion
may remove a const. The type model has no volatile objects.

Arithmetic casts keep their path in `_explicit_arithmetic_cast`.
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.constants import not_constant
from pcc.frontends.cpp.declarators import DeclaratorParser
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import (
    PointerType,
    ReferenceType,
    const_qualified,
    contains_array,
    contains_function,
    pointer_type,
    unqualified,
)


def convert_pointer(parser, dtype, expression, coord):
    """`static_cast<dtype>(expression)`, where `dtype` is a pointer type."""
    from pcc.frontends.cpp.cstyle_casts import convert
    target, source = unqualified(dtype), unqualified(expression.dtype)
    if pointer_type(source) and unqualified(source.pointee) == 'void' and unqualified(target.pointee) != 'void':
        return _convert_void_pointer(parser, target, expression, coord)
    if parser.parsing_template or parser.template_function is not None:
        raise CppDiagnostic('cpp.unsupported.static-cast',
                            'pointer static_cast in template patterns/replay is not implemented', coord)
    if isinstance(target.pointee, ReferenceType):
        raise CppDiagnostic('cpp.invalid-reference-type', 'a pointer cannot point to a reference', coord)
    if not _to_derived(parser, source, target, coord):
        # Only the check: the value is that of the equivalent cast expression.
        parser._convert(expression, target, coord)
    return convert(parser, target, expression, coord)


def _to_derived(parser, source, target, coord):
    """[expr.static.cast]/11: whether this is `B cv1 *` to `D cv2 *`."""
    from pcc.frontends.cpp.inheritance import derived_to_base, require_accessible_base
    if not pointer_type(source) or not derived_to_base(target.pointee, source.pointee):
        return False
    if const_qualified(source.pointee) and not const_qualified(target.pointee):
        raise CppDiagnostic('cpp.invalid-conversion',
                            'static_cast to a derived class cannot remove pointee const qualification', coord)
    require_accessible_base(parser.scope, unqualified(target.pointee), unqualified(source.pointee), coord)
    return True


def _convert_void_pointer(parser, dtype, expression, coord):
    from pcc.frontends.cpp.parser import Expression

    if parser.parsing_template or parser.template_function is not None or (
            parser.instantiating_template and getattr(parser, 'class_template_instance', None) is None):
        raise CppDiagnostic('cpp.unsupported.static-cast',
                            'pointer static_cast in template patterns/replay is not implemented', coord)
    target, source = unqualified(dtype), unqualified(expression.dtype)
    if contains_function(target) or contains_function(source):
        raise CppDiagnostic('cpp.unsupported.function-pointers',
                            'function-pointer static_cast requires its own conversion rules', coord)
    if (not pointer_type(target) or not pointer_type(source)
            or isinstance(target.pointee, ReferenceType)):
        raise CppDiagnostic('cpp.unsupported.static-cast',
                            'this pointer static_cast requires cv void* and an object-pointer target', coord)
    if const_qualified(source.pointee) and not const_qualified(target.pointee):
        raise CppDiagnostic('cpp.invalid-conversion',
                            'static_cast from void* cannot remove pointee const qualification', coord)
    # Incomplete object types are allowed: converting the address neither
    # needs a layout nor reads the pointed-to object. The cast evaluates the
    # source once and preserves its pointer value.
    parser._require_value(expression)
    typename = c_ast.Typename(None, [], parser._scalar_type(None, target, coord), coord)
    node = c_ast.Cast(typename, expression.node, coord)
    if contains_array(target):
        # Generic C Cast projection erases array pointees. The existing typed
        # declaration owner rebuilds the complete pointer/array shape, at any
        # depth, before returning the value. This matters even for a discarded
        # *cast: an erased void** could otherwise fetch a pointer-sized value
        # from an array object. A builtin pointer temporary needs no class
        # lifetime action or cleanup; only its initializer holds the operand.
        name = parser._fresh_projection_name('__pcc_cpp_static_cast_')
        temporary = parser._decl(name, target, coord, node)
        node = c_ast.StmtExpr(c_ast.Compound([temporary, c_ast.ID(name, coord)], coord), coord)
    # [expr.const]/2 excludes conversion from void* to an object pointer in
    # C++17 core constant expressions. Do not mint a static-address proof.
    return Expression(node, target, constant_fact=not_constant(
        target, 'conversion from void* to an object pointer', coord))


def parse(parser, token):
    parser._expect('<')
    dtype = parser._type(check_lowering=False)
    declaration = DeclaratorParser(
        parser.cursor, parser._identifier,
        parse_parameters=parser._sizeof_parameter_syntax,
        parse_array_bound=parser._array_bound,
    ).parse_abstract()
    parser.cast_type_id = True
    try:
        dtype = parser._alias_declarator_type(declaration, dtype)
    finally:
        parser.cast_type_id = False
    parser._check_value_type(dtype, token)
    parser._expect('>')
    parser._expect('(')
    expression = parser._expression()
    parser._expect(')')
    if getattr(parser, 'class_template_method', None) is not None:
        # [temp.dep.expr]/3, [expr.static.cast]: a member Pattern keeps the
        # typed target and operand; instantiation applies the ordinary rules
        # to the substituted types (static-cast Pattern in _instantiate_expression).
        from pcc.frontends.cpp.parser import Expression
        from pcc.frontends.cpp.templates import Pattern
        return Expression(Pattern('static-cast', token.coord, dtype, [expression]), dtype)
    if isinstance(dtype, ReferenceType) and parser.template_function is None and not parser.parsing_template:
        return _convert_reference(parser, dtype, expression, token.coord)
    return parser._explicit_arithmetic_cast(dtype, expression, token.coord, 'static_cast')


def _convert_reference(parser, dtype, expression, coord):
    """/1, /2 and /4: an lvalue for `T &`, an xvalue for `T &&`. Neither makes an object."""
    from pcc.frontends.cpp.class_values import available
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.references import bind, direct_binding
    referent = dtype.referent
    source = expression.xvalue_object if dtype.rvalue and expression.xvalue_object is not None else expression
    if not source.lvalue or source.bit_field:
        raise CppDiagnostic('cpp.unsupported.static-cast',
                            'static_cast of this expression to a reference requires a temporary object', coord)
    target = ReferenceType(referent)
    if _to_derived(parser, PointerType(source.dtype), PointerType(referent), coord):
        address = parser._unary_expression('&', source, coord).node
        typename = c_ast.Typename(None, [], parser._scalar_type(None, PointerType(referent), coord), coord)
        node = c_ast.UnaryOp('*', c_ast.Cast(typename, address, coord), coord)
    elif direct_binding(source, target):
        node = (source.node if unqualified(source.dtype) == unqualified(referent)
                else c_ast.UnaryOp('*', bind(parser, source, target, coord, allow_class=True), coord))
    elif not dtype.rvalue or unqualified(source.dtype) == unqualified(referent):
        raise CppDiagnostic('cpp.invalid-reference-binding',
                            'static_cast to a reference requires a compatible object and keeps const', coord)
    else:
        raise CppDiagnostic('cpp.unsupported.static-cast',
                            'static_cast of this expression to a reference requires a temporary object', coord)
    same = unqualified(source.dtype) == unqualified(referent)
    result = Expression(node, referent, True, constant_fact=source.constant_fact if same else not_constant(
        unqualified(referent), 'a reference to a base or derived class', coord),
        discarded_known=source.discarded_known and same, discarded_node=source.discarded_node if same else None)
    result.by_value = source.by_value
    if not dtype.rvalue:
        return result
    if is_class_type(referent) and not available(parser, unqualified(referent)):
        raise CppDiagnostic('cpp.unsupported.static-cast',
                            'an rvalue reference to a class with its own copy or move operations is not implemented',
                            coord)
    value = parser._nullptr_rvalue(result)
    value = Expression(value.node, unqualified(referent) if not is_class_type(referent) else referent,
                       null_pointer=value.null_pointer, constant_fact=value.constant_fact,
                       discarded_known=value.discarded_known)
    value.xvalue_object = result
    return value
