"""Members of class templates that are defined after the class.

N4659 [temp.mem.func], [temp.static], [temp.mem], [temp.inst]/2-3, [temp.point]/8:

    template <class T> void List<T>::grow() { ... }

The class template keeps the tokens of the definition. When a specialization is
complete, they are read as the definition of a member of an ordinary class,
which the name before the `::` denotes there. A use of the member then requests
its body or its initializer, also if the use comes first.

    template <class T> class List<T>::Node { ... };

This is read where the specialization's member class must be complete
([temp.mem.class], [temp.inst]/2), and sees what is declared before it.
"""
from contextlib import contextmanager, nullcontext
from copy import copy

from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.operators import name_end
from pcc.frontends.cpp.parameter_packs import _declaration_end, balanced_end, header_end
from pcc.frontends.cpp.sema import declaration_serial

_AFTER_NAME = ("(", "=", ";", "{", "[")
_CLASS_KEYS = ("class", "struct", "union")


class OutsideDefinition:
    """The tokens of one definition, without the template-argument-list of the declarator."""

    def __init__(self, parameters, tokens, member, data):
        self.parameters, self.tokens = parameters, tokens
        self.member, self.data = member, data
        self.serial = declaration_serial()

    def renames(self, instantiation):
        return [parameter.name for parameter in self.parameters] != [
            parameter.name for parameter in instantiation.pattern.body_parameters]

    @contextmanager
    def names(self, instantiation):
        """The template parameters with the names that they have in this definition ([temp.param]/6)."""
        from pcc.frontends.cpp.retained_class_templates import parameter_scope
        pattern, scope = instantiation.pattern, instantiation.scope
        if not self.renames(instantiation):
            yield
            return
        saved = dict(scope.names)
        scope.names.clear()
        scope.names.update(parameter_scope(pattern.scope, self.parameters, instantiation.arguments).names)
        try:
            yield
        finally:
            scope.names.clear()
            scope.names.update(saved)


class OutsideClass:
    """The definition of a member class. Its tokens name the template parameters as the class template does."""

    def __init__(self, tokens, member):
        self.tokens, self.member, self.serial = tokens, member, declaration_serial()
        self.members = ()  # As of a class template that is defined.
        self.declares_friends = any([token.value == "friend" for token in tokens])

    def announce(self, parser, dtype):
        """Let the first use that needs this member class to be complete read the definition."""
        from pcc.frontends.cpp.class_templates import complete_with
        instantiation = dtype.instantiation
        # Its members see what is declared before this definition, not before that of the class template.
        own = copy(instantiation)
        own.pattern = copy(instantiation.pattern)
        own.pattern.definition_serial = self.serial
        dtype.instantiation = own
        dtype.layout_state, dtype.layout_pattern, dtype.layout_failure = "incomplete", self, None
        dtype.complete_layout = lambda coord: complete_with(
            parser, dtype, coord, lambda: self._define(parser, own, dtype))

    def _define(self, parser, instantiation, dtype):
        from pcc.frontends.cpp.classes import parse_class, project_class_declarations
        from pcc.frontends.cpp.retained_class_templates import enter, leave
        saved = enter(parser, self.tokens, instantiation.declaration_scope, instantiation.scope, self.serial)
        parser.outside_member = instantiation
        try:
            declaration = parse_class(parser)
            parser.class_template_declarations.extend(project_class_declarations(declaration, dtype.definition))
        except CppDiagnostic as error:
            raise CppDiagnostic(error.code, error.message + " (while instantiating class "
                                + instantiation.pattern.name + "::" + dtype.name + ")", error.coord)
        finally:
            leave(parser, saved)


def announce_class(parser, dtype):
    """A specialization declares the member class `dtype`, which can be defined after the class template."""
    for outside in dtype.instantiation.pattern.outside_definitions:
        if isinstance(outside, OutsideClass) and outside.member.value == dtype.name:
            outside.announce(parser, dtype)


