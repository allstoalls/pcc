"""Templates with one parameter pack ([temp.variadic]).

The pack of a class, alias or variable template is its last parameter, of types or of
constants of one integral or enumeration type. The body of the template is kept as tokens and
bound for each specialization (retained_class_templates.py, retained_variable_templates.py), where the pack
names the remaining arguments. `sizeof...(P)`, an expansion `pattern...` in a
braced list and `P...` in a template argument list read them. A partial
specialization can end its own argument list with its pack.

A function template with a pack is implemented in one form,

    template <class... P> static constexpr R f(C<P...>) { return E; }

and only as the whole initializer of a constexpr static data member. Such a
call is evaluated when the program is compiled. It instantiates no function, so
a call that would need one stays an explicit gap, like every other use of a
pack.

Another function template of a namespace that has a pack is only declared. It is
diagnosed where it is named, so a header can define one that a unit never uses.
[temp.res]/8 requires no diagnostic for its definition.
"""
from pcc.frontends.c.c_abi_layout import c_size_type_name
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Scope, Symbol, declaration_serial


def unsupported(coord, message="template parameter packs are not implemented"):
    raise CppDiagnostic("cpp.unsupported.variadic-templates", message, coord)


def unsupported_use(symbol, coord):
    if symbol.kind == "template-pack":
        unsupported(coord, "the parameter pack '" + symbol.name + "' is not expanded here")
    if symbol.pack_function is None:
        unsupported(coord, "the function template '" + symbol.name + "' has a parameter pack, and this form of it is "
                           "not implemented")
    unsupported(coord, "the function template '" + symbol.name + "' has a parameter pack, and can only be called "
                       "as the initializer of a constexpr static data member")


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
        if member_definition is None and _declared_only(parser):
            _declare_only(parser, parent)
            return
        if parameters or pack is None or pack_type is not None:
            unsupported(ellipsis.coord)
        _parse_function(parser, pack, parent, member_definition)
        return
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


class PackFunction:
    """The tokens of one implemented function template with a pack."""

    def __init__(self, name, pack, scope, result, body, coord):
        self.name, self.pack, self.scope, self.coord = name, pack, scope, coord
        self.result, self.body = result, body
        self.definition_serial = declaration_serial()
        self.template = None


def _declared_only(parser):
    """Whether a function template that is not constexpr follows."""
    index, tokens = _declarator_end(parser), parser.cursor.tokens
    return (tokens[index].value == "(" and tokens[index - 1].kind == "ID" and tokens[index - 2].value not in (":", "::")
            and not any(tokens[at].value in ("constexpr", "operator") for at in range(parser.cursor.position, index)))


def _declarator_end(parser):
    """The first token after the name in the declarator of this simple declaration."""
    tokens, index, depth = parser.cursor.tokens, parser.cursor.position, 0
    while tokens[index].kind != "EOF" and (depth or tokens[index].value not in ("(", "=", ";", "{", "}")):
        depth += {"<": 1, ">": -1, ">>": -2}.get(tokens[index].value, 0)
        index += 1
    return index


def _declare_only(parser, parent):
    from pcc.frontends.cpp.inline_constructors import collect_body
    parser.cursor.position = _declarator_end(parser) - 1
    name, depth = parser._identifier(), 0
    while depth or parser._peek().value not in (";", "{"):
        token = parser.cursor.take()
        if token.kind == "EOF":
            parser._expect(";")
        depth += {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}.get(token.value, 0)
    if parser._accept(";") is None:
        collect_body(parser)
    symbol = Symbol(name.value, "pack-function-template", name.coord)
    symbol.pack_function = None
    if name.value in parent.names:
        unsupported(name.coord, "overloading a function template with a pack is not implemented")
    parent.declare(symbol)


