"""Partial specializations of variable templates.

N4659 [temp.class.spec]/2, [temp.class.spec.match]: the matching and ordering
rules are those of class templates. So

    template<class T> constexpr bool v<C<T>> = true;

is read as the partial specialization of a hidden class template that has the
parameters of `v`,

    template<class T> struct __pcc_partial_v<C<T>> { static constexpr bool value = true; };

and a specialization of `v` whose arguments match takes the type and the value
of that member. The symbol name is that of `v` with its arguments. A variable
template whose tokens are not kept (variable_templates.py) has its explicit
specializations here too.

The value must be a constant of arithmetic or enumeration type. A partial
specialization that a preceding use would match is an error.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Symbol

_KEYS = {"class", "struct", "union", "using", "friend", "operator", "static_assert", ";", "}"}
_SPECIFIERS = {"inline", "static", "constexpr"}


def _unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.variable-templates", message, coord)


def _template_id(parser):
    """The indexes of the name, its `<` and the `=` of `template<...> T v<...> = ...;` at the cursor."""
    from pcc.frontends.cpp.parameter_packs import balanced_end, header_end
    tokens = parser.cursor.tokens
    index = after = header_end(tokens, parser.cursor.position)[0]
    opening, depth = None, 0
    while True:
        value = tokens[index].value
        if depth and value in ("(", "[", "{"):
            index = balanced_end(tokens, index)
            continue
        if tokens[index].kind == "EOF" or value in _KEYS or not depth and value == "(":
            return None
        if not depth and value in ("=", "{"):
            break
        if value == "<":
            opening = index if not depth else opening
            depth += 1
        elif value in (">", ">>"):
            depth -= len(value)
        index += 1
    if opening is None or tokens[index - 1].value not in (">", ">>") or tokens[opening - 1].kind != "ID":
        return None
    return after, opening - 1, opening, index


def ahead(parser):
    """The parts of the specialization whose `template` is before the cursor, or None."""
    found = _template_id(parser)
    if found is None:
        return None
    name = parser.cursor.tokens[found[1]]
    symbol = parser.scope.lookup(name.value)
    if symbol is None or symbol.kind != "variable-template":
        return None
    if parser.cursor.tokens[parser.cursor.position + 1].value == ">" and (
            getattr(symbol, "retained_variable", None) is not None):
        return None  # retained_variable_templates.py defines the explicit specialization itself.
    return found


def _matcher(origin):
    """The hidden class template, whose partial specializations are those of `origin`."""
    symbol = getattr(origin, "partial_matcher", None)
    if symbol is None:
        from pcc.frontends.cpp.class_templates import ClassTemplatePattern
        retained = getattr(origin, "retained_variable", None)
        pattern = ClassTemplatePattern("__pcc_partial_" + origin.name, origin.template_parameters, origin.owner,
                                       "struct", origin.coord)
        if retained is not None and retained.variadic:
            pattern.variadic, pattern.pack_type = True, retained.pack_type
        symbol = origin.owner.declare(Symbol(pattern.name, "class-template", origin.coord, dtype=pattern))
        origin.partial_matcher = symbol
    return symbol


def parse(parser, found):
    """Declare the specialization; the cursor is after its `template`."""
    from pcc.frontends.cpp.parser import CppToken
    from pcc.frontends.cpp.retained_class_templates import enter, leave
    from pcc.frontends.cpp.sema import declaration_serial
    tokens, start = parser.cursor.tokens, parser.cursor.position
    after, at, opening, end = found
    name, origin = tokens[at], parser.scope.lookup(tokens[at].value)
    if origin.owner is not parser.scope:
        _unsupported(name.coord, "a specialization of a variable template outside its namespace is not implemented")
    specifiers = [token for token in tokens[after:at] if token.value in _SPECIFIERS]
    if not any(token.value == "constexpr" for token in specifiers):
        _unsupported(name.coord, "a partial specialization of a variable template must be constexpr here")
    last, depth = end, 0
    while depth or tokens[last].value != ";":
        if tokens[last].kind == "EOF":
            raise CppDiagnostic("cpp.unsupported.syntax", "unterminated variable template definition", name.coord)
        depth += {"{": 1, "(": 1, "[": 1, "}": -1, ")": -1, "]": -1}.get(tokens[last].value, 0)
        last += 1

    def word(value, kind="ID"):
        return CppToken(kind, value, name.coord)
    matcher = _matcher(origin)
    written = [
        word("template", "TEMPLATE"), *tokens[start:after], word("struct", "STRUCT"), word(matcher.name),
        *tokens[opening:end], word("{", "LBRACE"), word("static", "STATIC"), word("constexpr"),
        *[token for token in tokens[after:at] if token.value not in _SPECIFIERS], word("value"),
        *tokens[end:last + 1], word("}", "RBRACE"), word(";", "SEMI"),
    ]
    saved = enter(parser, written, parser.scope, None, declaration_serial())
    try:
        parser._template()
    finally:
        leave(parser, saved)
    parser.cursor.position = last + 1
    for key, entry in list(parser.instance_registry.entries.items()):
        if key[0] is origin and not getattr(entry.context, "explicit", False) and (
                getattr(entry.value, "partial_value", None) is None and _matches(matcher, key[1], name.coord)):
            raise CppDiagnostic("cpp.specialization-after-instantiation",
                                "this specialization of '" + origin.name + "' follows a use that it matches", name.coord)


def _matches(matcher, arguments, coord):
    from pcc.frontends.cpp.class_template_partials import select
    return select(matcher.dtype, arguments, coord)[0] is not matcher.dtype


def value(parser, origin, arguments, coord):
    """The constant that a partial specialization gives `origin<arguments>`, or None for the primary template."""
    matcher = getattr(origin, "partial_matcher", None)
    if matcher is None or not _matches(matcher, arguments, coord):
        return None
    from pcc.frontends.cpp.class_templates import specialization
    from pcc.frontends.cpp.parser import CppToken
    from pcc.frontends.cpp.retained_class_templates import enter, leave
    from pcc.frontends.cpp.sema import declaration_serial
    from pcc.frontends.cpp.template_id_members import class_expression
    owner = specialization(parser, matcher, arguments, coord)
    saved = enter(parser, [CppToken("ID", "::", coord), CppToken("ID", "value", coord)], origin.owner, None,
                  declaration_serial())
    try:
        return class_expression(parser, owner, coord)
    finally:
        leave(parser, saved)


def define(parser, symbol, found, coord):
    """Give the specialization `symbol` the type and value of `found`; returns its object with internal linkage."""
    from pcc.frontends.cpp.types import qualify_const, unqualified
    symbol.dtype, symbol.constant_fact = qualify_const(found.dtype), found.constant_fact
    symbol.partial_value = symbol.constexpr_object = symbol.constexpr_variable = True
    symbol.defined = symbol.initialization_complete = True
    symbol.object_declaration = None
    member = found.symbol
    symbol.constant_node = getattr(member, "constant_node", None)
    symbol.constant_referent = getattr(member, "constant_referent", None)
    if not symbol.internal_linkage:
        return None
    node = c_ast.Cast(c_ast.Typename(None, [], parser._scalar_type(None, unqualified(found.dtype), coord), coord),
                      found.node, coord)
    declaration = parser._decl(symbol.c_name, symbol.dtype, coord, node)
    declaration.storage = ["static"]
    return declaration
