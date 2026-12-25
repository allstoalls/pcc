"""Constant-initialized block arrays, N4659 [dcl.init.aggr], [basic.start.static].

The caller has checked the local-static owner, including inline/template and
switch boundaries. Existing array Sema owns bounds, explicit braces and
narrowing. Typed integral/enum constants and a single dimension of const-char
pointers (string addresses and nulls) reach shared C static storage; no
runtime expression or dynamic-initialization guard is projected.
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.arrays import (
    const_array_elements, deduce_list_bound, lower_array_initializer, parse_string_initializer,
    string_initializer_ahead,
)
from pcc.frontends.cpp.constants import KNOWN, converted_fact
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.initializers import parse_initializer_list
from pcc.frontends.cpp.lowered_unit import required_fact
from pcc.frontends.cpp.objects import static_value
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.types import (
    PointerType, array_type, is_enum_type, member_pointer_type, pointer_type, qualify_const, unqualified,
)


def declare(parser, name, dtype, *, for_init=False):
    leaf = dtype
    while array_type(leaf):
        leaf = leaf.element
    string_pointers = unqualified(dtype.element) == PointerType(qualify_const("char"))
    if not (parser.types.arithmetic_operand(unqualified(leaf)) or is_enum_type(leaf) or pointer_type(leaf)
            or member_pointer_type(leaf)):
        raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                            'local static arrays require scalar elements', name.coord)
    # Do not complete an unknown bound before its initializer is parsed. This
    # also leaves a typedef's shared unknown-bound type unchanged.
    parser._check_object_type(dtype.element if dtype.bound is None else dtype, name.coord)
    symbol = parser.scope.declare(Symbol(
        name.value, 'value', name.coord, dtype=dtype,
        c_name=parser._fresh_projection_name('__pcc_cpp_static_'),
    ))

    def constant_element(expression, target, coord):
        parser._require_value(expression)
        if not string_pointers and not parser.types.integral(target) and not is_enum_type(target):
            return static_value(parser, expression, target, coord)[0]
        if string_pointers:
            node = expression.node
            if not expression.null_pointer and not (
                    isinstance(node, c_ast.Constant) and node.type == "string"):
                raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                                    'local static const-char pointer arrays require string or null elements', coord)
            return static_value(parser, expression, target, coord)[0]
        parser._convert(expression, target, coord)
        proof = converted_fact(required_fact(parser, expression), target, parser.types, coord)
        if proof.status != KNOWN:
            raise CppDiagnostic('cpp.unsupported.dynamic-initialization',
                                'a local static array initializer requires modeled target constants', coord)
        return parser._enum_constant_expression(target, proof.value, coord).node

    stored_text = string_initializer_ahead(parser)
    equals = None if stored_text else parser._accept('=')
    if stored_text:
        initializer, dtype = parse_string_initializer(parser, dtype, name.coord)
        symbol.dtype = dtype
    elif parser._peek().value == '{':
        initializer = parse_initializer_list(parser)
        if dtype.bound is None:
            dtype = deduce_list_bound(dtype, initializer, parser.types)
            parser._check_object_type(dtype, name.coord)
            symbol.dtype = dtype
        initializer = lower_array_initializer(dtype, initializer, parser.types, constant_element)
    elif string_pointers or equals is not None or parser._peek().value == '(':
        raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                            'local static arrays require explicit brace initialization', name.coord)
    else:
        parser._check_object_type(dtype, name.coord)
        if const_array_elements(dtype):
            raise CppDiagnostic('cpp.const-initializer', 'const array elements require initialization', name.coord)
        # Shared static storage zero-initializes a missing initializer without
        # expanding one explicit initializer node per declared element.
        initializer = None
    if parser._peek().value == ',':
        code = 'cpp.unsupported.for-declaration-list' if for_init else 'cpp.unsupported.init-declarator-list'
        raise CppDiagnostic(code, 'multiple static init-declarators are not implemented', parser._peek().coord)
    parser._expect(';')
    symbol.initialization_complete = True
    symbol.jump_entry = 'static'
    # Const array elements do not turn the aggregate into an integral constant
    # expression: no fabricated scalar fact or initializer expression is saved.
    declaration = parser._decl(symbol.c_name, dtype, name.coord, initializer)
    declaration.storage = ['static']
    return declaration
