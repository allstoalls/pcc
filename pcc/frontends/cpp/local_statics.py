"""Constant-initialized block statics, N4659 [basic.start.static], [stmt.dcl].

Only integral/enum constants, ordinary string addresses for const-char
pointers, explicit-brace arrays and scalar zero initialization are admitted.
The shared C declaration owner supplies persistent internal
storage, not a runtime guard. Dynamic initialization, destruction, inline/ODR
sharing and switch-body declaration hoisting stay gated.
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.constants import KNOWN, converted_fact
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.objects import static_value
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.types import (
    ConstType, PointerType, ReferenceType, array_type, is_enum_type, qualify_const, unqualified,
)


def declare(parser, *, for_init=False):
    keyword = parser._expect('static')
    # A constructor can be bound lazily while a calling function is active.
    # Its member owner, not the caller's current_function, owns this storage.
    owner = parser.member_function or parser.current_function
    if getattr(owner, 'constexpr_function', False):
        raise CppDiagnostic('cpp.invalid-constexpr-function',
                            'a C++17 constexpr function cannot define a static variable', keyword.coord)
    if (owner is None or getattr(owner, 'definition_linkage', None) == 'external_odr'
            or parser.parsing_template or parser.template_function is not None
            or parser.instantiating_template or getattr(parser, 'class_template_method', None) is not None):
        raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                            'local statics require a non-template, non-inline function definition', keyword.coord)
    if parser.switch_contexts:
        # The shared C switch owner rejects initialized declarations crossed
        # by dispatch. Do not erase that protection or reach a backend error.
        raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                            'local statics in switch bodies require declaration hoisting', keyword.coord)
    if parser._peek().value in ('static', 'extern'):
        raise CppDiagnostic('cpp.invalid-storage-specifier',
                            'multiple storage class specifiers', parser._peek().coord)
    dtype = parser._type(storage_specifiers=[keyword])
    name, dtype = parser._declarator(dtype, allow_class_element=True)
    if array_type(dtype):
        from pcc.frontends.cpp.local_static_arrays import declare
        return declare(parser, name, dtype, for_init=for_init)
    if isinstance(dtype, ReferenceType):
        raise CppDiagnostic('cpp.unsupported.references',
                            'static reference initialization is not implemented', name.coord)
    string_pointer = unqualified(dtype) == PointerType(qualify_const("char"))
    if not (parser.types.integral(dtype) or is_enum_type(dtype) or string_pointer):
        raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                            'local statics currently require integral or enum objects', name.coord)
    parser._check_object_type(dtype, name.coord)
    # C's static symbol identity contains the function and projected name.
    # Sibling C++ blocks may reuse a spelling but must not share one object.
    symbol = parser.scope.declare(Symbol(
        name.value, 'value', name.coord, dtype=dtype,
        c_name=parser._fresh_projection_name('__pcc_cpp_static_'),
    ))
    proof = None
    if parser._accept('='):
        if parser._peek().value == '{':
            if not string_pointer:
                raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                                    'local static list initialization is not implemented', name.coord)
            from pcc.frontends.cpp.initializers import ListInitializer, parse_initializer_list
            initializer_list = parse_initializer_list(parser)
            if len(initializer_list.clauses) != 1 or isinstance(initializer_list.clauses[0], ListInitializer):
                raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                                    'local static const-char pointer copy-list initialization requires one literal',
                                    initializer_list.coord)
            expression = initializer_list.clauses[0]
        else:
            expression = parser._expression()
        parser._require_value(expression)
        if string_pointer:
            if not isinstance(expression.node, c_ast.Constant) or expression.node.type != "string":
                raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                                    'a local static const-char pointer requires an ordinary string literal', name.coord)
            initializer, _ = static_value(parser, expression, dtype, name.coord)
        else:
            parser._convert(expression, dtype, name.coord)
            proof = converted_fact(parser._constant_fact(expression), dtype, parser.types, name.coord)
            if proof.status != KNOWN:
                raise CppDiagnostic('cpp.unsupported.dynamic-initialization',
                                    'a local static initializer requires a modeled target constant', name.coord)
            initializer = parser._enum_constant_expression(dtype, proof.value, name.coord).node
    elif parser._peek().value in ('{', '('):
        raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                            'local statics currently require an equals initializer', name.coord)
    else:
        if string_pointer:
            raise CppDiagnostic('cpp.unsupported.static-initialization-analysis',
                                'a local static const-char pointer requires an ordinary string literal', name.coord)
        if isinstance(dtype, ConstType):
            raise CppDiagnostic('cpp.const-initializer', 'const objects require an initializer', name.coord)
        initializer = parser._enum_constant_expression(dtype, 0, name.coord).node
    if parser._peek().value == ',':
        code = 'cpp.unsupported.for-declaration-list' if for_init else 'cpp.unsupported.init-declarator-list'
        raise CppDiagnostic(code, 'multiple static init-declarators are not implemented', parser._peek().coord)
    parser._expect(';')
    symbol.initialization_complete = True
    symbol.jump_entry = 'static'
    if isinstance(dtype, ConstType) and proof is not None:
        symbol.constant_fact = proof
    declaration = parser._decl(symbol.c_name, dtype, name.coord, initializer)
    declaration.storage = ['static']
    return declaration
