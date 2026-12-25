"""Members and objects named through a class template-id.

N4659 [temp.names]/1, [basic.lookup.qual]/1 and [class.static.mfct]: in
``S<int>::f(args)`` the simple-template-id names one class specialization,
and qualified lookup finds the static member in that specialization's scope.
The specialization is the shared instance owner of class_templates.py, so
its body is requested exactly as for an object call. A non-static member
function named this way needs an implicit object, so it is valid only in a
member function of that specialization or of a class derived from it, and the
call is not virtual ([class.mfct.non-static]/3, [class.virtual]/15).
``S<1>::K`` names that specialization's member enumerator, a constant with its
member access ([class.access]), and so is its static constexpr data member.
``S<1>(args)`` and ``S<1>{}`` create an object. The specialization owner itself
rejects dependent template-ids.
"""
from pcc.frontends.cpp.classes import is_class_type, require_complete
from pcc.frontends.cpp.declarators import _scope_separator
from pcc.frontends.cpp.diagnostics import CppDiagnostic, SubstitutionFailure
from pcc.frontends.cpp.types import is_enum_type, unqualified


def member_expression(parser, symbol, coord):
    from pcc.frontends.cpp.class_templates import specialize
    return class_expression(parser, specialize(parser, symbol, coord), coord)


def class_expression(parser, owner, coord):
    """The expression that starts with the template-id of class `owner`: `C(...)`, `C{...}` or `C::member`."""
    if _scope_separator(parser.cursor) is None:
        if parser._peek().value in ("(", "{"):
            require_complete(owner, coord)
            from pcc.frontends.cpp.class_values import temporary
            return temporary(parser, owner, coord)
        raise CppDiagnostic("cpp.unsupported.class-initialization",
                            "this use of a class name is not a value", coord)
    parser._accept("template")  # [temp.names]/4: a template-id follows.
    from pcc.frontends.cpp.operators import named_assignment, qualified_identifier
    member = qualified_identifier(parser, None)
    if member.value == "operator=":
        return named_assignment(parser, owner, None, member.coord)
    require_complete(owner, member.coord)
    from pcc.frontends.cpp.inheritance import find_member, require_member_access
    group, declaring = find_member(owner, member.value)
    while group is not None and group.kind == "type" and is_class_type(group.dtype) and (
            _scope_separator(parser.cursor) is not None):
        # [basic.lookup.qual]/1: a member class, or an alias of a class, is a further qualifier.
        if declaring is owner:
            parser.scope.check_member_access(group, member.coord)
        else:
            require_member_access(parser.scope, group, owner, None, member.coord)
        owner, member = unqualified(group.dtype), parser._identifier()
        require_complete(owner, member.coord)
        group, declaring = find_member(owner, member.value)
    if group is None:
        raise CppDiagnostic("cpp.no-member", "class '" + owner.name + "' has no member '" + member.value + "'",
                            member.coord)
    if group.kind in ("alias-template", "class-template") and parser._peek().value == "<":
        if declaring is owner:
            parser.scope.check_member_access(group, member.coord)
        else:
            require_member_access(parser.scope, group, owner, None, member.coord)
        dtype = unqualified(template_member_type(parser, group, member.coord))
        if is_class_type(dtype):
            return class_expression(parser, dtype, member.coord)
    if group.kind == "type" and is_class_type(group.dtype) and parser._peek().value in ("(", "{"):
        if declaring is owner:
            parser.scope.check_member_access(group, member.coord)
        else:
            require_member_access(parser.scope, group, owner, None, member.coord)
        return class_expression(parser, unqualified(group.dtype), member.coord)
    from pcc.frontends.cpp.members import call_static_member, is_static_group
    if group.kind == "type" and is_enum_type(group.dtype) and _scope_separator(parser.cursor) is not None:
        # [basic.lookup.qual]/1: an enumeration qualifies its enumerators.
        if declaring is owner:
            parser.scope.check_member_access(group, member.coord)
        else:
            require_member_access(parser.scope, group, owner, None, member.coord)
        member = parser._identifier()
        named = unqualified(group.dtype).scope.lookup_qualified(member.value, member.coord)
        if named is None or named.kind != "enumerator":
            raise CppDiagnostic("cpp.no-member", "the enumeration has no enumerator '" + member.value + "'", member.coord)
        result = parser._enum_constant_expression(named.dtype, named.enum_value, member.coord)
        result.decltype_entity = named.dtype
        return result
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
    if getattr(group, "static_data_member", False):
        if declaring is owner:
            parser.scope.check_member_access(group, member.coord)
        else:
            require_member_access(parser.scope, group, owner, None, member.coord)
        from pcc.frontends.cpp.static_data_members import constant_value, object_expression
        if getattr(group, "value_only_constant", False):
            return constant_value(parser, group, member.coord)
        return object_expression(parser, group, member.coord)
    from pcc.frontends.cpp.references import ordinary_class_result_context
    if group.kind == "member" and ordinary_class_result_context(parser):
        from pcc.frontends.cpp.classes import named_data_member
        result = named_data_member(parser, group, owner, member.coord)
        result.qualified_member = group
        return result
    from pcc.frontends.cpp.member_template_calls import call as call_template, has_templates
    if group.kind == "function" and has_templates(group) and ordinary_class_result_context(parser):
        explicit = parser._explicit_template_arguments(allow_class_types=True) if parser._peek().value == "<" else None
        parser._expect("(")
        return call_template(parser, group, None, parser._call_arguments(), member.coord, explicit=explicit,
                             named=True, virtual_dispatch=False, naming=owner)
    if group.kind == "function" and not is_static_group(group) and parser._peek().value == "(":
        from pcc.frontends.cpp.members import call_named_member
        if ordinary_class_result_context(parser):
            parser._expect("(")
            return call_named_member(parser, group, parser._call_arguments(), member.coord,
                                     virtual_dispatch=False, naming=owner)
        parser._implicit_object(owner, member.coord)
    if (group.kind == "function" and is_static_group(group) and parser._peek().value != "("
            and ordinary_class_result_context(parser)):
        from pcc.frontends.cpp.function_pointers import designator
        return designator(parser, group, member.coord, owner)
    if group.kind != "function" or not is_static_group(group) or parser._peek().value != "(":
        raise CppDiagnostic("cpp.unsupported.class-templates",
                            "only static member calls through a class template-id are implemented", member.coord)
    parser._expect("(")
    return call_static_member(parser, group, parser._call_arguments(), member.coord, naming=owner)


