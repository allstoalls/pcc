"""Templates with one parameter pack ([temp.variadic]).

The pack of a class, alias or variable template is its last parameter, of types, of templates or of
constants of one integral or enumeration type, which can be an earlier parameter. The
definition of the template is kept as tokens and bound for each specialization
(retained_class_templates.py, retained_variable_templates.py). pack_expansion.py first
writes out its expansions for the number of arguments of that specialization.

Partial specializations with packs belong to partial_packs.py, function templates to
parameter_packs.py.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.elaborated_types import class_ahead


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
        from pcc.frontends.cpp.placeholder_parameters import placeholder
        from pcc.frontends.cpp.templates import TypeParameter
        from pcc.frontends.cpp.types import is_enum_type
        if (not isinstance(pack_type, TypeParameter) and not is_enum_type(pack_type)
                and placeholder(pack_type) is None and not parser.types.integral(pack_type)):
            unsupported(ellipsis.coord, "only packs of integral or enumeration constants are implemented")
    if parser._peek().value == "using":
        from pcc.frontends.cpp.alias_templates import parse_declaration as parse_alias
        parse_alias(parser, parameters, parent, member_definition, pack=(pack, pack_type))
        return
    if parser._peek().value == "union" or not class_ahead(parser.cursor.tokens, parser.cursor.position):
        from pcc.frontends.cpp import retained_variable_templates
        if retained_variable_templates.pack_definition_ahead(parser, member_definition, parent):
            retained_variable_templates.parse_definition(parser, parameters, parent, (pack, pack_type))
            return
        unsupported(ellipsis.coord, "this template with a parameter pack is not implemented")
    _parse_class(parser, parameters, pack, pack_type, parent, ellipsis.coord, member_definition)


def _parse_class(parser, parameters, pack, pack_type, parent, coord, member_definition):
    from pcc.frontends.cpp.class_templates import (
        ClassTemplatePattern, check_member_name, declare_template, definition_serial,
    )
    from pcc.frontends.cpp.inline_constructors import collect_body
    header = parser.cursor.tokens[parser.template_header_start:parser.cursor.position]
    keyword = parser.cursor.take()
    if parent.kind != "namespace" and member_definition is None:
        unsupported(coord)
    name = parser._identifier()
    check_member_name(name, member_definition)
    if parser._peek().value not in ("{", ";", ":", "final"):
        unsupported(name.coord, "this declaration of a variadic class template is not implemented")
    previous = parent.names.get(name.value)
    if previous is None:
        pattern = ClassTemplatePattern(name.value, parameters, parent, keyword.value, name.coord)
        pattern.variadic, pattern.pack_type = True, pack_type
        declare_template(parent, name, pattern, member_definition)
    else:
        pattern = previous.dtype
        from pcc.frontends.cpp.class_templates import parameter_key
        from pcc.frontends.cpp.templates import type_key
        if (previous.kind != "class-template" or not pattern.variadic or previous.owner is not parent
                or parameter_key(pattern.parameters) != parameter_key(parameters)
                or type_key(pattern.pack_type) != type_key(pack_type)):
            raise CppDiagnostic("cpp.redeclaration", "class template conflicts with another declaration", name.coord)
    pattern.headers.append(header)
    if parser._peek().value != ";":
        if pattern.retained_body is not None:
            raise CppDiagnostic("cpp.class-redefinition", "class template is already defined", name.coord)
        pattern.parameters = pattern.body_parameters = parameters
        pattern.pack_name, pattern.pack_limit = pack, keyword.pack_limit
        from pcc.frontends.cpp.parameter_packs import class_body
        start = parser.cursor.position
        parser.cursor.position = class_body(parser.cursor.tokens, start)  # After `final` and the base clause.
        collect_body(parser)
        pattern.retained_body = tuple(parser.cursor.tokens[start:parser.cursor.position])
        pattern.definition_serial = definition_serial(pattern)
        pattern.members = ()
    parser._expect(";")


def bind_arguments(pattern, explicit, bind):
    """The fixed arguments, then those of the pack, as one flat tuple."""
    from pcc.frontends.cpp.templates import TemplateParameter, TypeParameter, ValueParameter, substitute
    count = len(pattern.parameters)
    fixed = bind(pattern.parameters, explicit[:count])
    if isinstance(pattern.pack_type, TemplateParameter):
        from pcc.frontends.cpp.template_template_parameters import bind_argument
        return fixed + tuple(bind_argument(pattern.pack_type, arg) for arg in explicit[count:])
    dtype = None if pattern.pack_type is None else substitute(pattern.pack_type, fixed)
    elements = tuple(
        TypeParameter(index, "", argument.coord) if dtype is None else ValueParameter(index, "", dtype, argument.coord)
        for index, argument in enumerate(explicit[count:]))
    return fixed + bind(elements, explicit[count:])


def element_parameters(pattern, count):
    """The parameters of a template for `count` arguments, one for each element of its pack."""
    from pcc.frontends.cpp.pack_expansion import element_name
    from pcc.frontends.cpp.templates import TemplateParameter, TypeParameter, ValueParameter
    fixed = len(pattern.parameters)
    if not pattern.variadic or pattern.pack_name is None:
        return pattern.parameters
    names = [element_name(pattern.pack_name, index) for index in range(count - fixed)]
    prototype = pattern.pack_type
    if isinstance(prototype, TemplateParameter):
        return (*pattern.parameters, *[
            TemplateParameter(index, name, pattern.coord, prototype.symbol, prototype.parser)
            for index, name in enumerate(names, fixed)])
    return (*pattern.parameters, *[
        TypeParameter(index, name, pattern.coord) if pattern.pack_type is None
        else ValueParameter(index, name, pattern.pack_type, pattern.coord) for index, name in enumerate(names, fixed)])


def bind_pack(parser, scope, pattern, arguments, tokens, serial, form):
    """Declare the elements of the pack in the scope of a specialization; returns the tokens to bind there."""
    if not pattern.variadic or pattern.pack_name is None:
        return tokens
    from pcc.frontends.cpp.pack_expansion import element_name, written
    from pcc.frontends.cpp.retained_class_templates import declare_argument, enter, leave
    elements, expanding = arguments[len(pattern.parameters):], []
    for index, element in enumerate(elements):
        if getattr(element, "cpp_pack_expansion", False):
            # `A<T...>` in the signature of a function template, for an alias template A.
            element = element.pattern
            expanding.append(index)
        declare_argument(scope, element_name(pattern.pack_name, index), element, pattern.coord)
    key = len(elements), tuple(expanding)
    if key not in pattern.expansions:
        saved = enter(parser, tokens, scope, scope, serial)
        try:
            pattern.expansions[key] = tuple(written(
                parser, tokens, {pattern.pack_name: (pattern.pack_type is None, len(elements))}, form,
                frozenset(expanding)))
        finally:
            leave(parser, saved)
    return pattern.expansions[key]


def written_member(parser, instantiation, tokens, serial, expansions, form):
    """The definition of a member that follows the class template, for the elements of this specialization's pack.

    bind_pack() has declared them.
    """
    pattern, scope = instantiation.pattern, instantiation.scope
    if not getattr(pattern, "variadic", False) or pattern.pack_name is None:
        return tokens
    from pcc.frontends.cpp.pack_expansion import written
    from pcc.frontends.cpp.retained_class_templates import enter, leave
    count = len(instantiation.arguments) - len(pattern.parameters)
    if count not in expansions:
        saved = enter(parser, tokens, scope, scope, serial)
        try:
            expansions[count] = tuple(written(parser, tokens, {pattern.pack_name: (pattern.pack_type is None, count)}, form))
        finally:
            leave(parser, saved)
    return expansions[count]


def reject_expansion(parser):
    """Diagnose the `...` at the cursor. pack_expansion.py has written out each expansion of a parameter pack."""
    raise CppDiagnostic("cpp.invalid-pack", "this expansion names no parameter pack", parser._peek().coord)
