"""Members that an expression names with their class: `object.C::member`."""
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import unqualified


def fail(coord, detail):
    raise CppDiagnostic('cpp.unsupported.base-classes', detail, coord)


def ordinary_qualifier(parser, name, object_class, coord):
    """[basic.lookup.classref]/4: search the object class before the lexical scope."""
    from pcc.frontends.cpp.declarators import QualifiedName
    from pcc.frontends.cpp.inheritance import base_chain, require_member_access
    if len(name.tokens) != 2 or name.global_scope:
        fail(coord, 'qualified call needs a single ordinary class qualifier')
    part = name.parts[0]
    for current in (object_class, *base_chain(object_class)):
        member = current.definition.scope.names.get(part)
        if member is not None:
            if member.kind != 'type':
                fail(coord, 'non-type or dependent receiver qualifier needs qualified lookup')
            require_member_access(parser.scope, member, object_class, None, coord)
            return member
        if current.name == part:
            symbol = current.declaration_symbol
            if symbol is None:
                fail(coord, 'the injected class name has no ordinary declaration')
            parser.scope.check_named_member_access(symbol, coord)
            return symbol
    qualifier = QualifiedName(name.tokens[:-1], False, name.coord)
    return parser.scope.resolve_name(qualifier, qualifier_only=True)


def _subobject(parser, expression, operator, object_class, end):
    """The object of the class that `C::` ahead names, whose special member follows. The cursor goes there."""
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.declarators import QualifiedName
    from pcc.frontends.cpp.inheritance import (
        base_pointer, base_subobject, is_proper_base, require_accessible_base,
    )
    from pcc.frontends.cpp.member_pointers import naming_type
    first = parser._peek()
    if parser.cursor.position + 1 == end[0]:
        name = QualifiedName([first, parser.cursor.tokens[end[1] + 1]], False, first.coord)
        symbol = ordinary_qualifier(parser, name, object_class, first.coord)
        naming = None if symbol is None or symbol.kind != 'type' else unqualified(symbol.dtype)
    else:
        naming = naming_type(parser, end[0])
    parser.cursor.position = end[1]
    if naming is None or not is_class_type(naming):
        raise CppDiagnostic('cpp.not-a-class', 'the qualifier of a member names no class', first.coord)
    if naming is not object_class:
        if not is_proper_base(naming, object_class):
            raise CppDiagnostic('cpp.invalid-member-access', 'qualifying class is not the object class or its base',
                                first.coord)
        require_accessible_base(parser.scope, object_class, naming, first.coord)
        expression = (base_pointer(parser, expression, naming, first.coord) if operator == '->'
                      else base_subobject(parser, expression, naming, first.coord))
    return expression


def _destruction(parser, expression, operator, object_class, end):
    """`object.C::~C()`: the destructor of that class, also when it is virtual ([class.dtor]/14)."""
    from pcc.frontends.cpp.allocation import explicit_destructor
    first = parser._peek()
    expression = _subobject(parser, expression, operator, object_class, end)
    return explicit_destructor(parser, expression, type(first)(operator, operator, first.coord), qualified=True)


def _conversion(parser, expression, operator, object_class, end):
    """`object.C::operator T()`: the conversion function of that class, also when it is virtual ([class.virtual]/15)."""
    from pcc.frontends.cpp.conversion_functions import named
    coord = parser._peek().coord
    expression = _subobject(parser, expression, operator, object_class, end)
    if operator == '->':
        expression = parser._unary_expression('*', expression, coord)
    return named(parser, expression, coord, qualified=True)


