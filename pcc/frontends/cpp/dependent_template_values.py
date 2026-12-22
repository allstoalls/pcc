"""Definition-bound dependent qualified static values, N4659 [temp.dep].

Retain the actual template declaration, typed argument identities, member
name and definition scope; the selected concrete specialization owns lookup,
access, storage and value proof. This slice admits integral static constexpr
members, not arbitrary dependent member calls or dependent type aliases.
"""
from pcc.frontends.cpp.classes import require_complete
from pcc.frontends.cpp.constants import KNOWN
from pcc.frontends.cpp.declarators import _scope_separator
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.templates import IntegralArgument, Pattern, ValueParameter, dependent, substitute


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.dependent-template-value", message, coord)


def _ordinary_constant(symbol):
    """A constant member of a class that is bound for each specialization."""
    return (getattr(symbol, "static_data_member", False)
            and symbol.constant_fact is not None and symbol.constant_fact.status == KNOWN)


def select_static_member(owner, name, scope, coord):
    from pcc.frontends.cpp.inheritance import find_member, require_member_access
    require_complete(owner, coord)
    symbol, declaring = find_member(owner, name)
    if symbol is None:
        raise CppDiagnostic("cpp.no-member", "specialization has no member '" + name + "'", coord)
    if declaring is owner:
        scope.check_member_access(symbol, coord)
    else:
        require_member_access(scope, symbol, owner, None, coord)
    if not getattr(symbol, "template_static_constant", False) and not _ordinary_constant(symbol):
        unsupported(coord, "qualified dependent value requires an owned integral static constexpr member")
    return symbol


def parse_member(parser, origin, coord):
    from pcc.frontends.cpp.class_templates import bind_arguments, specialization
    from pcc.frontends.cpp.parser import Expression
    arguments = bind_arguments(parser, origin.dtype, allow_dependent=True, allow_function_patterns=True)
    if _scope_separator(parser.cursor) is None:
        unsupported(coord, "dependent template-id requires a qualified value name")
    member = parser._identifier()
    if not any(isinstance(arg, ValueParameter) or dependent(arg)
               for arg in arguments if not isinstance(arg, IntegralArgument)):
        # Nondependent lookup still happens at the definition point.
        owner = specialization(parser, origin, arguments, coord)
        symbol = select_static_member(owner, member.value, parser.scope, member.coord)
        if _ordinary_constant(symbol) and not getattr(symbol, "template_static_constant", False):
            return Expression(Pattern("constant-name", member.coord, (symbol, symbol.constant_fact)),
                              symbol.dtype, True, symbol, constant_fact=symbol.constant_fact,
                              decltype_entity=symbol.dtype)
        from pcc.frontends.cpp.class_template_static_constants import materialize
        previous = parser.template_function
        parser.template_function = None
        try:
            materialize(parser, symbol, member.coord)
        finally:
            parser.template_function = previous
        return Expression(Pattern("concrete-static-constant", member.coord, symbol),
                          symbol.dtype, True, symbol, constant_fact=symbol.constant_fact,
                          decltype_entity=symbol.dtype)
    return Expression(Pattern("dependent-qualified-value", member.coord,
                              (origin, arguments, member.value, parser.scope)),
                      None, True)


def substitute_arguments(parser, arguments, bindings):
    from pcc.frontends.cpp.class_templates import specialization
    return tuple(substitute(argument, bindings,
                            instantiate_class=lambda origin, args, at: specialization(parser, origin, args, at))
                 for argument in arguments)


def replay_member(parser, value, bindings, coord):
    from pcc.frontends.cpp.class_templates import specialization
    from pcc.frontends.cpp.class_template_static_constants import value_expression
    origin, arguments, name, scope = value
    arguments = substitute_arguments(parser, arguments, bindings)
    if any(isinstance(arg, ValueParameter) or dependent(arg)
           for arg in arguments if not isinstance(arg, IntegralArgument)):
        unsupported(coord, "qualified value arguments remain dependent")
    owner = specialization(parser, origin, arguments, coord)
    symbol = select_static_member(owner, name, scope, coord)
    if getattr(symbol, "template_static_constant", False):
        return value_expression(parser, symbol, coord)
    from pcc.frontends.cpp.static_data_members import constant_value, object_expression
    if getattr(symbol, "value_only_constant", False):
        return constant_value(parser, symbol, coord)
    return object_expression(parser, symbol, coord)