class TemplateMemberTypePattern:
    """One definition-bound dependent qualified type.

    Its owner is a dependent template-id in a class alias, or a template type
    parameter in a data member, an alias or a function template signature.
    """
    cpp_dependent_type = True
    cpp_template_member_type_pattern = True

    def __init__(self, owner, name, scope, coord):
        self.owner, self.name, self.scope, self.coord = owner, name, scope, coord


def require_template_name(parser, name):
    """[temp.names]/5: the name after `template` is a template-id."""
    symbol = parser.scope.resolve_name(name)
    template = symbol is not None and (symbol.kind in ('class-template', 'alias-template')
                                       or symbol.kind == 'function' and any(
        candidate.template_parameters for candidate in symbol.overloads))
    if not template or parser._peek().value != '<':
        raise CppDiagnostic('cpp.invalid-template-name',
                            "'template' must precede the name and arguments of a template", name.template_keyword)


def names_parameter_member(parser):
    """Whether `T::` follows, where `T` is a template type parameter."""
    token = parser._peek()
    first = parser.scope.lookup(token.value) if token.kind == 'ID' else None
    if first is None or first.kind != 'template-type':
        return False
    with parser.cursor.tentative():
        parser.cursor.take()
        return _scope_separator(parser.cursor) is not None


def parameter_member_type(parser):
    """The dependent type `T::name`."""
    first = parser.scope.lookup(parser.cursor.take().value)
    _scope_separator(parser.cursor)
    member = parser._identifier()
    if parser._peek().value in (':', '::', '<'):
        raise CppDiagnostic('cpp.unsupported.templates',
                            'only a direct member type of a template parameter is implemented', member.coord)
    return TemplateMemberTypePattern(first.dtype, member.value, parser.scope, member.coord)


def names_member_type(owner, name, coord):
    """Whether lookup finds an accessible-or-not member type `name` in `owner`."""
    if not is_class_type(owner):
        return False
    require_complete(owner, coord)
    from pcc.frontends.cpp.inheritance import find_member
    symbol, _declaring = find_member(owner, name)
    return symbol is not None and symbol.kind == 'type'


def names_member(owner, name, coord):
    """Whether lookup finds a member `name`, of any kind and access, in `owner`."""
    if is_enum_type(owner):
        return name in owner.scope.names
    if not is_class_type(owner):
        return False
    require_complete(owner, coord)
    from pcc.frontends.cpp.inheritance import find_member
    return find_member(owner, name)[0] is not None


