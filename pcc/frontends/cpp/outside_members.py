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

    template <class T> void List<T>::Node::remove() { ... }

A member of a member class is defined when that class is complete.

    template <class... T> void Table<T...>::clear() { ... }

The expansions of the pack are written out for the number of elements of the
specialization, as in the class itself (variadic_templates.py). This has the
explicit gap of a partial specialization with a pack.
"""
from contextlib import contextmanager, nullcontext
from copy import copy

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.elaborated_types import CLASS_KEYS, names_type
from pcc.frontends.cpp.members import SpecializedMember
from pcc.frontends.cpp.operators import name_end
from pcc.frontends.cpp.parameter_packs import _declaration_end, balanced_end, class_body, header_end
from pcc.frontends.cpp.sema import Scope, declaration_serial
from pcc.frontends.cpp.types import unqualified

_AFTER_NAME = ("(", "=", ";", "{", "[")
PARAMETER = "__pcc_class_parameter_"


class OutsideDefinition:
    """The tokens of one definition, without the template-argument-list of the declarator."""

    def __init__(self, parameters, tokens, classes, member, data):
        self.parameters, self.tokens = parameters, tokens
        self.classes = classes  # The names of the member classes on the way to the member.
        self.member, self.data = member, data
        self.hidden = ()  # The names of the template parameters that _numbered() replaced.
        self.serial = declaration_serial()
        self.expansions = {}  # The tokens for each number of elements of the pack.

    def renames(self, instantiation):
        return [parameter.name for parameter in self.parameters] != [
            parameter.name for parameter in instantiation.pattern.body_parameters]

    @contextmanager
    def names(self, instantiation):
        """The template parameters with the names that they have in this definition ([temp.param]/6)."""
        from pcc.frontends.cpp.retained_class_templates import parameter_scope
        if not self.renames(instantiation):
            with own_names(instantiation.scope):
                yield
            return
        with _names(instantiation.scope, parameter_scope(
                instantiation.pattern.scope, self.parameters, instantiation.arguments).names):
            yield


@contextmanager
def _names(scope, names):
    saved, own = dict(scope.names), scope.own_names
    scope.own_names = saved if own is None else own
    scope.names.clear()
    scope.names.update(names)
    try:
        yield
    finally:
        scope.names.clear()
        scope.names.update(saved)
        scope.own_names = own


def own_names(scope):
    """The template parameters in `scope` with the names that the class template gives them.

    A definition with other names can request one that the class has.
    """
    return nullcontext() if getattr(scope, "own_names", None) is None else _names(scope, scope.own_names)


class OutsideClass:
    """The definition of a member class. Its tokens name the template parameters as the class template does."""

    def __init__(self, tokens, member):
        self.tokens, self.member, self.serial = tokens, member, declaration_serial()
        self.expansions = {}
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
        tokens = _written(parser, instantiation, self, "member class")
        saved = enter(parser, tokens, instantiation.declaration_scope, instantiation.scope, self.serial)
        parser.outside_member = instantiation
        try:
            declaration = parse_class(parser)
            parser.class_template_declarations.extend(project_class_declarations(declaration, dtype.definition))
        except CppDiagnostic as error:
            raise CppDiagnostic(error.code, error.message + " (while instantiating class "
                                + instantiation.pattern.name + "::" + dtype.name + ")", error.coord)
        finally:
            leave(parser, saved)
        for outside in tuple(instantiation.pattern.outside_definitions):
            if isinstance(outside, OutsideDefinition) and outside.classes[:1] == (dtype.name,):
                define(parser, dtype.enclosing_class.instantiation, outside)


def announce_class(parser, dtype):
    """A specialization declares the member class `dtype`, which can be defined after the class template."""
    for outside in dtype.instantiation.pattern.outside_definitions:
        if isinstance(outside, OutsideClass) and outside.member.value == dtype.name:
            outside.announce(parser, dtype)


class DeclaredSpecialization:
    """`template <> T C<A>::f(P);`, read with an empty body that `keep` drops ([temp.expl.spec]/6)."""

    def __init__(self, serial):
        self.serial = serial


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
    """The name, the `<`, what follows the `::` and the member of `name<...>::member`, which `index` declares.

    In `name<...>::inner::member`, the member class follows the `::`.
    """
    while tokens[index].value == "template" and tokens[index + 1].value == "<":
        index = header_end(tokens, index + 1)[0]
    if tokens[index].value in ("class", "struct", "union", "enum", "using", "friend", "typedef"):
        return None
    from pcc.frontends.cpp.member_pointers import separator_at
    grouped = False
    while tokens[index].kind != "EOF" and tokens[index].value not in (";", "{", "}", "=", "operator"):
        if tokens[index].value == "(":  # `T (*C<T>::m)(T)`
            if grouped or tokens[index + 1].value not in ("*", "&", "&&"):
                return None
            grouped, index = True, index + 1
            continue
        if tokens[index].value in ("decltype", "__attribute__") and tokens[index + 1].value == "(":
            index = balanced_end(tokens, index + 1)
            continue
        if tokens[index].kind != "ID" or tokens[index + 1].value != "<":
            index += 1
            continue
        end = header_end(tokens, index + 1)[0]
        first = member = end + separator_at(tokens, end)
        while member != end and tokens[member].kind == "ID" and separator_at(tokens, member + 1):
            member += 1 + separator_at(tokens, member + 1)
        # `C<T>::type (*f)()` declares f.
        if member != end and (tokens[member].value in ("operator", "~") or (
                tokens[member].kind == "ID" and tokens[member + 1].value in (*_AFTER_NAME, *")" * grouped)
                and (tokens[member + 1].value != "(" or tokens[member + 2].value not in ("*", "&", "&&")))):
            return index, index + 1, first, member
        index = end
    return None


def _class_at(tokens, index):
    """The name, the `<` and the member of `class name<...>::member {`, which starts at `index`, or None."""
    from pcc.frontends.cpp.member_pointers import separator_at
    if tokens[index].value not in CLASS_KEYS:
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
        if depth == 1 and token.value in CLASS_KEYS and body[index + 1].value == name.value:
            if body[index + 2].value in ("{", ":", "final"):
                return True, True
            declared = declared or body[index + 2].value == ";"
    return declared, False


def _written(parser, instantiation, outside, form):
    """The tokens of the definition with the expansions of the class template's pack written out."""
    from pcc.frontends.cpp.variadic_templates import written_member
    return written_member(parser, instantiation, outside.tokens, outside.serial, outside.expansions, form)


