"""Templates with one parameter pack ([temp.variadic]).

The pack of a class, alias or variable template is its last parameter, of types or of
constants of one integral or enumeration type. The body of the template is kept as tokens and
bound for each specialization (retained_class_templates.py, retained_variable_templates.py), where the pack
names the remaining arguments. `sizeof...(P)`, an expansion `pattern...` in a
braced list and `P...` in a template argument list read them. A partial
specialization can end its own argument list with its pack.

Function templates with a pack belong to parameter_packs.py.
"""
from pcc.frontends.c.c_abi_layout import c_size_type_name
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Scope, Symbol, declaration_serial


def unsupported(coord, message="template parameter packs are not implemented"):
    raise CppDiagnostic("cpp.unsupported.variadic-templates", message, coord)


def parse_declaration(parser, parameters, parent, member_definition=None, pack_type=None):
    """After `typename` or the type of its constants: the pack, then the declaration."""
    ellipsis = parser._expect("...")
    pack = parser._identifier().value if parser._peek().kind == "ID" else None
    if not parser._accept(">"):
        unsupported(ellipsis.coord, "a pack must be the last parameter of a primary template")
    if pack is not None and any(parameter.name == pack for parameter in parameters):
        raise CppDiagnostic("cpp.redeclaration", "duplicate template parameter", ellipsis.coord)
    if pack_type is not None:
        from pcc.frontends.cpp.templates import dependent
        from pcc.frontends.cpp.types import is_enum_type
        if dependent(pack_type) or not parser.types.integral(pack_type) and not is_enum_type(pack_type):
            unsupported(ellipsis.coord, "only packs of integral or enumeration constants are implemented")
    if parser._peek().value == "using":
        from pcc.frontends.cpp.alias_templates import parse_declaration as parse_alias
        parse_alias(parser, parameters, parent, member_definition, pack=(pack, pack_type))
        return
    if parser._peek().value not in ("class", "struct"):
        from pcc.frontends.cpp import retained_variable_templates
        if retained_variable_templates.pack_definition_ahead(parser, member_definition, parent):
            retained_variable_templates.parse_definition(parser, parameters, parent, (pack, pack_type))
            return
        unsupported(ellipsis.coord, "this template with a parameter pack is not implemented")
    _parse_class(parser, parameters, pack, pack_type, parent, ellipsis.coord)


def _parse_class(parser, parameters, pack, pack_type, parent, coord):
    from pcc.frontends.cpp.class_templates import ClassTemplatePattern
    from pcc.frontends.cpp.inline_constructors import collect_body
    keyword = parser.cursor.take()
    if parent.kind != "namespace":
        unsupported(coord)
    name = parser._identifier()
    if parser._peek().value == "<" and pack is not None:
        _parse_partial(parser, parameters, pack, pack_type, parent, keyword, name)
        return
    if parser._peek().value not in ("{", ";", ":"):
        unsupported(name.coord, "this declaration of a variadic class template is not implemented")
    previous = parent.names.get(name.value)
    if previous is None:
        pattern = ClassTemplatePattern(name.value, parameters, parent, keyword.value, name.coord)
        pattern.variadic, pattern.pack_type = True, pack_type
        parent.declare(Symbol(name.value, "class-template", name.coord, dtype=pattern))
    else:
        pattern = previous.dtype
        from pcc.frontends.cpp.class_templates import parameter_key
        if (previous.kind != "class-template" or not pattern.variadic or previous.owner is not parent
                or parameter_key(pattern.parameters) != parameter_key(parameters) or pattern.pack_type != pack_type):
            raise CppDiagnostic("cpp.redeclaration", "class template conflicts with another declaration", name.coord)
    if parser._peek().value != ";":
        if pattern.retained_body is not None:
            raise CppDiagnostic("cpp.class-redefinition", "class template is already defined", name.coord)
        pattern.parameters, pattern.pack_name = parameters, pack
        start = parser.cursor.position
        while parser._peek().value != "{":  # The base clause.
            parser.cursor.take()
        collect_body(parser)
        pattern.retained_body = tuple(parser.cursor.tokens[start:parser.cursor.position])
        pattern.definition_serial = declaration_serial()
        pattern.members = ()
    parser._expect(";")


def _parse_partial(parser, parameters, pack, pack_type, parent, keyword, name):
    """`struct C<arguments..., P...> { ... };`, whose last parameter is the pack P."""
    from pcc.frontends.cpp.class_template_partials import parse_partial
    from pcc.frontends.cpp.retained_class_templates import retain
    previous = parent.names.get(name.value)
    symbol = parser.scope.declare(Symbol(pack, "template-pack", name.coord, dtype=pack_type))
    symbol.pack_types = None  # Each specialization has its own.
    pattern = parse_partial(parser, previous, parameters, parent, keyword, name, symbol)
    if parser._peek().value == ";":
        unsupported(name.coord, "a partial specialization without a definition is not implemented")
    retain(parser, pattern, previous)