class UndefinedMember:
    """Takes the place of a member function's body until a definition follows."""

    def __init__(self):
        self.requested = None

    def request(self, parser, coord):
        self.requested = self.requested or coord


def has_body(function):
    """Whether this member function of a class template's specialization has a definition so far."""
    return function.class_template_instance is not None and not isinstance(
        function.class_template_instance, UndefinedMember)


def _member_at(tokens, index):
    """The name, the `<` and the member of `name<...>::member`, which the declaration at `index` declares."""
    while tokens[index].value == "template" and tokens[index + 1].value == "<":
        index = header_end(tokens, index + 1)[0]
    if tokens[index].value in ("class", "struct", "union", "enum", "using", "friend", "typedef"):
        return None
    from pcc.frontends.cpp.member_pointers import separator_at
    while tokens[index].kind != "EOF" and tokens[index].value not in ("(", ";", "{", "}", "=", "operator"):
        if tokens[index].value in ("decltype", "__attribute__") and tokens[index + 1].value == "(":
            index = balanced_end(tokens, index + 1)
            continue
        if tokens[index].kind != "ID" or tokens[index + 1].value != "<":
            index += 1
            continue
        end = header_end(tokens, index + 1)[0]
        member = end + separator_at(tokens, end)
        # `C<T>::type (*f)()` declares f.
        if member != end and (tokens[member].value in ("operator", "~") or (
                tokens[member].kind == "ID" and tokens[member + 1].value in _AFTER_NAME
                and (tokens[member + 1].value != "(" or tokens[member + 2].value not in ("*", "&", "&&")))):
            return index, index + 1, member
        index = end
    return None


def _class_at(tokens, index):
    """The name, the `<` and the member of `class name<...>::member {`, which starts at `index`, or None."""
    from pcc.frontends.cpp.member_pointers import separator_at
    if tokens[index].value not in _CLASS_KEYS:
        return None
    index += 1
    while tokens[index].value in ("alignas", "__attribute__"):
        index = balanced_end(tokens, index + 1)
    while tokens[index].kind != "ID" or tokens[index + 1].value != "<":
        step = separator_at(tokens, index) or (1 if tokens[index].kind == "ID" else 0)
        if not step:
            return None
        index += step
    end = header_end(tokens, index + 1)[0]
    member = end + separator_at(tokens, end)
    if member == end or tokens[member].kind != "ID":
        return None
    return index, index + 1, member


def _class_declared(body, name):
    """Whether the class template itself declares the class `name`, and whether it defines it."""
    depth, declared = 0, False
    for index, token in enumerate(body[:-2]):
        depth += {"{": 1, "}": -1}.get(token.value, 0)
        if depth == 1 and token.value in _CLASS_KEYS and body[index + 1].value == name.value:
            if body[index + 2].value in ("{", ":", "final"):
                return True, True
            declared = declared or body[index + 2].value == ";"
    return declared, False


def _renamed(tokens, names, pattern, body):
    """The tokens with the parameter names of the class template ([temp.param]/6)."""
    own = [parameter.name for parameter in pattern.body_parameters]
    changed = {name: known for name, known in zip(names, own) if name and name != known}
    values, inside = {token.value for token in tokens}, {token.value for token in body}
    if not changed:
        return tokens
    # A member of the class template hides a parameter with its name ([temp.local]/8), and `a.T` names a member.
    if not all(changed.values()) or values & set(changed.values()) or inside & set(changed) or any(
            [token.value in changed and before.value in (".", "->", "::", ":")
             for before, token in zip(tokens, tokens[1:])]):
        raise CppDiagnostic("cpp.unsupported.class-templates",
                            "a member class whose definition renames the parameters of its class template is not "
                            "implemented with these names", tokens[0].coord)
    renamed = []
    for token in tokens:
        if token.kind == "ID" and token.value in changed:
            token = copy(token)
            token.value = changed[token.value]
        renamed.append(token)
    return tuple(renamed)