def _renamed(tokens, names, pattern, body):
    """The tokens with the parameter names of the class template ([temp.param]/6), or None if one means something else."""
    own = [parameter.name for parameter in pattern.body_parameters]
    if pattern.variadic:
        own.append(pattern.pack_name)
    changed = {name: known for name, known in zip(names, own) if name and name != known}
    values, inside = {token.value for token in tokens}, {token.value for token in body}
    if not changed:
        return tokens
    # A member of the class template hides a parameter with its name ([temp.local]/8), and `a.T` names a member.
    if not all(changed.values()) or values & set(changed.values()) or inside & set(changed) or any(
            [token.value in changed and (before.value in (".", "->", "::") or first.value == before.value == ":")
             for first, before, token in zip(tokens, tokens[1:], tokens[2:])]):
        return None
    renamed = []
    for token in tokens:
        if token.kind == "ID" and token.value in changed:
            token = copy(token)
            token.value = changed[token.value]
        renamed.append(token)
    return tuple(renamed)


def _numbered(tokens, names, pattern):
    """The tokens of a member template with the parameters of the class template by number, or None.

    The template's own parameters can have names that the class template uses for its parameters.
    """
    own = [parameter.name for parameter in pattern.body_parameters]
    if pattern.variadic or tokens[0].value != "template":
        return None
    end = header_end(tokens, 1)[0]
    inner = {token.value for token, after in zip(tokens[2:end], tokens[3:end]) if token.kind == "ID"
             and after.value in (",", ">", "=")}
    numbers = {name: PARAMETER + str(index) for index, name in enumerate(names) if name and name not in inner}
    if {token.value for token in tokens} & set(own) - inner - set(numbers):
        return None  # It names something outside the class, which the parameter would hide here.
    numbers.update({name: PARAMETER + name for name in inner & set(own)})
    numbered = list(tokens)
    for index, token in enumerate(tokens):
        if token.value in numbers and token.kind == "ID" and tokens[index - 1].value not in (".", "->", ":", "::"):
            numbered[index] = copy(token)
            numbered[index].value = numbers[token.value]
    return tuple(numbered)