def bind_arguments(pattern, explicit, bind):
    """The fixed arguments, then those of the pack, as one flat tuple.

    The last one can be the pack of a partial specialization being declared.
    """
    from pcc.frontends.cpp.templates import TypeParameter, ValueParameter
    count = len(pattern.parameters)
    expansion = ()
    if explicit and explicit[-1].kind == "pack":
        if len(explicit) - 1 < count:
            unsupported(explicit[-1].coord, "a pack expansion for a single template parameter is not implemented")
        explicit, expansion = explicit[:-1], (explicit[-1].value,)
        if expansion[0].dtype != pattern.pack_type:
            raise CppDiagnostic("cpp.template-argument-kind", "the packs have different kinds of elements",
                                expansion[0].coord)
    fixed = bind(pattern.parameters, explicit[:count])
    elements = tuple(
        TypeParameter(index, "", argument.coord) if pattern.pack_type is None
        else ValueParameter(index, "", pattern.pack_type, argument.coord)
        for index, argument in enumerate(explicit[count:]))
    return fixed + bind(elements, explicit[count:]) + expansion


def declare_pack(scope, pattern, arguments):
    """The pack's declaration where a specialization of `pattern` is bound."""
    if pattern.variadic and pattern.pack_name is not None:
        _declare_types(scope, pattern.pack_name, arguments[len(pattern.parameters):], pattern.coord)


def _declare_types(scope, name, types, coord):
    symbol = Symbol(name, "template-pack", coord)
    symbol.pack_types = tuple(types)
    scope.declare(symbol)


def expand_types(parser):
    """The types of `P...` in a list of types, or None if no expansion is ahead."""
    if parser.cursor.tokens[parser.cursor.position + 1].value != "...":
        return None
    arguments = expand_arguments(parser)
    if any(argument.kind != "type" for argument in arguments):
        raise CppDiagnostic("cpp.template-argument-kind", "this list takes types", arguments[0].coord)
    return [argument.value for argument in arguments]


def expand_arguments(parser):
    """`P...` in a template argument list, as one argument for each element."""
    from pcc.frontends.cpp.templates import IntegralArgument, TemplateArgument
    name = parser.cursor.take()
    symbol = parser.scope.lookup(name.value) if name.kind == "ID" else None
    if symbol is None or symbol.kind != "template-pack":
        raise CppDiagnostic("cpp.invalid-pack", "this expansion names no parameter pack", name.coord)
    parser._expect("...")
    if symbol.pack_types is None:
        return [TemplateArgument("pack", symbol, name.coord)]
    return [
        TemplateArgument("value", parser._enum_constant_projection(element.dtype, element.value, name.coord), name.coord)
        if isinstance(element, IntegralArgument) else TemplateArgument("type", element, name.coord)
        for element in symbol.pack_types]


def sizeof_pack(parser):
    """`sizeof...(P)` ([expr.sizeof]/5)."""
    ellipsis = parser._expect("...")
    parser._expect("(")
    name = parser._identifier()
    parser._expect(")")
    symbol = parser.scope.lookup(name.value)
    if symbol is None or symbol.kind != "template-pack":
        raise CppDiagnostic("cpp.invalid-pack", "sizeof... requires a parameter pack", name.coord)
    count = len(symbol.pack_types)
    return parser._literal("int", str(count) + "ULL", c_size_type_name(parser.types.target_triple),
                           ellipsis.coord, count)


def _clause_end(tokens, index):
    """The token that ends the initializer clause which starts at `index`."""
    depth = 0
    while tokens[index].kind != "EOF":
        value = tokens[index].value
        if not depth and value in (",", "}", "..."):
            break
        depth += {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}.get(value, 0)
        index += 1
    return index


def expand_clause(parser, parse):
    """Parse `pattern...` once for each element of its packs ([temp.variadic]/5)."""
    tokens, start = parser.cursor.tokens, parser.cursor.position
    end = _clause_end(tokens, start)
    if tokens[end].value != "...":
        return False
    packs = {}
    for token in tokens[start:end]:
        symbol = parser.scope.lookup(token.value) if token.kind == "ID" else None
        if symbol is not None and symbol.kind == "template-pack":
            packs[token.value] = symbol.pack_types
    if not packs:
        raise CppDiagnostic("cpp.invalid-pack", "this expansion names no parameter pack", tokens[end].coord)
    lengths = {len(types) for types in packs.values()}
    if len(lengths) != 1:
        raise CppDiagnostic("cpp.invalid-pack", "the packs of this expansion have different lengths", tokens[end].coord)
    if not lengths.copy().pop():
        unsupported(tokens[end].coord, "the expansion of an empty pack is not implemented")
    from pcc.frontends.cpp.retained_class_templates import declare_argument
    parent = parser.scope
    try:
        for index in range(lengths.pop()):
            parser.scope = Scope(parent)
            for name, types in packs.items():
                declare_argument(parser.scope, name, types[index], tokens[start].coord)
            parser.cursor.position = start
            parse()
            if parser.cursor.position != end:
                unsupported(parser._peek().coord, "this pack expansion is not implemented")
    finally:
        parser.scope = parent
    parser._expect("...")
    return True