def select_member_type(owner, name, scope, coord):
    symbol = _select_member(owner, name, scope, coord)
    if symbol.kind != 'type':
        raise SubstitutionFailure('cpp.template-member-not-type', 'qualified template member does not name a type',
                                  coord)
    return symbol.dtype


def _select_member(owner, name, scope, coord):
    """The member type or member alias template `name` of a class, after access control."""
    if not is_class_type(owner):
        raise SubstitutionFailure('cpp.not-a-class', "'" + name + "' is looked up in a type that is not a class",
                                  coord)
    if getattr(owner, 'layout_state', None) == 'incomplete' and owner.layout_pattern.members is None:
        raise SubstitutionFailure('cpp.incomplete-class', 'class template definition is unavailable', coord)
    require_complete(owner, coord)
    from pcc.frontends.cpp.inheritance import find_member, require_member_access
    symbol, declaring = find_member(owner, name)
    if symbol is None:
        raise SubstitutionFailure('cpp.no-member', 'class template specialization has no member ' + name, coord)
    if symbol.kind not in ('type', 'alias-template', 'class-template'):
        raise SubstitutionFailure('cpp.template-member-not-type', 'qualified template member does not name a type',
                                  coord)
    if declaring is owner:
        scope.check_member_access(symbol, coord)
    else:
        require_member_access(scope, symbol, owner, None, coord)
    return symbol


def require_named_member(parser):
    """Report the member that `typename C::name` ahead does not find in a complete class."""
    from pcc.frontends.cpp.declarators import QualifiedName
    if parser._peek().kind != 'ID':
        return
    with parser.cursor.tentative():
        name = parser._name()
    if len(name.parts) > 1:
        owner = parser.scope.resolve_name(QualifiedName(name.tokens[:-1], name.global_scope, name.coord),
                                          qualifier_only=True)
        if owner is not None and owner.kind == 'type' and is_class_type(owner.dtype) and owner.dtype.complete:
            _select_member(owner.dtype, name.parts[-1], parser.scope, name.coord)


def template_member_type(parser, symbol, coord):
    """The type that a member alias or class template names with the arguments ahead."""
    if symbol.kind == 'alias-template':
        from pcc.frontends.cpp.alias_templates import named_type
        return named_type(parser, symbol, coord).dtype
    from pcc.frontends.cpp.class_templates import specialize
    return specialize(parser, symbol, coord)


def _member_type(parser, owner):
    """The type that `[template] name [<arguments>]` at the cursor names in `owner`."""
    keyword = parser._accept('template')
    if parser._peek().value == 'operator':
        raise SubstitutionFailure('cpp.template-member-not-type', 'an operator function does not name a type',
                                  parser._peek().coord)
    member = parser._identifier()
    symbol = _select_member(owner, member.value, parser.scope, member.coord)
    if symbol.kind != 'type':
        return template_member_type(parser, symbol, member.coord)
    if keyword is not None:
        raise CppDiagnostic('cpp.invalid-template-name',
                            "'template' must precede the name and arguments of a template", keyword.coord)
    return symbol.dtype


def member_follows(parser):
    """Whether `::name` or `::template name` is ahead, and not a pointer to member."""
    with parser.cursor.tentative():
        return _scope_separator(parser.cursor) is not None and (
            parser._peek().kind == 'ID' or parser._peek().value == 'template')


def nested_type(parser, owner):
    """The type at the end of `::name::name...` after a class. The cursor is at the first `::`."""
    while member_follows(parser):
        _scope_separator(parser.cursor)
        owner = _member_type(parser, unqualified(owner))
    return owner


def member_type_if_present(parser, owner, coord, *, requires_typename=False):
    if _scope_separator(parser.cursor) is None:
        return None
    if getattr(owner, 'cpp_dependent_type', False):
        if (not requires_typename and getattr(parser, 'class_template_member_alias', False)
                and getattr(owner, 'cpp_template_id_pattern', False)):
            # Tentative type argument parsing must leave a dependent static
            # value to the ordinary expression owner, not accept it as a type.
            raise CppDiagnostic('cpp.template-member-not-type', 'dependent qualified type requires typename', coord)
        if (not requires_typename or not (getattr(parser, 'class_template_member_alias', False)
                                          or parser.function_template_type_patterns)
                or not getattr(owner, 'cpp_template_id_pattern', False)):
            raise CppDiagnostic('cpp.unsupported.class-templates', 'dependent qualified template member types require typed alias substitution', coord)
        member = parser._identifier()
        return TemplateMemberTypePattern(owner, member.value, parser.scope, member.coord)
    return nested_type(parser, _member_type(parser, owner))