def _number_parameters(instantiation, outside, owner):
    """Give the template parameters of the specialization the names of _numbered()."""
    if any([name in owner.definition.scope.names for name in outside.hidden]):  # [temp.local]/8
        raise CppDiagnostic("cpp.unsupported.class-templates",
                            "a member template whose definition gives a parameter of its class the name of a member "
                            "is not implemented", outside.member.coord)
    scope = instantiation.scope
    for names in (scope.names, getattr(scope, "own_names", None)):
        if names is not None:
            for index, parameter in enumerate(instantiation.pattern.body_parameters):
                if parameter.name in names:
                    names.setdefault(PARAMETER + str(index), names[parameter.name])


def _parse_class(parser, parameters, parent, place, names=None):
    """Keep `class C<...>::member { ... };`. Returns whether it is one. `names` has those of a header with a pack."""
    tokens, start = parser.cursor.tokens, parser.cursor.position
    name, angle, member = place
    end = class_body(tokens, member + 1)
    template, first = _template(parser, parent, start, name)
    if template is None or tokens[end].value != "{":
        return False
    if tokens[member + 1].value not in ("{", ":", "final") or tokens[member + 2].value == ":":
        raise CppDiagnostic("cpp.unsupported.class-templates",
                            "this member of a member class of a class template is not defined here", tokens[member].coord)
    after = header_end(tokens, angle)[0]
    pattern = _pattern(parser, template, parameters, angle, after) if names is None else template.dtype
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
    written = _renamed((*tokens[start:first], tokens[name], *tokens[after:end + 1]),
                       names or [parameter.name for parameter in parameters], pattern, body)
    if written is None:
        raise CppDiagnostic("cpp.unsupported.class-templates",
                            "a member class whose definition renames the parameters of its class template is not "
                            "implemented with these names", tokens[start].coord)
    outside = OutsideClass(written, tokens[member])
    pattern.outside_definitions.append(outside)
    for instantiation in pattern.instantiations:
        outside.announce(parser, instantiation.dtype.definition.scope.names[tokens[member].value].dtype)
    return True


def parse(parser, parameters, parent, names=None):
    """Keep the definition ahead, whose template parameters were read. Returns whether one is.

    `names` has those of a header with a pack, which parse_pack() has compared with that of the class template.
    """
    tokens, start = parser.cursor.tokens, parser.cursor.position
    place = _class_at(tokens, start)
    if place is not None and not names_type(tokens, start):
        return _parse_class(parser, parameters, parent, place, names)
    place = _member_at(tokens, start)
    if place is None:
        return False
    template, first = _template(parser, parent, start, place[0])
    if template is None:
        return False
    name, angle, inner, member = place
    after = header_end(tokens, angle)[0]
    pattern = _pattern(parser, template, parameters, angle, after) if names is None else template.dtype
    if pattern.members is None:
        raise CppDiagnostic("cpp.incomplete-class", "a member of a class template is defined after the class",
                            tokens[name].coord)
    body = pattern.member_tokens if pattern.retained_body is None else pattern.retained_body
    classes = tuple([token.value for token in tokens[inner:member] if token.kind == "ID"])
    if classes:
        if not _class_declared(body, tokens[inner])[0]:
            raise CppDiagnostic("cpp.no-matching-member", "class template '" + pattern.name + "' declares no class '"
                                + classes[0] + "'", tokens[inner].coord)
    elif tokens[member].kind == "ID" and tokens[member].value not in (
            "operator", pattern.name) and all([token.value != tokens[member].value for token in body]):
        raise CppDiagnostic("cpp.no-matching-member", "class template '" + pattern.name + "' has no member '"
                            + tokens[member].value + "'", tokens[member].coord)
    end, data = _end(tokens, member)
    definition = (*tokens[start:first], tokens[name], *tokens[after:end])
    given, hidden = names or [parameter.name for parameter in parameters], ()
    written = _renamed(definition, given, pattern, body)
    if written is None:
        written, hidden = _numbered(definition, given, pattern), tuple(given)
    if written is not None:
        definition, parameters = written, pattern.body_parameters
    elif names is not None:
        raise CppDiagnostic("cpp.unsupported.class-templates",
                            "a definition that renames the parameters of its variadic class template is not implemented "
                            "with these names", tokens[start].coord)
    outside = OutsideDefinition(parameters, definition,
                                classes, tokens[member], data)
    if written is not None:
        outside.hidden = hidden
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
    lookup = Scope(scope)
    lookup.deferred_member_access = []  # [class.access]/6: the member that is defined can name them.
    template = lookup.resolve_name(QualifiedName(path, False, tokens[first].coord))
    if template is None or template.kind != "class-template":
        return None, first
    for access in lookup.deferred_member_access:
        template.owner.check_named_member_access(*access)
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