def _parse_class(parser, parameters, parent, place):
    """Keep `class C<...>::member { ... };`. Returns whether it is one."""
    tokens, start = parser.cursor.tokens, parser.cursor.position
    name, angle, member = place
    end = member + 1
    while tokens[end].value not in ("{", ";") and tokens[end].kind != "EOF":
        end = balanced_end(tokens, end) if tokens[end].value in ("(", "[") else end + 1
    template, first = _template(parser, parent, start, name)
    if template is None or tokens[end].value != "{":
        return False
    if tokens[member + 1].value not in ("{", ":", "final") or tokens[member + 2].value == ":":
        raise CppDiagnostic("cpp.unsupported.class-templates",
                            "this member of a member class of a class template is not defined here", tokens[member].coord)
    after = header_end(tokens, angle)[0]
    pattern = _pattern(parser, template, parameters, angle, after)
    if pattern.members is None:
        raise CppDiagnostic("cpp.incomplete-class", "a member of a class template is defined after the class",
                            tokens[name].coord)
    body = pattern.member_tokens if pattern.retained_body is None else pattern.retained_body
    declared, defined = _class_declared(body, tokens[member])
    if not declared:
        raise CppDiagnostic("cpp.no-matching-member", "class template '" + pattern.name + "' declares no class '"
                            + tokens[member].value + "'", tokens[member].coord)
    if defined or any([isinstance(outside, OutsideClass) and outside.member.value == tokens[member].value
                       for outside in pattern.outside_definitions]):
        raise CppDiagnostic("cpp.redefinition", "class '" + tokens[member].value + "' is already defined",
                            tokens[member].coord)
    end = balanced_end(tokens, end)
    parser.cursor.position = end
    parser._expect(";")
    outside = OutsideClass(_renamed((*tokens[start:first], tokens[name], *tokens[after:end + 1]),
                                    [parameter.name for parameter in parameters], pattern, body), tokens[member])
    pattern.outside_definitions.append(outside)
    for instantiation in pattern.instantiations:
        outside.announce(parser, instantiation.dtype.definition.scope.names[tokens[member].value].dtype)
    return True


def parse(parser, parameters, parent):
    """Keep the definition ahead, whose template parameters were read. Returns whether one is."""
    tokens, start = parser.cursor.tokens, parser.cursor.position
    place = _class_at(tokens, start)
    if place is not None:
        return _parse_class(parser, parameters, parent, place)
    place = _member_at(tokens, start)
    if place is None:
        return False
    template, first = _template(parser, parent, start, place[0])
    if template is None:
        return False
    name, angle, member = place
    after = header_end(tokens, angle)[0]
    pattern = _pattern(parser, template, parameters, angle, after)
    if pattern.members is None:
        raise CppDiagnostic("cpp.incomplete-class", "a member of a class template is defined after the class",
                            tokens[name].coord)
    body = pattern.member_tokens if pattern.retained_body is None else pattern.retained_body
    if tokens[member].kind == "ID" and tokens[member].value not in (
            "operator", pattern.name) and all([token.value != tokens[member].value for token in body]):
        raise CppDiagnostic("cpp.no-matching-member", "class template '" + pattern.name + "' has no member '"
                            + tokens[member].value + "'", tokens[member].coord)
    end, data = _end(tokens, member)
    outside = OutsideDefinition(parameters, (*tokens[start:first], tokens[name], *tokens[after:end]),
                                tokens[member], data)
    parser.cursor.position = end
    pattern.outside_definitions.append(outside)
    for instantiation in pattern.instantiations:
        define(parser, instantiation, outside)
    return True


