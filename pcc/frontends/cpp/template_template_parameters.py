"""Template template parameters, N4659 [temp.param]/1-2, [temp.arg.template].

`template <template <class> class C>` takes the name of a class template or an
alias template. The parameter is a TemplateParameter (templates.py). Its
argument is a TemplateName, or the TemplateParameter of an enclosing template.

While a signature is parsed, the parameter's name is declared as a class
template with the parameters in its own list, so that `C<T>` is an ordinary
dependent template-id. Its deduction finds the template and the arguments of
the actual class ([temp.deduct.type]/8). In a body that is bound for each
specialization, the name is that of the argument itself.

[temp.arg.template]/3 with P0522: the argument must accept each list of
arguments that the parameter accepts. Its other parameters need defaults. A
pack in the list of the parameter takes any number of parameters of its kind.

A list whose value parameters have a type that depends on another parameter, a
default in such a list are not implemented. The trailing pack of a class or
alias template is bound element by element in variadic_templates.py.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic, SubstitutionFailure
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.templates import (
    TemplateArgument, TemplateName, TemplateParameter, TypeParameter, ValueParameter, dependent, same_type,
)
from pcc.frontends.cpp.types import is_enum_type, unqualified


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.template-template-parameters", message, coord)


class ParameterList:
    """What stands for the definition of a template that only its parameter list describes."""

    members, partial_patterns = None, ()

    def __init__(self, name, parameters, scope, coord, variadic, pack_type):
        self.name, self.parameters, self.scope, self.coord = name, parameters, scope, coord
        # A trailing pack: of types, or of constants of `pack_type`.
        self.variadic, self.pack_type, self.pack_name = variadic, pack_type, None
        self.qualified_name = (name,)


def parse_parameter(parser, position, *, allow_pack=False):
    """The parameter whose `template` is at the cursor. Its name, if any, is declared."""
    coord = parser.cursor.take().coord
    parameters, variadic, pack_type = _parse_list(parser)
    if parser._peek().value not in ("class", "typename"):
        parser._unsupported(parser._peek(), "expected 'class' in a template template parameter")
    parser.cursor.take()
    if parser._peek().value == "...":
        if not allow_pack:
            unsupported(coord, "a template parameter pack nested in a parameter list is not implemented")
        # Leave the ellipsis and name to the pack parser. Every element
        # must accept this same parameter list.
        pattern = ParameterList("", parameters, parser.scope, coord, variadic, pack_type)
        symbol = Symbol("", "class-template", coord, dtype=pattern)
        parameter = TemplateParameter(position, "", coord, symbol, parser)
        symbol.template_parameter = parameter
        return parameter
    name = parser._template_parameter_name(coord)
    if parser._peek().value not in (",", ">", "="):
        parser._unsupported(parser._peek(), "expected ',' or '>' after a template template parameter")
    pattern = ParameterList(name.value, parameters, parser.scope, name.coord, variadic, pack_type)
    symbol = Symbol(name.value, "class-template", name.coord, dtype=pattern)
    parameter = TemplateParameter(position, name.value, name.coord, symbol, parser)
    symbol.template_parameter = parameter
    if name.value:
        parser.scope.declare(symbol)
    return parameter


def _parse_list(parser):
    """`<...>` after `template`: the parameters, whether a pack follows them, and the type of its constants."""
    parser._expect("<")
    enclosing = parser.scope
    parser.scope = Scope(enclosing)
    parameters, variadic, pack_type = [], False, None
    try:
        while True:
            coord, dtype = parser._peek().coord, None
            if parser._peek().value == "template":
                parameter = parse_parameter(parser, len(parameters))
            elif parser._type_parameter_ahead():
                parser.cursor.take()
                variadic = parser._accept("...") is not None
                name = parser._template_parameter_name(coord)
                parameter = TypeParameter(len(parameters), name.value, name.coord)
                if name.value:
                    parser.scope.declare(Symbol(name.value, "template-type", name.coord, dtype=parameter))
            else:
                dtype = unqualified(parser._value_parameter_type(parameters, enclosing))
                from pcc.frontends.cpp.placeholder_parameters import placeholder
                if placeholder(dtype) is None and (
                        dependent(dtype) or not parser.types.integral(dtype) and not is_enum_type(dtype)):
                    unsupported(coord, "the type of this value parameter in the list of a template template parameter "
                                "is not implemented")
                variadic = parser._accept("...") is not None
                name = parser._template_parameter_name(coord)
                parameter = ValueParameter(len(parameters), name.value, dtype, name.coord)
                if name.value:
                    symbol = Symbol(name.value, "template-value", name.coord, dtype=dtype)
                    symbol.template_parameter = parameter
                    parser.scope.declare(symbol)
            if parser._peek().value == "=":
                unsupported(coord, "a default in the list of a template template parameter is not implemented")
            if variadic:
                pack_type = dtype
                if parser._peek().value != ">":
                    raise CppDiagnostic("cpp.invalid-pack", "a pack must be the last parameter of a template template "
                                        "parameter", coord)
            else:
                parameters.append(parameter)
            if parser._accept(">"):
                return tuple(parameters), variadic, pack_type
            parser._expect(",")
    finally:
        parser.scope = enclosing


def parse_default(parser, parameter):
    """The template after the `=` at the cursor."""
    argument, injected = argument_here(parser)
    if argument is None:
        if injected is None:
            raise CppDiagnostic("cpp.invalid-template-default",
                                "the default of a template template parameter must name a template", parser._peek().coord)
        argument = TemplateArgument("type", None, parser.cursor.take().coord)
        argument.template = injected
    return bind_argument(parameter, argument)


def declared_names(tokens):
    """The names that the program can declare as class templates or alias templates, and possibly others.

    A declaration that follows the end of another one has no template-head, so its name is not one of them.
    """
    found = set()
    for index, token in enumerate(tokens):
        if (token.value not in ("class", "struct", "union", "using") or index == 0
                or tokens[index - 1].value in ("{", "}", ";", ":", "::")):
            continue
        depth, index = 0, index + 1
        while tokens[index].kind != "EOF":
            value = tokens[index].value
            if value in ("(", "["):
                depth += 1
            elif value in (")", "]") and depth:
                depth -= 1
            elif not depth and tokens[index].kind == "ID":
                found.add(value)
            elif not depth and value not in (":", "::"):
                break
            index += 1
    return found


def argument_here(parser):
    """The template argument at the cursor if it names a template, which is then consumed.

    Otherwise None, and the template that this name also is if it is an injected-class-name ([temp.local]/1).
    """
    from pcc.frontends.cpp.template_defaults import named_symbol
    tokens, start = parser.cursor.tokens, parser.cursor.position
    end = start
    while tokens[end].kind == "ID" or tokens[end].value in (":", "::") or tokens[end].value == "template" and end > start:
        end += 1
    if end == start or tokens[end - 1].kind != "ID" or tokens[end].value not in (",", ">", ">>"):
        return _member_of_specialization(parser) if tokens[end].value == "<" else None, None
    try:
        symbol = named_symbol(parser, end - 1)
    except CppDiagnostic:
        return None, None  # A type-id or an expression, which reports the same.
    if symbol is None or symbol.kind not in ("class-template", "alias-template"):
        return None, getattr(symbol, "injected_template", None)
    parser.cursor.position = end
    return TemplateArgument("template", named(symbol), tokens[start].coord), None


def _member_of_specialization(parser):
    """The argument `C<...>::[template] X` at the cursor if X is a member template of that class, or None."""
    from pcc.frontends.cpp.declarators import _scope_separator
    from pcc.frontends.cpp.parser import _KEYWORDS
    from pcc.frontends.cpp.template_id_members import _select_member, template_member_type
    from pcc.frontends.cpp.classes import is_class_type
    tokens, start, coord = parser.cursor.tokens, parser.cursor.position, parser._peek().coord
    if tokens[start].value in _KEYWORDS or not _member_name_ends(tokens, start, parser.possible_templates):
        return None
    symbol = parser.scope.resolve_name(parser._name())
    symbol = getattr(symbol, "injected_template", None) or symbol
    found = None
    if symbol is not None and symbol.kind in ("class-template", "alias-template"):
        owner = template_member_type(parser, symbol, coord)
        while is_class_type(unqualified(owner)) and _scope_separator(parser.cursor) is not None:
            parser._accept("template")
            name = parser._identifier()
            try:
                member = _select_member(unqualified(owner), name.value, parser.scope, name.coord)
            except SubstitutionFailure:
                break  # A value, or an error that the expression reports.
            if member.kind == "type":
                owner = member.dtype
            elif parser._peek().value == "<":
                owner = template_member_type(parser, member, name.coord)
            else:
                found = TemplateArgument("template", named(member), coord)
                break
    if found is None or parser._peek().value not in (",", ">", ">>"):
        parser.cursor.position = start
        return None  # A type-id or an expression.
    return found


def _member_name_ends(tokens, index, names):
    """Whether the template argument at `index` ends with `> :: [template] name`, outside of parentheses.

    Reading the class twice in each argument of a deep nest takes exponential time, so the name must be in `names`.
    """
    from pcc.frontends.cpp.parameter_packs import balanced_end
    angles = 0
    while tokens[index].kind != "EOF":
        value = tokens[index].value
        if value == "(":
            index = balanced_end(tokens, index)
            continue
        if value in (")", "]", "{", "}", ";", "&&", "||", "+", "-", "*", "&", "?", "...") and not angles:
            return False
        if not angles and value in (",", ">", ">>"):
            break
        if value == ">>" and angles == 1:
            return False
        angles += {"<": 1, ">": -1, ">>": -2}.get(value, 0)
        index += 1
    before = index - 2 if tokens[index - 2].value == "template" else index - 1
    before -= 1 if tokens[before - 1].value == "::" else 2
    return (tokens[index - 1].kind == "ID" and tokens[index - 1].value in names and tokens[before].value in (":", "::")
            and tokens[before - 1].value in (">", ">>"))


def named(symbol):
    """The template argument that this template is."""
    return TemplateName(symbol) if symbol.template_parameter is None else symbol.template_parameter


def bind_argument(parameter, argument):
    """[temp.arg.template]/1: the template that an argument for `parameter` names."""
    if argument.kind == "template":
        given = argument.value
    elif argument.template is not None:
        given = named(argument.template)
    else:
        from pcc.frontends.cpp.class_templates import InjectedClassPattern
        if argument.kind == "type" and isinstance(argument.value, InjectedClassPattern):
            unsupported(argument.coord, "the name of this class template as a template argument is not implemented here")
        raise CppDiagnostic("cpp.template-argument-kind",
                            "a template template parameter requires a class template or an alias template", argument.coord)
    if not accepts(parameter, given):
        raise CppDiagnostic("cpp.template-argument-kind", "the parameters of template '" + given.symbol.name
                            + "' do not match those of the template template parameter", argument.coord)
    return given


def accepts(parameter, given):
    """Whether the template `given` is an argument for `parameter`."""
    if parameter.symbol is given.symbol:
        return True
    formal, actual = parameter.symbol.dtype, given.symbol.dtype
    types = parameter.parser.types
    count = len(actual.parameters)
    for index, item in enumerate(formal.parameters):
        if index < count:
            matched = _corresponds(item, actual.parameters[index], types)
        else:
            matched = actual.variadic and _in_pack(item, actual.pack_type, types)
        if not matched:
            return False
    rest = actual.parameters[len(formal.parameters):]
    if not formal.variadic:
        from pcc.frontends.cpp.template_defaults import has_default
        return all(map(has_default, rest))
    # The pack matches parameters and packs of its kind.
    if actual.variadic and (formal.pack_type is None) != (actual.pack_type is None):
        return False
    return all([_in_pack(item, formal.pack_type, types, True) for item in rest])


def takes_pack(parameters, bindings):
    """Whether one of these arguments accepts the parameter's list only because a pack of it takes several.

    A partial specialization or a function template with such a deduced
    argument is no match if there is another (P3310, as compilers implement it).
    """
    return any([isinstance(parameter, TemplateParameter) and given.symbol.dtype.variadic
                and len(parameter.symbol.dtype.parameters) > len(given.symbol.dtype.parameters)
                for parameter, given in zip(parameters, bindings)])


def _in_pack(parameter, pack_type, types, reverse=False):
    """Whether a parameter and the elements of a pack of types, or of constants of `pack_type`, correspond."""
    if isinstance(parameter, TypeParameter):
        return pack_type is None and not isinstance(parameter, TemplateParameter)
    if pack_type is None:
        return False
    source, destination = (pack_type, parameter.dtype) if reverse else (parameter.dtype, pack_type)
    return _converts(source, destination, types)


def _corresponds(formal, actual, types):
    """Whether what is an argument for `formal` is one for `actual`."""
    if isinstance(formal, TemplateParameter) or isinstance(actual, TemplateParameter):
        return isinstance(formal, TemplateParameter) and isinstance(actual, TemplateParameter) and accepts(actual, formal)
    if isinstance(formal, TypeParameter) or isinstance(actual, TypeParameter):
        return isinstance(formal, TypeParameter) and isinstance(actual, TypeParameter)
    return _converts(formal.dtype, actual.dtype, types)


def _converts(source, destination, types):
    """Whether each constant of one type is a converted constant of the other, without narrowing."""
    if dependent(source) or dependent(destination) or same_type(source, destination):
        return True  # The use of a template-id checks a dependent type.
    if is_enum_type(source) and not source.scoped:
        if types.promote(source) == destination:
            return True
        source = source.underlying
    if not types.integral(source) or not types.integral(destination):
        return False
    return _range(source, types)[0] >= _range(destination, types)[0] and (
        _range(source, types)[1] <= _range(destination, types)[1])


def _range(dtype, types):
    if dtype == "bool":
        return 0, 1
    width, unsigned = types.width(dtype), types.unsigned(dtype)
    return (0, (1 << width) - 1) if unsigned else (-(1 << width - 1), (1 << width - 1) - 1)


def parameter_of(symbol):
    """The template template parameter that the template of a template-id is, or None."""
    return symbol.template_parameter if symbol.kind == "class-template" else None


def selected(symbol, arguments):
    """The template that `symbol` names after substitution."""
    parameter = parameter_of(symbol)
    if parameter is None:
        return symbol
    given = arguments[parameter.index]
    if given is None:
        raise CppDiagnostic("cpp.unsupported.non-type-template-deduction",
                            "this type requires an earlier template argument", parameter.coord)
    return given.symbol


def matched_arguments(pattern, symbol, arguments):
    """The arguments of a specialization of `symbol` with which the template-id `pattern` is compared, or None.

    `pattern` names a parameter that accepts `symbol`. Arguments that it leaves out must be the defaults (CWG 2398).
    """
    parameter = parameter_of(pattern.symbol)
    count = len(pattern.arguments)
    if symbol is None or not accepts(parameter, named(symbol)) or len(arguments) < count:
        return None
    if len(arguments) > count:
        declared = symbol.dtype
        if len(arguments) > len(declared.parameters) or any(map(dependent, arguments)):
            return None
        from pcc.frontends.cpp.class_templates import omitted_default
        from pcc.frontends.cpp.template_defaults import has_default
        for index in range(count, len(arguments)):
            if not has_default(declared.parameters[index]) or not same_type(
                    omitted_default(parameter.parser, declared, index, arguments[:index]), arguments[index]):
                return None
    return arguments[:count]


def bind(pattern, symbol, bindings, explicit_count=0):
    """[temp.deduct.type]/8: deduce the template of the template-id `pattern`. Returns whether it agrees."""
    index = parameter_of(pattern.symbol).index
    previous, given = bindings[index], named(symbol)
    if previous is None:
        bindings[index] = given
        return True
    if index < explicit_count and previous.symbol.kind == "alias-template":
        unsupported(pattern.coord, "deducing the arguments of a type that an explicit alias template names is not implemented")
    return same_type(previous, given)


def template_id(parser, symbol, arguments, coord):
    """The type `symbol<arguments>`, where the template came from an argument. Its own defaults complete the list."""
    from pcc.frontends.cpp.alias_templates import _dependent, _type_id
    from pcc.frontends.cpp.class_templates import TemplateIdPattern, omitted_default, specialization
    pattern, arguments = symbol.dtype, tuple(arguments)
    if parameter_of(symbol) is not None or any(map(_dependent, arguments)):
        if symbol.kind == "alias-template":
            return _type_id(parser, pattern, arguments, True)
        return TemplateIdPattern(symbol, arguments, coord)
    count = len(pattern.parameters)
    if len(arguments) > count and not pattern.variadic:
        raise SubstitutionFailure("cpp.template-argument-count", "too many template arguments for '" + symbol.name + "'",
                                  coord)
    arguments = tuple([_converted(argument, pattern, index, arguments, parser)
                       for index, argument in enumerate(arguments)])
    while len(arguments) < count:
        arguments += (omitted_default(parser, pattern, len(arguments), arguments),)
    if symbol.kind != "alias-template":
        return specialization(parser, symbol, arguments, coord)
    if arguments not in pattern.types:
        pattern.types[arguments] = _type_id(parser, pattern, arguments, False)
    return pattern.types[arguments]


def _converted(argument, pattern, index, arguments, parser):
    """A constant of the type that the parameter of the selected template has."""
    from pcc.frontends.cpp.templates import IntegralArgument, substitute
    if not isinstance(argument, IntegralArgument):
        return argument
    destination = pattern.parameters[index].dtype if index < len(pattern.parameters) else pattern.pack_type
    from pcc.frontends.cpp.placeholder_parameters import placeholder
    destination = substitute(destination, arguments)
    if same_type(destination, argument.dtype) or placeholder(destination) is not None:
        return argument
    if is_enum_type(destination):
        raise SubstitutionFailure("cpp.invalid-template-argument",
                                  "this template argument requires a constant of its enumeration type", pattern.coord)
    low, high = _range(destination, parser.types)
    if not low <= argument.value <= high:
        raise SubstitutionFailure("cpp.narrowing-template-argument",
                                  "template argument is not representable in the parameter type", pattern.coord)
    return IntegralArgument(destination, argument.value, parser.types.width(destination), parser.types.unsigned(destination))


def declare_name(scope, name, given, parameter):
    """In the scope of a specialization the parameter's name is that of its argument."""
    scope.names[name] = given.symbol
    if parameter is not None:
        scope.template_names = {**scope.template_names, name: parameter}


def names_parameter(parser, token):
    """The parameter whose argument `token` names in the specialization that is being bound, or None."""
    scope = parser.retained_parameters
    parameter = None if scope is None else scope.template_names.get(token.value)
    return parameter if parameter is not None and parser.scope.lookup(token.value) is scope.names[token.value] else None


def check_use(parser, token, explicit):
    """[temp.arg]/1: the list of the parameter counts, not that of the argument."""
    parameter = names_parameter(parser, token)
    if parameter is None:
        return
    declared = parameter.symbol.dtype
    if len(explicit) < len(declared.parameters) or len(explicit) > len(declared.parameters) and not declared.variadic:
        raise CppDiagnostic("cpp.template-argument-count",
                            "wrong number of template arguments for the template template parameter '" + token.value + "'",
                            token.coord)