def parse_pack(parser):
    """Keep the definition of a member of a class template with a pack, whose template-head is at the cursor.

    Returns whether it is one.
    """
    from pcc.frontends.cpp.class_templates import unsupported
    tokens, start, scope = parser.cursor.tokens, parser.cursor.position, parser.scope
    after, pack = header_end(tokens, start)
    place = (_member_at(tokens, after) or _class_at(tokens, after)) if pack else None
    if place is None:
        return False
    name, angle = place[:2]
    template, _ = _template(parser, scope, after, name)
    if template is None:
        return False
    header = _header(tokens[start + 1:after - 1])
    names = [parameter[1] for parameter in header]
    written = " , ".join([known + " ..." * parameter[2] for parameter, known in zip(header, names)]).split()
    if not template.dtype.variadic or [
            token.value for token in tokens[angle + 1:header_end(tokens, angle)[0] - 1]] != written:
        unsupported(tokens[name].coord, "a member of a partial specialization with a parameter pack is not implemented here")
    declared = template.dtype.headers[-1]
    declared = _header(declared[2:-1])
    if [parameter[2] for parameter in header] != [parameter[2] for parameter in declared]:
        raise CppDiagnostic("cpp.redeclaration", "class template parameter lists differ", tokens[angle].coord)
    if [parameter[0] for parameter in header] != [parameter[0] for parameter in declared]:
        if any([(first[0] == ("class",)) != (second[0] == ("class",)) for first, second in zip(header, declared)]):
            raise CppDiagnostic("cpp.redeclaration", "class template parameter lists differ", tokens[angle].coord)
        unsupported(tokens[angle].coord, "another spelling of this template parameter's type is not implemented here")
    parser.cursor.position = after
    parse(parser, template.dtype.body_parameters, scope, names)
    return True


def _header(tokens):
    """Each parameter between the `<` and `>` of a template-head: its kind or type, its name, and whether it is a pack."""
    clauses, depth = [[]], 0
    for token in tokens:
        if token.value == "," and not depth:
            clauses.append([])
            continue
        depth += {"(": 1, "[": 1, "{": 1, "<": 1, ")": -1, "]": -1, "}": -1, ">": -1, ">>": -2}.get(token.value, 0)
        clauses[-1].append(token)
    found = []
    for clause in clauses:
        values = [token.value for token in clause]
        clause = clause[:values.index("=")] if "=" in values else clause
        pack = any([token.value == "..." for token in clause])
        clause = [token for token in clause if token.value != "..."]
        # The last name is the parameter's if something stands before it: `class`, `int` or `size_t`.
        named = len(clause) > 1 and clause[-1].kind == "ID" and clause[-2].value not in ("::", ":", "typename") or (
            len(clause) == 2 and clause[-1].kind == "ID")
        kind = [token.value for token in (clause[:-1] if named else clause)]
        found.append((("class",) if kind == ["typename"] else tuple(kind), clause[-1].value if named else "", pack))
    return found


