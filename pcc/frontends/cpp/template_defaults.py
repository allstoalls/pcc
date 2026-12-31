"""Default template arguments that are bound for each template-id.

N4659 [temp.param]/9-15, [temp.arg]/8. Most type defaults are bound once, where
the template is declared (TypeParameter.default_type). A default that names an
alias template, a class template with defaults, a compound type, `decltype`, a
member type of a parameter, or a parameter in a constant expression keeps its
tokens instead. A template-id that
omits the argument parses them, with the parameters before it declared as their arguments.

Lookup in namespaces sees only the declarations that precede the default, as
for the other retained definitions ([temp.nondep]/1). A default that no
template-id uses is not checked. [temp.res]/8 requires no diagnostic for it.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic, SubstitutionFailure, noted
from pcc.frontends.cpp.sema import retained_serial

_OPENING, _CLOSING = ("(", "[", "{"), (")", "]", "}")


class RetainedDefault:
    """The tokens of a default and the parameters that it can name."""

    def __init__(self, tokens, parameters, scope):
        self.tokens = tuple(tokens)
        self.parameters, self.scope = tuple(parameters), scope
        self.serial = retained_serial(scope)


def has_default(parameter):
    return (parameter.default_type is not None or parameter.default_value is not None
            or parameter.retained_default is not None)


def check_defaults(parameters):
    """[temp.param]/11: the parameters after one with a default have one."""
    seen = False
    for parameter in parameters:
        if seen and not has_default(parameter):
            raise CppDiagnostic("cpp.invalid-template-default-order",
                                "class template parameters following a default require defaults", parameter.coord)
        seen = seen or has_default(parameter)


def merge_defaults(parameters, redeclared, ordered=True):
    """[temp.param]/10,12: a later declaration can add defaults, which for a class template must be `ordered`."""
    for parameter, other in zip(parameters, redeclared):
        if not has_default(other):
            continue
        if has_default(parameter):
            raise CppDiagnostic("cpp.default-argument-redefinition",
                                "a template parameter has a default argument in two declarations", other.coord)
        parameter.default_type, parameter.default_value = other.default_type, other.default_value
        parameter.retained_default = other.retained_default
    if ordered:
        check_defaults(parameters)


def named_symbol(parser, index):
    """The declaration that the qualified name ending at `index` names, or None.

    [temp.dep.type]/1: `C::name` names a member of the class template C only in
    the definition of C, where lookup does not know the members yet.
    """
    from pcc.frontends.cpp.parser import _KEYWORDS
    tokens = parser.cursor.tokens
    if tokens[index].kind != "ID" or tokens[index].value in _KEYWORDS:
        return None
    start = index
    while True:
        if tokens[start - 1].value == "::":
            before = start - 1
        elif tokens[start - 1].value == tokens[start - 2].value == ":":
            before = start - 2
        else:
            break
        if tokens[before - 1].kind != "ID" or tokens[before - 1].value in _KEYWORDS:
            start = before
            break
        start = before - 1
    with parser.cursor.tentative():
        parser.cursor.position = start
        name = parser._name()
        if len(name.parts) > 1 and not name.global_scope:
            first = parser.scope.lookup(tokens[start].value)
            if first is not None and first.kind == "class-template":
                return None
        return parser.scope.resolve_name(name)


def names_template(parser, index):
    """Whether the name that ends at `index` names a template."""
    if parser.cursor.tokens[index - 1].value == "template":
        return True
    symbol = named_symbol(parser, index)
    if symbol is None:
        return False
    if symbol.kind == "function":
        return any(candidate.template_parameters for candidate in symbol.overloads or (symbol,))
    return (symbol.kind in ("class-template", "alias-template", "variable-template")
            or getattr(symbol, "injected_template", None) is not None)


def opens_arguments(parser, index):
    """Whether the `<` at `index` of tokens that are not bound yet can start template arguments."""
    if parser.cursor.tokens[index - 1].value in parser.possible_templates:
        return True
    try:
        return names_template(parser, index - 1)
    except CppDiagnostic:
        return False  # The expression reports the same.


def _end(parser):
    """[temp.param]/15: the first non-nested `>` or `,` ends the default at the cursor.

    Returns its index, and whether the default owns the first half of a `>>` there.
    """
    tokens, index = parser.cursor.tokens, parser.cursor.position
    nested = angles = 0
    while tokens[index].kind != "EOF":
        value = tokens[index].value
        if value in _OPENING:
            nested += 1
        elif value in _CLOSING:
            nested -= 1
        elif not nested:
            if value == "<" and names_template(parser, index - 1):
                angles += 1
            elif value == ">>" and angles == 1:
                return index, True
            elif value in (">", ">>") and angles:
                angles -= len(value)
            elif value in (">", ">>", ",") and not angles:
                return index, False
        index += 1
    return index, False


def _retain(parser, parameters):
    from pcc.frontends.cpp.parser import CppToken
    end, half = _end(parser)
    tokens = parser.cursor.tokens[parser.cursor.position:end]
    parser.cursor.position = end
    if half:
        tokens = [*tokens, CppToken(parser._peek().kind, ">", parser._peek().coord)]
        parser.cursor.take_half()
    if not tokens:
        raise CppDiagnostic("cpp.invalid-template-default", "a default template argument is missing",
                            parser._peek().coord)
    return RetainedDefault(tokens, parameters, parser.scope.parent)


def _binds_later(symbol):
    """Whether a template-id of this template can have no typed pattern."""
    return symbol is not None and (symbol.kind == "alias-template" or symbol.kind == "class-template"
                                   and any(map(has_default, symbol.dtype.parameters)))


def _member_of_specialization(tokens, index):
    """Whether `typename X<...>::name` starts at the index."""
    if tokens[index].value != "typename":
        return False
    index += 1
    while tokens[index].kind == "ID" or tokens[index].value in ("::", ":"):
        index += 1
    return tokens[index].value == "<"


def retain_type(parser, parameter, parameters):
    """Keep the type default at the cursor if it needs its arguments.

    It names an alias template, a class template with defaults, a compound type, `decltype` or a
    member type. A member of a parameter also has a typed pattern, which function templates substitute.
    """
    tokens, (end, _) = parser.cursor.tokens, _end(parser)
    if not any(tokens[at].value in ("*", "&", "&&", "(", "[", "decltype") or tokens[at + 1].value == "<"
               and _binds_later(named_symbol(parser, at)) or _member_of_specialization(tokens, at)
               for at in range(parser.cursor.position, end)):
        if parser._peek().value == "typename" and not any(
                token.value == "<" for token in tokens[parser.cursor.position:end]):
            with parser.cursor.tentative():
                parameter.retained_default = _retain(parser, parameters)
            return False
        return False
    parameter.retained_default = _retain(parser, parameters)
    return True


def retain_value(parser, parameter, parameters):
    """Keep the constant default at the cursor if its type or value names a parameter."""
    from pcc.frontends.cpp.templates import dependent
    tokens, (end, _) = parser.cursor.tokens, _end(parser)
    names = [item.name for item in parameters if item.name]
    if not dependent(parameter.dtype) and not any(
            token.kind == "ID" and token.value in names for token in tokens[parser.cursor.position:end]):
        return False
    parameter.retained_default = _retain(parser, parameters)
    return True


def bind(parser, parameter, bindings, coord):
    """The argument that a retained default gives after the arguments `bindings`."""
    from pcc.frontends.cpp.retained_class_templates import enter, leave, parameter_scope
    from pcc.frontends.cpp.function_arguments import converted_argument
    from pcc.frontends.cpp.templates import TypeParameter
    default = parameter.retained_default
    scope = parameter_scope(default.scope, default.parameters, bindings)
    saved = enter(parser, default.tokens, scope, scope, default.serial)
    try:
        if isinstance(parameter, TypeParameter):
            argument = parser._alias_declarator_type(*_type_id(parser))
        else:
            from pcc.frontends.cpp.retained_templates import bind_type
            parser.constant_manifest = 1
            from pcc.frontends.cpp.lowered_unit import constant_argument
            from pcc.frontends.cpp.object_arguments import require_operand
            expression = constant_argument(parser, parser._expression, coord)
            require_operand(parser, expression)
            argument = converted_argument(expression, bind_type(parser, parameter.dtype, bindings), parser.types, coord)
        if parser._peek().kind != "EOF":
            raise CppDiagnostic("cpp.unsupported.template-default-arguments",
                                "this default template argument is not implemented", parser._peek().coord)
        return argument
    except CppDiagnostic as error:
        from pcc.frontends.cpp.retained_types import invalid_expression
        if invalid_expression(error):
            error = SubstitutionFailure(error.code, error.message, error.coord)
        raise noted(error, "in a default template argument")
    finally:
        leave(parser, saved)


def _type_id(parser):
    dtype = parser._type(check_lowering=False)
    return parser._type_declarator().parse_abstract(), dtype
