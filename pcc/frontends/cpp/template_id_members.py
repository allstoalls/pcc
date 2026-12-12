"""Static member calls and enumerators named through a nondependent class template-id.

N4659 [temp.names]/1, [basic.lookup.qual]/1 and [class.static.mfct]: in
``S<int>::f(args)`` the simple-template-id names one class specialization,
and qualified lookup finds the static member in that specialization's scope.
The specialization is the shared instance owner of class_templates.py, so
its body is requested exactly as for an object call. Named this way outside
its class, a non-static member function is invalid. ``S<1>::K`` names that
specialization's member enumerator, a constant with its member access
([class.access]); data members, member types, implicit-object calls and a
functional cast of the template-id remain explicit gaps. The specialization
owner itself rejects dependent template-ids.
"""
from pcc.frontends.cpp.classes import require_complete
from pcc.frontends.cpp.declarators import _scope_separator
from pcc.frontends.cpp.diagnostics import CppDiagnostic


def member_expression(parser, symbol, coord):
    from pcc.frontends.cpp.class_templates import specialize
    owner = specialize(parser, symbol, coord)
    if _scope_separator(parser.cursor) is None:
        raise CppDiagnostic("cpp.unsupported.class-initialization",
                            "class temporary materialization is not implemented", coord)
    member = parser._identifier()
    require_complete(owner, member.coord)
    from pcc.frontends.cpp.inheritance import find_member, require_member_access
    group, declaring = find_member(owner, member.value)
    if group is None:
        raise CppDiagnostic("cpp.no-member", "class '" + owner.name + "' has no member '" + member.value + "'",
                            member.coord)
    from pcc.frontends.cpp.members import call_static_member, is_static_group
    if group.kind == "enumerator":
        if declaring is owner:
            parser.scope.check_member_access(group, member.coord)
        else:
            require_member_access(parser.scope, group, owner, None, member.coord)
        result = parser._enum_constant_expression(group.dtype, group.enum_value, member.coord)
        result.decltype_entity = group.dtype
        return result
    if getattr(group, "template_static_constant", False):
        if declaring is owner:
            parser.scope.check_member_access(group, member.coord)
        else:
            require_member_access(parser.scope, group, owner, None, member.coord)
        from pcc.frontends.cpp.class_template_static_constants import value_expression
        return value_expression(parser, group, member.coord)
    if declaring is not owner:
        raise CppDiagnostic("cpp.unsupported.class-templates",
                            "inherited template-id value members require a separate static/object owner", member.coord)
    if group.kind == "function" and not is_static_group(group) and parser._peek().value == "(":
        current = parser.member_function
        if current is None or getattr(current, "class_owner", None) is not owner:
            # [class.mfct.non-static]/1: no object outside its own members.
            raise CppDiagnostic("cpp.nonstatic-member-without-object", "a non-static member requires an object",
                                member.coord)
    if group.kind != "function" or not is_static_group(group) or parser._peek().value != "(":
        raise CppDiagnostic("cpp.unsupported.class-templates",
                            "only static member calls through a class template-id are implemented", member.coord)
    parser._expect("(")
    return call_static_member(parser, group, parser._call_arguments(), member.coord)


class TemplateMemberTypePattern:
    """One definition-bound dependent qualified type in a class alias."""
    cpp_dependent_type = True
    cpp_template_member_type_pattern = True

    def __init__(self, owner, name, scope, coord):
        self.owner, self.name, self.scope, self.coord = owner, name, scope, coord


def select_member_type(owner, name, scope, coord):
    require_complete(owner, coord)
    from pcc.frontends.cpp.inheritance import find_member, require_member_access
    symbol, declaring = find_member(owner, name)
    if symbol is None:
        raise CppDiagnostic('cpp.no-member', 'class template specialization has no member ' + name, coord)
    if symbol.kind != 'type':
        raise CppDiagnostic('cpp.template-member-not-type', 'qualified template member does not name a type', coord)
    if declaring is owner:
        scope.check_member_access(symbol, coord)
    else:
        require_member_access(scope, symbol, owner, None, coord)
    return symbol.dtype


def member_type_if_present(parser, owner, coord, *, requires_typename=False):
    if _scope_separator(parser.cursor) is None:
        return None
    if getattr(owner, 'cpp_dependent_type', False):
        if (not requires_typename and getattr(parser, 'class_template_member_alias', False)
                and getattr(owner, 'cpp_template_id_pattern', False)):
            # Tentative type argument parsing must leave a dependent static
            # value to the ordinary expression owner, not accept it as a type.
            raise CppDiagnostic('cpp.template-member-not-type', 'dependent qualified type requires typename', coord)
        if (not requires_typename or not getattr(parser, 'class_template_member_alias', False)
                or not getattr(owner, 'cpp_template_id_pattern', False)):
            raise CppDiagnostic('cpp.unsupported.class-templates', 'dependent qualified template member types require typed alias substitution', coord)
        member = parser._identifier()
        return TemplateMemberTypePattern(owner, member.value, parser.scope, member.coord)
    member = parser._identifier()
    return select_member_type(owner, member.value, parser.scope, member.coord)