def function_ahead(parser):
    """Whether `R C<arguments>::member(` starts here, without a template header."""
    tokens = parser.cursor.tokens
    place = _member_at(tokens, parser.cursor.position)
    return place is not None and tokens[parser.cursor.position].value != "template" and (
        not _end(tokens, place[3])[1])


def define_function(parser, explicit=False):
    """A member of one specialization ([temp.expl.spec]/5,14), an ordinary definition.

    `template <>` precedes it exactly if the class is an implicit
    instantiation, whose member it then replaces.
    """
    from pcc.frontends.cpp.classes import require_complete
    from pcc.frontends.cpp.class_templates import specialize
    from pcc.frontends.cpp.inheritance import unchecked_access
    tokens, start, scope = parser.cursor.tokens, parser.cursor.position, parser.scope
    name, angle, inner, member = _member_at(tokens, start)
    template, first = _template(parser, scope, start, name)
    if template is None:
        raise CppDiagnostic("cpp.unsupported.template-id-declarators",
                            "this declaration of a member of a specialization is not implemented", tokens[name].coord)
    parser.cursor.position = angle
    with unchecked_access(parser) if explicit else nullcontext():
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
        only_declared = tokens[end - 1].value == ";" and not data
        if data and tokens[end - 1].value == ";" and not any([token.value == "=" for token in tokens[member:end]]):
            raise CppDiagnostic("cpp.unsupported.explicit-specialization",
                                "the declaration of an explicitly specialized member is not implemented",
                                tokens[member].coord)
        if inner != member:
            raise CppDiagnostic("cpp.unsupported.explicit-specialization",
                                "an explicit specialization of a member class's member is not implemented",
                                tokens[member].coord)
        special = tokens[member].value in (tokens[name].value, "~", "operator")
        symbol = None if special else dtype.definition.scope.names.get(tokens[member].value)
        if not special and (symbol is None or symbol.kind not in ("function", "value")):
            raise CppDiagnostic("cpp.unsupported.explicit-specialization",
                                "an explicit specialization of this member is not implemented", tokens[member].coord)
        if special or symbol.kind == "function":  # The parameters tell which overload it is.
            replaced = []

            def replace(selected):
                if not selected.explicitly_specialized:
                    _replace(selected, instantiation, tokens[member])
                replaced.append(selected)

            instantiation.specializing = replace
            if only_declared:
                from pcc.frontends.cpp.parser import CppToken
                last = tokens[end - 1]
                body = (CppToken("{", "{", last.coord), CppToken("}", "}", last.coord))
                try:
                    _read(parser, instantiation, (*tokens[start:first], tokens[name], *tokens[after:end - 1], *body),
                          declared=DeclaredSpecialization(declaration_serial()))
                finally:
                    instantiation.specializing = None
                for symbol in replaced:
                    symbol.defined = False
                return None
        else:
            _replace(symbol, instantiation, tokens[member])
    try:
        return _read(parser, instantiation, (*tokens[start:first], tokens[name], *tokens[after:end]))
    finally:
        instantiation.specializing = None


def _replace(symbol, instantiation, name):
    """Take the member's definition by the class template away from the specialization."""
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


def _owner(instantiation, outside):
    """The class of the specialization that declares the member, or None if it is not complete yet."""
    from pcc.frontends.cpp.classes import is_class_type
    owner = instantiation.dtype
    for name in outside.classes:
        symbol = owner.definition.scope.names.get(name)
        if symbol is None or symbol.kind != "type" or not is_class_type(symbol.dtype):
            raise CppDiagnostic("cpp.no-matching-member", "class '" + owner.name + "' declares no class '" + name + "'",
                                outside.member.coord)
        owner = unqualified(symbol.dtype)
        if not owner.complete:
            return None
    return owner


