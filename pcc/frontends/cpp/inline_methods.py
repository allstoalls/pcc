"""Original-token completed-class binding for ordinary in-class method bodies.

N4659 [class.mem], [class.mfct], [class.dtor], [basic.def.odr]. Constructor
initialization is owned separately; ordinary complete-object destructors share
this token/ODR owner but retain their own body/return rules. Local static/TLS
guards remain boundaries. No source token is rewritten.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic


def static_definitions(owner):
    """Whether the functions that the class `owner` defines are static in this unit.

    They are if the class is in an unnamed namespace, or has a template argument
    from one. The class of a lambda-expression has a name that is unique in the
    unit. Another local class has none, so its functions stay a gap.
    """
    if owner.closure is not None:
        return True
    scope = owner.declaration_scope
    while scope is not None and scope.kind == 'class':
        scope = scope.parent
    return owner.internal_linkage and (scope is None or scope.kind == 'namespace')


def own_definition(symbol):
    """Give a member function that its class defines the linkage of that definition."""
    if not symbol.static_definition and not static_definitions(symbol.class_owner):
        symbol.definition_linkage = 'external_odr'


def define_outside(parser, symbol, declaration, inline, coord):
    """Give an out-of-class definition the linkage of an inline function if it is one.

    [class.mfct]/1, [dcl.inline]: `inline` stands in the class, at the definition
    or at both. Each unit that uses such a function has its own weak definition.
    Call this before the body is bound: its static objects follow the linkage.
    """
    if not (inline or symbol.explicit_inline) or symbol.internal_linkage:
        return
    if getattr(symbol, 'method_virtual', False):
        raise CppDiagnostic('cpp.unsupported.inline-declarations',
                            'an inline definition of a virtual function after its class is not implemented', coord)
    from pcc.backend.definition_linkage import supports_external_odr_function_definitions
    if not supports_external_odr_function_definitions(parser.types.target_triple):
        raise CppDiagnostic('cpp.unsupported.inline-declarations',
                            'external inline functions require external-ODR definition linkage', coord)
    symbol.explicit_inline = True
    symbol.definition_linkage = declaration.definition_linkage = 'external_odr'


def parse_special_definition(parser):
    """`inline` and the definition of a destructor, conversion function or constructor after its class.

    Returns (whether one stands here, its declaration).
    """
    from pcc.frontends.cpp.constructors import constructor_ahead, parse_constructor
    from pcc.frontends.cpp.conversion_functions import definition_ahead, parse_definition
    from pcc.frontends.cpp.destructors import destructor_ahead, parse_destructor
    start = parser.cursor.position
    inline = parser._accept('inline') is not None
    if inline:
        parser._inert_attributes()
    for ahead, parse in ((destructor_ahead, parse_destructor), (definition_ahead, parse_definition),
                         (constructor_ahead, parse_constructor)):
        if ahead(parser):
            return True, parse(parser, inline=inline)
    parser.cursor.position = start
    return False, None


class DeferredMethod:
    def __init__(self, symbol, result_type, parameter_scope, parameter_symbols, declaration,
                 this, tokens, coord):
        self.symbol = symbol
        self.result_type = result_type
        self.parameter_scope = parameter_scope
        self.parameter_symbols = parameter_symbols
        self.declaration = declaration
        self.this = this
        self.tokens = tokens
        self.coord = coord
        self.definition_linkage = 'external_odr'
        self.function = None


def bind_methods(parser, definition):
    if not definition.inline_methods:
        return
    from pcc.frontends.cpp.inline_constructors import publish_definitions
    from pcc.frontends.cpp.parser import CppToken, TokenCursor
    original_cursor = parser.cursor
    try:
        for pending in definition.inline_methods:
            parser.cursor = TokenCursor(pending.tokens + (CppToken('EOF', '', pending.coord),))
            if getattr(pending.symbol, 'destructor', False):
                from pcc.frontends.cpp.destructors import bind_destructor_body
                pending.function = bind_destructor_body(
                    parser, definition, pending.symbol, pending.parameter_scope,
                    pending.declaration, pending.this, pending.coord,
                )
            else:
                pending.function = parser._bind_function_body(
                    pending.symbol, pending.result_type, pending.parameter_scope, pending.parameter_symbols,
                    pending.declaration, pending.this, definition, pending.coord,
                )
            if parser._peek().kind != 'EOF':
                raise CppDiagnostic('cpp.unsupported.syntax', 'unexpected in-class method body tail', parser._peek().coord)
            pending.symbol.defined = True
    finally:
        parser.cursor = original_cursor
    publish_definitions(parser, definition, definition.inline_methods)


def take_explicit_inline(parser, specifiers):
    """Record an in-class declaration specifier, never rewrite body tokens."""
    token = parser._expect('inline')
    if specifiers:
        raise CppDiagnostic('cpp.duplicate-inline-specifier',
                            'inline may occur only once in a declaration', token.coord)
    specifiers.append(token)
