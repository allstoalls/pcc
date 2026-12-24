"""Pointer reinterpretation, N4659 [expr.reinterpret.cast].

Reuse the existing address representation without granting an access, alignment
or lifetime proof. The cast cannot cast away constness at any pointer level
that both types have. The conversions between a pointer and an integer, and
those of function pointers, are the ones that a C-style cast makes
(cstyle_casts.py).
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.constants import not_constant
from pcc.frontends.cpp.declarators import DeclaratorParser
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import (
    PointerType,
    ReferenceType,
    contains_function,
    is_enum_type,
    pointer_qualification_signature,
    pointer_type,
    preserves_qualifiers,
    unqualified,
)


def casts_away_constness(source, target):
    """[expr.const.cast]/7, for the pointer levels that both types have.

    The source with the qualifiers of the target at these levels must be
    reachable by a qualification conversion ([conv.qual]/3).
    """
    _, before = pointer_qualification_signature(source)
    _, after = pointer_qualification_signature(target)
    return not preserves_qualifiers(before, after)


def _integer(parser, dtype):
    return parser.types.integral(dtype) or is_enum_type(dtype)


def convert(parser, dtype, expression, coord):
    from pcc.frontends.cpp.conditional_expressions import _typed_pointer
    from pcc.frontends.cpp.parser import Expression

    if parser.parsing_template or parser.template_function is not None or parser.instantiating_template:
        raise CppDiagnostic('cpp.unsupported.pointer-templates',
                            'reinterpret_cast in template patterns/replay is not implemented', coord)
    if isinstance(dtype, ReferenceType):
        return _convert_reference(parser, dtype, expression, coord)
    target = unqualified(dtype)
    if not contains_function(expression.dtype):
        expression = parser._decay_array(expression)
    source = unqualified(expression.dtype)
    if target == 'nullptr' or source == 'nullptr' and pointer_type(target):
        raise CppDiagnostic('cpp.invalid-reinterpret-cast',
                            'reinterpret_cast cannot convert nullptr_t to a pointer or produce nullptr_t', coord)
    if _integer(parser, source) and source == target:
        # [expr.reinterpret.cast]/2: the value of the operand.
        parser._require_value(expression)
        return Expression(parser._convert(expression, target, coord), target, constant_fact=not_constant(
            target, 'reinterpret_cast is not a C++17 core constant expression', coord))
    function = contains_function(target) or contains_function(source)
    if (function and pointer_type(target) or pointer_type(target) and _integer(parser, source)
            or (function or pointer_type(source) or source == 'nullptr') and parser.types.integral(target)
            and target != 'bool'):
        from pcc.frontends.cpp.cstyle_casts import convert as convert_representation
        return convert_representation(parser, target, expression, coord, reinterpret=True)
    if not pointer_type(target) or not pointer_type(source):
        raise CppDiagnostic('cpp.invalid-reinterpret-cast',
                            'reinterpret_cast converts only between pointers and integers of their size', coord)
    if casts_away_constness(source, target):
        raise CppDiagnostic('cpp.invalid-reinterpret-cast',
                            'reinterpret_cast cannot cast away constness', coord)
    # Pointees may be incomplete: conversion alone does not require layout or
    # access their storage. Existing object-pointer representation is unchanged,
    # including typed nulls and the address of a pointer-interconvertible object.
    parser._require_value(expression)
    node = _typed_pointer(parser, expression.node, target, coord)
    # [expr.const]/2 excludes reinterpret_cast even when the operand itself
    # carries an address/null constant fact. [basic.start.static]/3 still lets
    # the address of an object initialize static storage without code.
    return Expression(node, target, static_address=expression.static_address, constant_fact=not_constant(
        target, 'reinterpret_cast is not a C++17 core constant expression', coord))


def _convert_reference(parser, dtype, expression, coord):
    """/11: `reinterpret_cast<T &>(x)` is the object of `*reinterpret_cast<T *>(&x)`, and an xvalue for `T &&`."""
    source = expression.xvalue_object if dtype.rvalue and expression.xvalue_object is not None else expression
    if not source.lvalue or source.bit_field:
        raise CppDiagnostic('cpp.invalid-reinterpret-cast',
                            'reinterpret_cast to a reference requires an object that is no bit-field', coord)
    return converted_object(source, convert(
        parser, PointerType(dtype.referent), parser._unary_expression('&', source, coord), coord), dtype, coord)


def converted_object(source, address, dtype, coord):
    """What a cast of the glvalue `source` to the reference type `dtype` denotes."""
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.references import xvalue
    result = Expression(c_ast.UnaryOp('*', address.node, coord), dtype.referent, True,
                        constant_fact=not_constant(unqualified(dtype.referent), 'a cast to a reference', coord),
                        discarded_known=source.discarded_known, discarded_node=source.discarded_node)
    return xvalue(result, coord) if dtype.rvalue else result


def parse(parser, token):
    parser._expect('<')
    dtype = parser._type(check_lowering=False)
    declaration = DeclaratorParser(
        parser.cursor, parser._identifier,
        parse_parameters=parser._sizeof_parameter_syntax,
        parse_array_bound=parser._array_bound,
    ).parse_abstract()
    dtype = parser._alias_declarator_type(declaration, dtype)
    parser._expect('>')
    parser._expect('(')
    expression = parser._expression()
    parser._expect(')')
    return convert(parser, dtype, expression, token.coord)