def define(parser, instantiation, outside):
    owner = _owner(instantiation, outside)
    if owner is None:
        return  # The definition of the member class comes back to this one.
    if outside.hidden:
        _number_parameters(instantiation, outside, owner)
    symbol = owner.definition.scope.names.get(outside.member.value)
    if symbol is not None and symbol.kind == "value" and symbol.explicitly_specialized:
        return
    # `T C<U>::m(3);` initializes an object if the class declares m as one.
    if not outside.data and not getattr(symbol, "static_data_member", False):
        from pcc.frontends.cpp.pending_signatures import AwaitedClass
        try:
            _read(parser, instantiation, outside.tokens, outside)
        except AwaitedClass as error:
            error.awaited.awaiting_outside.append((instantiation, outside))
        except SpecializedMember:
            pass  # [temp.expl.spec]/14: the explicit specialization has its own definition.
        return
    if symbol is None or not getattr(symbol, "static_data_member", False):
        raise CppDiagnostic("cpp.no-matching-member", "definition does not match a declared static data member",
                            outside.member.coord)
    if symbol.template_definition is not None or symbol.defined:
        raise CppDiagnostic("cpp.redefinition", "static data member has more than one definition", outside.member.coord)
    symbol.template_definition = lambda: _define_object(parser, symbol, instantiation, outside)
    if symbol.used_before_definition:
        symbol.template_definition()


def _read(parser, instantiation, tokens, outside=None, declared=None):
    from pcc.frontends.cpp.inline_methods import parse_special_definition
    from pcc.frontends.cpp.pending_signatures import AwaitedClass
    from pcc.frontends.cpp.retained_class_templates import enter, leave
    if outside is not None:
        tokens = _written(parser, instantiation, outside, "member")
    saved = enter(parser, tokens, instantiation.declaration_scope, instantiation.scope,
                  declaration_serial() if outside is None else outside.serial)
    parser.outside_member, parser.kept_definition = instantiation, outside or declared
    try:
        with nullcontext() if outside is None else outside.names(instantiation):
            if parser._peek().value == "template":
                if outside is not None and outside.renames(instantiation):
                    raise CppDiagnostic("cpp.unsupported.class-templates",
                                        "a member template whose definition renames the parameters of its class is not "
                                        "implemented", parser._peek().coord)
                parser._template()
                return None
            special, declaration = parse_special_definition(parser)
            return declaration if special else parser._function()
    except AwaitedClass:
        raise
    except CppDiagnostic as error:
        if outside is not None and isinstance(error, SpecializedMember):
            raise
        raise CppDiagnostic(error.code, error.message + " (while instantiating class " + instantiation.pattern.name
                            + ")", error.coord)
    finally:
        leave(parser, saved)


def _define_object(parser, symbol, instantiation, outside):
    """[temp.inst]/3: a use instantiates the initializer. Each unit that has one can define the object."""
    from pcc.frontends.cpp.static_data_members import has_inline_definitions
    from pcc.frontends.cpp.thread_objects import instantiated
    symbol.used_before_definition = False
    if symbol.defined:
        return
    dynamic, started = len(parser.dynamic_initializers), len(parser.thread_initializers)
    declaration = _read(parser, instantiation, outside.tokens, outside)
    if symbol.thread_local:
        instantiated(parser, symbol, started)
    statements = parser.dynamic_initializers[dynamic:]
    del parser.dynamic_initializers[dynamic:]
    if statements:
        # [basic.start.dynamic]/1: no order. The use here can stand in the middle of another initializer.
        from pcc.frontends.cpp.local_static_objects import shared_once
        from pcc.frontends.cpp.objects import mutable
        coord = outside.member.coord
        declaration.type = parser._scalar_type(symbol.c_name, mutable(symbol.dtype), coord)
        if declaration.init is None:
            declaration.init = c_ast.InitList([], coord)
        parser.unordered_initializers += (
            statements if symbol.internal_linkage else [shared_once(parser, symbol, statements, coord)])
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
    if isinstance(outside, DeclaredSpecialization):
        return
    symbol = pending.symbol
    previous = symbol.class_template_instance
    if previous is not None and not isinstance(previous, UndefinedMember):
        raise CppDiagnostic("cpp.redefinition", "member function already defined", pending.coord)
    own_definition(symbol)
    member = DeferredMember(instantiation, symbol.class_owner.definition, pending, outside)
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