def _template(parser, scope, start, name):
    """The class template that the name at `name` denotes, and the first token of its qualified name."""
    from pcc.frontends.cpp.declarators import QualifiedName
    from pcc.frontends.cpp.member_pointers import separator_at
    tokens, first, path = parser.cursor.tokens, name, [parser.cursor.tokens[name]]
    while first - start >= 2:
        length = 1 if tokens[first - 1].value == "::" else 2
        if not separator_at(tokens, first - length) or tokens[first - length - 1].kind != "ID":
            break
        first -= length + 1
        path.insert(0, tokens[first])
    template = scope.resolve_name(QualifiedName(path, False, tokens[first].coord))
    if template is None or template.kind != "class-template":
        return None, first
    enclosing = template.owner
    while enclosing is not None and enclosing is not scope:
        enclosing = enclosing.parent
    if enclosing is None:
        raise CppDiagnostic("cpp.member-definition-namespace", "a member definition must be in an enclosing namespace",
                            tokens[name].coord)
    return template, first


def _end(tokens, member):
    """The token after the definition of the member, and whether that is an object."""
    if tokens[member].value == "operator":
        end = name_end(tokens, member)
        while tokens[end].value != "(" and tokens[end].kind != "EOF":  # `operator T *()`
            end += 1
    else:
        end = member + (2 if tokens[member].value == "~" else 1)
    if tokens[end].value == "(":
        return _declaration_end(tokens, end), False
    while tokens[end].value != ";" and tokens[end].kind != "EOF":
        end = balanced_end(tokens, end) if tokens[end].value in ("(", "[", "{") else end + 1
    return end + 1, True


def member_ahead(parser):
    """Whether `T C<arguments>::member` starts here."""
    return _member_at(parser.cursor.tokens, parser.cursor.position) is not None


def reject_pack(parser):
    """Diagnose the definition of a member of a class template with a pack, whose parameters are at the cursor."""
    from pcc.frontends.cpp.class_templates import unsupported
    tokens = parser.cursor.tokens
    after, pack = header_end(tokens, parser.cursor.position)
    place = _member_at(tokens, after) if pack else None
    if place is not None:
        unsupported(tokens[place[0]].coord,
                    "a member of a class template with a parameter pack is not implemented here")


def function_ahead(parser):
    """Whether `R C<arguments>::member(` starts here, without a template header."""
    tokens = parser.cursor.tokens
    place = _member_at(tokens, parser.cursor.position)
    return place is not None and tokens[parser.cursor.position].value != "template" and (
        not _end(tokens, place[2])[1])


def define_function(parser, explicit=False):
    """A member of one specialization ([temp.expl.spec]/5,14), an ordinary definition.

    `template <>` precedes it exactly if the class is an implicit
    instantiation, whose member it then replaces.
    """
    from pcc.frontends.cpp.classes import require_complete
    from pcc.frontends.cpp.class_templates import specialize
    tokens, start, scope = parser.cursor.tokens, parser.cursor.position, parser.scope
    name, angle, member = _member_at(tokens, start)
    template, first = _template(parser, scope, start, name)
    if template is None:
        raise CppDiagnostic("cpp.unsupported.template-id-declarators",
                            "this declaration of a member of a specialization is not implemented", tokens[name].coord)
    parser.cursor.position = angle
    dtype = specialize(parser, template, tokens[name].coord)
    after = parser.cursor.position
    require_complete(dtype, tokens[name].coord)
    instantiation = dtype.instantiation
    if explicit == instantiation.pattern.full_specialization:
        raise CppDiagnostic("cpp.invalid-explicit-specialization",
                            "a member of an explicit specialization is defined without template <>" if explicit else
                            "a member of an implicit instantiation is defined after template <>", tokens[name].coord)
    end, data = _end(tokens, member)
    parser.cursor.position = end
    if explicit:
        if tokens[end - 1].value == ";" and not (data and tokens[member + 1].value == "="):
            raise CppDiagnostic("cpp.unsupported.explicit-specialization",
                                "the declaration of an explicitly specialized member is not implemented",
                                tokens[member].coord)
        _replace(dtype, instantiation, tokens[member])
    return _read(parser, instantiation, (*tokens[start:first], tokens[name], *tokens[after:end]))