def call(parser, expression, operator, first, object_class):
    from pcc.frontends.cpp.conversion_functions import named_ahead
    from pcc.frontends.cpp.declarators import parse_qualified_name
    from pcc.frontends.cpp.classes import is_class_type, require_complete
    from pcc.frontends.cpp.inheritance import (
        is_proper_base, require_accessible_base, require_member_access, find_member, base_pointer, base_subobject,
    )
    from pcc.frontends.cpp.members import (
        select_member_overload, single_overload, call_member, call_static_member,
    )
    coord = first.coord
    if parser.template_function is not None or parser.instantiating_template:
        fail(coord, 'qualified member calls in template contexts require lookup replay')
    # declaration_name consumed the initial identifier; reuse the same tokens
    # with the existing qualified-id grammar instead of reparsing source text.
    if parser.cursor.tokens[parser.cursor.position - 1] is not first:
        fail(coord, 'qualified operator or reconstructed names require their own grammar')
    parser.cursor.position -= 1
    from pcc.frontends.cpp.operators import named_assignment, qualified_identifier
    start = parser.cursor.position
    from pcc.frontends.cpp.member_pointers import naming_type, nested_name_end
    end = nested_name_end(parser.cursor.tokens, start)
    if end is not None and parser.cursor.tokens[end[1]].value == '~':
        return _destruction(parser, expression, operator, object_class, end)
    if end is not None and named_ahead(parser, end[1]):
        return _conversion(parser, expression, operator, object_class, end)
    if end is not None and any([token.value == '<' for token in parser.cursor.tokens[start:end[0]]]):
        naming = naming_type(parser, end[0])
        parser.cursor.position = end[1]
        identifier = qualified_identifier(parser, start)
        if not is_class_type(naming):
            raise CppDiagnostic('cpp.not-a-class', 'the qualifier of a member names no class', coord)
    else:
        name = parse_qualified_name(parser.cursor, lambda: qualified_identifier(parser, start))
        if len(name.tokens) < 2:
            fail(coord, 'qualified member call requires a class qualifier')
        symbol = ordinary_qualifier(parser, name, object_class, coord)
        if symbol is None or symbol.kind != 'type' or not is_class_type(symbol.dtype):
            fail(coord, 'qualified member call qualifier must name a known class')
        naming, identifier = unqualified(symbol.dtype), name.identifier
    require_complete(naming, coord)
    if naming is not object_class and not is_proper_base(naming, object_class):
        raise CppDiagnostic('cpp.invalid-member-access', 'qualifying class is not the object class or its base', coord)
    if naming is not object_class:
        require_accessible_base(parser.scope, object_class, naming, coord)
    if identifier.value == 'operator=' and (operator == '->' or expression.lvalue):
        return named_assignment(parser, naming, expression if operator == '.' else parser._unary_expression(
            '*', expression, coord), coord)
    group, declaring = find_member(naming, identifier.value)
    if group is not None and (group.kind != 'function' or any(
            [method.template_parameters for method in group.overloads])):
        # Nothing here is a virtual call, so the qualifier only selects the subobject.
        from pcc.frontends.cpp.classes import member_access
        if naming is not object_class:
            expression = (base_pointer(parser, expression, naming, coord) if operator == '->'
                          else base_subobject(parser, expression, naming, coord))
        return member_access(parser, expression, operator, identifier)
    if group is None:
        raise CppDiagnostic('cpp.no-member', "class '" + naming.name + "' has no member '" + identifier.value + "'",
                            coord)
    if not parser._accept('('):
        fail(coord, 'qualified member function requires an immediate call')
    arguments = parser._call_arguments()
    if operator == '.':
        if not expression.lvalue:
            fail(coord, 'qualified call requires a stable object glvalue')
        receiver = parser._unary_expression('&', expression, coord)
    else:
        receiver = expression
    if declaring is not object_class:
        require_accessible_base(parser.scope, object_class, declaring, coord)
        receiver = base_pointer(parser, receiver, declaring, coord)
    selected = select_member_overload(parser, group, receiver,
                                      [parser._decay_array(a) for a in arguments], coord)
    static = getattr(selected, 'method_static', False)
    require_member_access(parser.scope, selected, naming, None if static else object_class, coord)
    one = single_overload(group, selected, coord)
    if static:
        if operator == '.':
            if not expression.discarded_known:
                fail(coord, 'static receiver discarded evaluation is not proven')
            discarded = expression.discarded_node
        else:
            discarded = expression.node
        return call_static_member(parser, one, arguments, coord, discarded, naming=naming)
    return call_member(parser, one, receiver, arguments, coord, virtual_dispatch=False,
                       object_class=object_class, naming_class=naming)
