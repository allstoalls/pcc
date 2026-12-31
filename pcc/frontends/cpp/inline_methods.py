"""Original-token completed-class binding for ordinary in-class method bodies.

N4659 [class.mem], [class.mfct], [class.dtor], [basic.def.odr]. Constructor
initialization is owned separately; ordinary complete-object destructors share
this token/ODR owner but retain their own body/return rules. Local static/TLS
guards remain boundaries. No source token is rewritten.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic


def own_definition(symbol):
    """Give a member function that its class defines the linkage of that definition.

    It is static in this unit if the class is in an unnamed namespace or in a
    function, or has a template argument that is.
    """
    if not symbol.static_definition and not symbol.class_owner.internal_linkage:
        symbol.definition_linkage = 'external_odr'


def define_outside(parser, symbol, declaration, inline, coord):
    """Give an out-of-class definition the linkage of an inline function if it is one.

    [class.mfct]/1, [dcl.inline]: `inline` stands in the class, at the definition
    or at both. Each unit that uses such a function has its own weak definition.
    Call this before the body is bound: its static objects follow the linkage.
    """
    if not (inline or symbol.explicit_inline) or symbol.internal_linkage:
        return
    from pcc.backend.definition_linkage import supports_external_odr_function_definitions
    if not supports_external_odr_function_definitions(parser.types.target_triple):
        raise CppDiagnostic('cpp.unsupported.inline-declarations',
                            'external inline functions require external-ODR definition linkage', coord)
    symbol.explicit_inline = True
    symbol.definition_linkage = declaration.definition_linkage = 'external_odr'


def parse_special_definition(parser):
    """The specifiers and the definition of a destructor, conversion function or constructor after its class.

    Returns (whether one stands here, its declaration).
    """
    from pcc.frontends.cpp.constructors import constructor_ahead, parse_constructor
    from pcc.frontends.cpp.conversion_functions import definition_ahead, parse_definition
    from pcc.frontends.cpp.destructors import destructor_ahead, parse_destructor
    start = parser.cursor.position
    specifiers = []
    while parser._peek().value in ('inline', 'constexpr') and parser._peek().value not in specifiers:
        specifiers.append(parser.cursor.take().value)
        if parser._inert_attributes(('weak',)):  # On an ordinary function only.
            parser.cursor.position = start
            return False, None
    inline, constexpr = 'inline' in specifiers, 'constexpr' in specifiers
    if not constexpr and destructor_ahead(parser):
        return True, parse_destructor(parser, inline=inline)
    for ahead, parse in ((definition_ahead, parse_definition), (constructor_ahead, parse_constructor)):
        if ahead(parser):
            return True, parse(parser, inline=inline, constexpr=constexpr)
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


def add_definition(parser, definition, pending):
    """Keep an in-class definition until the class is complete ([class.mem]/6).

    A specialization of a class template defines its members one by one, so its
    own constant expressions can use those before them ([temp.inst]/2-3).
    """
    from pcc.frontends.cpp.constant_calls import publish_member
    from pcc.frontends.cpp.inline_constructors import DeferredConstructor
    from pcc.frontends.cpp.lowered_unit import bodies_usable
    kept = definition.inline_constructors if isinstance(pending, DeferredConstructor) else definition.inline_methods
    kept.append(pending)
    if bodies_usable(definition.dtype):
        definition.dtype.instantiation.add(parser, definition, pending)
        publish_member(definition, pending)


def bind_methods(parser, definition):
    if not definition.inline_methods:
        return
    from pcc.frontends.cpp.inline_constructors import publish_definitions
    from pcc.frontends.cpp.parser import CppToken, TokenCursor
    original_cursor = parser.cursor
    try:
        for pending in definition.inline_methods:
            if pending.function is None:
                parser.cursor = TokenCursor(pending.tokens + (CppToken('EOF', '', pending.coord),))
                _bind(parser, definition, pending)
    finally:
        parser.cursor = original_cursor
    for pending in definition.inline_methods:
        pending.symbol.require_order = None  # The definitions outside the class follow them all.
    publish_definitions(parser, definition, definition.inline_methods)


def _bind(parser, definition, pending):
    """Bind the body whose tokens the cursor has."""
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


def deduce_on_use(parser, definition):
    """[dcl.spec.auto]/9: a body can use the deduced result of a function whose body stands before it.

    The bodies of member classes and constructors are bound before those of
    member functions, so such a use binds the function's body then.
    """
    from pcc.frontends.cpp.deduced_results import bind_method
    for pending in definition.inline_methods:
        if pending.symbol.deduced_result is not None and pending.function is None:
            bind_method(parser, definition, pending, _bind)


def take_explicit_inline(parser, specifiers):
    """Record an in-class declaration specifier, never rewrite body tokens."""
    token = parser._expect('inline')
    if specifiers:
        raise CppDiagnostic('cpp.duplicate-inline-specifier',
                            'inline may occur only once in a declaration', token.coord)
    specifiers.append(token)