def _replace(dtype, instantiation, name):
    """Take the member's definition by the class template away from the specialization."""
    symbol = dtype.definition.scope.names.get(name.value)
    if symbol is None or symbol.kind == "function" and len(symbol.overloads) != 1 or symbol.kind not in (
            "function", "value"):
        raise CppDiagnostic("cpp.unsupported.explicit-specialization",
                            "an explicit specialization of this member is not implemented", name.coord)
    if symbol.kind == "function":
        symbol = symbol.overloads[0]
    member = symbol.class_template_instance
    if symbol.defined if member is None else member.requested:
        raise CppDiagnostic("cpp.specialization-after-instantiation",
                            "this explicit specialization of '" + name.value + "' follows a use of it", name.coord)
    symbol.class_template_instance = symbol.template_definition = symbol.definition_linkage = None
    symbol.defined = symbol.explicit_inline = False
    symbol.explicitly_specialized = True
    if member in instantiation.members:
        instantiation.members.remove(member)


def _pattern(parser, template, parameters, angle, after):
    """The primary template or the partial specialization that the arguments name."""
    from pcc.frontends.cpp.class_template_partials import parse_arguments
    from pcc.frontends.cpp.class_templates import ClassTemplatePattern, parameter_key, unsupported
    from pcc.frontends.cpp.templates import type_key
    tokens, primary = parser.cursor.tokens, template.dtype
    if primary.variadic:
        unsupported(tokens[angle].coord, "a member of a class template with a parameter pack is not implemented here")
    if [token.value for token in tokens[angle + 1:after - 1]] == ",".join(
            [parameter.name or "?" for parameter in parameters]).replace(",", " , ").split():
        if parameter_key(primary.parameters) != parameter_key(parameters):
            raise CppDiagnostic("cpp.redeclaration", "class template parameter lists differ", tokens[angle].coord)
        return primary
    position, parser.cursor.position = parser.cursor.position, angle
    try:
        key = tuple([type_key(argument) for argument in parse_arguments(
            parser, primary, parameters, parser.scope.parent)])
    finally:
        parser.cursor.position = position
    for pattern in primary.partial_patterns:
        if isinstance(pattern, ClassTemplatePattern) and tuple(
                [type_key(argument) for argument in pattern.partial_arguments]) == key:
            return pattern
    raise CppDiagnostic("cpp.no-matching-member", "no specialization of '" + primary.name + "' has these arguments",
                        tokens[angle].coord)


def complete(parser, instantiation):
    """Read the definitions that precede the completion of a specialization."""
    instantiation.pattern.instantiations.append(instantiation)
    for outside in instantiation.pattern.outside_definitions:
        if not isinstance(outside, OutsideClass):
            define(parser, instantiation, outside)


def define(parser, instantiation, outside):
    symbol = instantiation.dtype.definition.scope.names.get(outside.member.value)
    if symbol is not None and symbol.kind in ("function", "value") and (
            symbol.overloads[0] if symbol.kind == "function" else symbol).explicitly_specialized:
        return
    if not outside.data:
        _read(parser, instantiation, outside.tokens, outside)
        return
    if symbol is None or not getattr(symbol, "static_data_member", False):
        raise CppDiagnostic("cpp.no-matching-member", "definition does not match a declared static data member",
                            outside.member.coord)
    if symbol.template_definition is not None or symbol.defined:
        raise CppDiagnostic("cpp.redefinition", "static data member has more than one definition", outside.member.coord)
    symbol.template_definition = lambda: _define_object(parser, symbol, instantiation, outside)
    if symbol.used_before_definition:
        symbol.template_definition()