def _parse_function(parser, pack, parent, member_definition):
    from pcc.frontends.cpp.inline_constructors import collect_body
    start = parser._peek()
    specifiers = set()
    while parser._peek().value in ("static", "constexpr", "inline"):
        specifier = parser.cursor.take()
        if specifier.value in specifiers:
            raise CppDiagnostic("cpp.duplicate-specifier", "duplicate " + specifier.value, specifier.coord)
        specifiers.add(specifier.value)
    if "constexpr" not in specifiers or member_definition is not None and "static" not in specifiers:
        unsupported(start.coord, "a function template with a parameter pack must be constexpr, and static in a class")
    tokens, first, index, depth = parser.cursor.tokens, parser.cursor.position, parser.cursor.position, 0
    while depth or tokens[index].value != "(":
        if tokens[index].kind == "EOF" or tokens[index].value in (";", "{", "}"):
            unsupported(start.coord, "this function template with a parameter pack is not implemented")
        depth += {"<": 1, ">": -1, ">>": -2}.get(tokens[index].value, 0)
        index += 1
    result = tuple(tokens[first:index - 1])
    parser.cursor.position = index - 1
    name = parser._identifier()
    if not result or result[-1].value in (":", "::"):
        unsupported(name.coord, "a qualified function template with a parameter pack is not implemented")
    parser._expect("(")
    template = parser.scope.resolve_name(parser._name())
    if template is None or template.kind != "class-template" or not template.dtype.variadic or template.dtype.parameters:
        unsupported(name.coord, "the parameter must be a specialization of a class template with one pack")
    parser._expect("<")
    argument = parser._identifier()
    if argument.value != pack:
        unsupported(argument.coord, "the parameter must have the whole pack as its arguments")
    for value in ("...", ">"):
        parser._expect(value)
    if parser._peek().kind == "ID":
        unsupported(parser._peek().coord, "a named parameter of a function template with a pack is not implemented")
    parser._expect(")")
    if parser._peek().value != "{":
        unsupported(parser._peek().coord, "this function template with a parameter pack is not implemented")
    body = collect_body(parser)
    if body[1].value != "return" or [token.value for token in body].count(";") != 1 or body[-2].value != ";":
        unsupported(name.coord, "the body of this function template must be one return statement")
    function = PackFunction(name.value, pack, parent, result, body[2:-1], name.coord)
    function.template = template
    symbol = Symbol(name.value, "pack-function-template", name.coord)
    symbol.pack_function = function
    if member_definition is not None:
        symbol.class_owner, symbol.access = member_definition.dtype, member_definition.access
        parent = member_definition.scope
        function.scope = parent
        if name.value in parent.names:
            unsupported(name.coord, "overloading a function template with a pack is not implemented")
    elif name.value in parent.names:
        unsupported(name.coord, "overloading a function template with a pack is not implemented")
    parent.declare(symbol)


def constant_call_ahead(parser):
    """Whether `f(`, with such a function template `f`, starts here."""
    if parser._peek().kind != "ID" and parser._peek().value not in (":", "::"):
        return False
    with parser.cursor.tentative():
        symbol = parser.scope.resolve_name(parser._name())
        return (symbol is not None and symbol.kind == "pack-function-template" and symbol.pack_function is not None
                and parser._peek().value == "(")


def constant_call(parser):
    """Evaluate `f(C<...>())`: the typed expression that it returns."""
    from pcc.frontends.cpp.retained_class_templates import enter, leave
    from pcc.frontends.cpp.types import unqualified
    name = parser._name()
    symbol = parser.scope.resolve_name(name)
    parser._expect("(")
    parser.unevaluated_depth += 1
    try:
        arguments = parser._call_arguments()
    finally:
        parser.unevaluated_depth -= 1
    function = symbol.pack_function
    owner = unqualified(arguments[0].dtype) if len(arguments) == 1 else None
    if getattr(owner, "template_origin", None) is not function.template:
        raise CppDiagnostic("cpp.no-viable-overload", "no viable overload for '" + symbol.name + "'", name.coord)
    scope = Scope(function.scope)
    _declare_types(scope, function.pack, owner.template_arguments, function.coord)
    previous = parser.retained_parameters
    saved = enter(parser, function.result + function.body, scope, previous if previous is not None else scope,
                  function.definition_serial)
    try:
        result = parser._abstract_pointer_type(parser._type())
        expression = parser._expression()
        parser._expect(";")
        if unqualified(expression.dtype) is not unqualified(result):
            unsupported(function.coord, "a conversion of the returned value is not implemented")
        return expression
    except CppDiagnostic as error:
        raise CppDiagnostic(error.code, error.message + " (while evaluating " + symbol.name + " at "
                            + str(name.coord) + ")", error.coord)
    finally:
        leave(parser, saved)