def _read(parser, instantiation, tokens, outside=None):
    from pcc.frontends.cpp.inline_methods import parse_special_definition
    from pcc.frontends.cpp.retained_class_templates import enter, leave
    saved = enter(parser, tokens, instantiation.declaration_scope, instantiation.scope,
                  declaration_serial() if outside is None else outside.serial)
    parser.outside_member, parser.kept_definition = instantiation, outside
    try:
        with nullcontext() if outside is None else outside.names(instantiation):
            if parser._peek().value == "template":
                pack = header_end(parser.cursor.tokens, parser.cursor.position + 1)[1]
                if pack or outside is not None and outside.renames(instantiation):
                    raise CppDiagnostic("cpp.unsupported.class-templates",
                                        "a member template " + ("with a parameter pack is not implemented here" if pack
                                        else "whose definition renames the parameters of its class is not implemented"),
                                        parser._peek().coord)
                parser._template()
                return None
            special, declaration = parse_special_definition(parser)
            return declaration if special else parser._function()
    except CppDiagnostic as error:
        raise CppDiagnostic(error.code, error.message + " (while instantiating class " + instantiation.pattern.name
                            + ")", error.coord)
    finally:
        leave(parser, saved)


def _define_object(parser, symbol, instantiation, outside):
    """[temp.inst]/3: a use instantiates the initializer. Each unit that has one can define the object."""
    from pcc.frontends.cpp.static_data_members import has_inline_definitions
    symbol.used_before_definition = False
    if symbol.defined:
        return
    dynamic = len(parser.dynamic_initializers)
    declaration = _read(parser, instantiation, outside.tokens, outside)
    if len(parser.dynamic_initializers) != dynamic:
        raise CppDiagnostic("cpp.unsupported.dynamic-initialization",
                            "dynamic initialization of a class template's static member is not implemented",
                            outside.member.coord)
    if symbol.internal_linkage:
        declaration.storage = ["static", *declaration.storage]
    elif has_inline_definitions(parser):
        declaration.definition_linkage = "external_odr_data"
    else:
        raise CppDiagnostic("cpp.unsupported.static-data-members",
                            "this static member requires a target with coalesced data definitions", outside.member.coord)
    parser.inline_constant_objects.append(declaration)
    parser.retained_class_records = True


def keep_function(parser, symbol, result_type, scope, parameters, declaration, this, coord):
    from pcc.frontends.cpp.inline_constructors import collect_body
    from pcc.frontends.cpp.inline_methods import DeferredMethod
    keep(parser, DeferredMethod(symbol, result_type, scope, parameters, declaration, this, collect_body(parser), coord))


def keep(parser, pending):
    """Give the body that was read to the request that first uses the member."""
    from pcc.frontends.cpp.deduced_results import bind_member
    from pcc.frontends.cpp.inline_methods import own_definition
    from pcc.frontends.cpp.retained_class_templates import DeferredMember
    instantiation, outside = parser.outside_member, parser.kept_definition
    symbol = pending.symbol
    previous = symbol.class_template_instance
    if previous is not None and not isinstance(previous, UndefinedMember):
        raise CppDiagnostic("cpp.redefinition", "member function already defined", pending.coord)
    own_definition(symbol)
    member = DeferredMember(instantiation, instantiation.dtype.definition, pending, outside)
    symbol.class_template_instance = member
    bind_member(parser, member)
    instantiation.members.append(member)
    if previous is not None and previous.requested is not None:
        member.request(parser, previous.requested)


def await_definitions(definition):
    """Remember the uses of the functions that the class declares only."""
    functions = [function for function in definition.constructors.overloads if function.constructor_user_provided]
    functions += definition.conversion_functions
    if definition.destructor is not None and definition.destructor.destructor_user_provided:
        functions.append(definition.destructor)
    for group in definition.scope.names.values():
        if group.kind == "function" and getattr(group, "class_owner", None) is definition.dtype:
            functions.extend(group.overloads)
    for function in functions:
        if (function.class_template_instance is None and not function.template_parameters and not function.defined
                and function.used_member is None and not getattr(function, "deleted", False)
                and not getattr(function, "method_pure", False)):
            function.class_template_instance = UndefinedMember()
