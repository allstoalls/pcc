"""Class templates whose members are bound for each specialization.

N4659 [temp.class], [temp.inst]/1-2, [temp.class.spec], [temp.expl.spec]. This
lane keeps the tokens of the class body. Completing a specialization parses
them as an ordinary class whose template parameters are declared as the
argument types and constants.

The typed Pattern lane of class_templates.py also binds the members of a
primary template once, at its definition, where it has rules for them. That
finds errors that depend on no parameter ([temp.res]/8) and gives constant
evaluation and deduction the types of the members. A form without rules there
is kept as tokens only, so an error in it shows in its first specialization.

[temp.inst]/2: completing a class instantiates its member declarations. A
member function body is bound when a use requests it.

Deferred binding must not change what a name means ([temp.nondep]/1), so
ordinary lookup in namespaces sees only the declarations that precede the
template's definition (Scope.definition_horizon). A member that nothing uses is
not checked. [temp.res]/8 requires no diagnostic for it. An explicit
specialization is not a template: its class and bodies are bound where it is
defined.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.deduced_results import bind_member
from pcc.frontends.cpp.declarators import groups_function
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.types import unqualified


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.class-templates", message, coord)


def _member_starts(tokens, index):
    """Each index at which a member declaration of the class body at `index` starts."""
    depth, nested, start = 0, 0, False
    starts = []
    while tokens[index].kind != "EOF":
        value = tokens[index].value
        if start and depth == 1 and not nested and value not in (
                ";", "}", "public", "protected", "private") and not (
                    value == ":" and tokens[index - 1].value in ("public", "protected", "private")):
            starts.append(index)
            start = False
        if value in ("(", "["):
            nested += 1
        elif value in (")", "]"):
            nested -= 1
        elif value == "{":
            depth += 1
            start = depth == 1
        elif value == "}":
            depth -= 1
            if not depth:
                break
            start = depth == 1
        elif depth == 1 and not nested and (
                value == ";" or value == ":" and tokens[index - 1].value in ("public", "protected", "private")):
            start = True
        index += 1
    return starts


def _balanced_end(tokens, index):
    """The token after the `}` that closes the `{` at `index`."""
    depth = 0
    while tokens[index].kind != "EOF":
        depth += {"{": 1, "}": -1}.get(tokens[index].value, 0)
        index += 1
        if not depth:
            break
    return index


def _operator_ahead(tokens, index, owner):
    """Whether the member at `index` declares an operator that this lane owns."""
    start = index
    while tokens[index].value not in (";", "{", "(", "=") and tokens[index].kind != "EOF":
        if tokens[index].value == "operator":
            if tokens[index + 1].value == "=":
                # Retain an in-class definition returning the injected
                # class by reference. The declaration-only copy owner must
                # continue to handle private, deliberately undefined copies.
                if index < start + 2 or tokens[index - 2].value != owner or tokens[index - 1].value != "&":
                    return False
                clause = _parameters_ahead(tokens, index + 2)
                return (clause is not None and tokens[clause[1]].value == ")"
                        and tokens[clause[1] + 1].value == "{")
            return tokens[index + 1].value not in ("[", "=", "new", "delete")
        index += 1
    return False


def _ref_qualified_ahead(tokens, index):
    """Whether the member function at `index` has a ref-qualifier."""
    clause = _parameters_ahead(tokens, index)
    if clause is None:
        return False
    after = clause[1] + 1
    while tokens[after].value in ("const", "volatile"):
        after += 1
    return tokens[after].value in ("&", "&&")


def _class_result_ahead(parser, tokens, index):
    """Whether the member at `index` is defined here and returns a class that is not trivially copied."""
    from pcc.frontends.cpp.class_values import trivially_copied
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.retained_templates import class_result_ahead
    clause = _parameters_ahead(tokens, index)
    if clause is None:
        return False
    end = clause[1] + 1
    while tokens[end].value in ("const", "noexcept"):
        end += 1
    if tokens[end].value != "{":
        return False
    while tokens[index].value in ("static", "inline", "const"):
        index += 1
    if tokens[index + 1].value == "<":
        return _class_template_member(parser, tokens, index, ("(",))
    if tokens[index].kind != "ID" or not class_result_ahead(parser, index):
        return False
    symbol = parser.scope.lookup(tokens[index].value)
    return symbol is None or symbol.kind != "type" or not is_class_type(symbol.dtype) or not trivially_copied(symbol.dtype)


def _class_template_member(parser, tokens, index, ends=(";", ",", "[", "=", "{")):
    """Whether the member at `index` is declared with a class template-id, not a name in it."""
    while tokens[index].value in ("const", "mutable"):
        index += 1
    if tokens[index].kind != "ID" or tokens[index + 1].value != "<":
        return False
    symbol = parser.scope.lookup(tokens[index].value)
    if symbol is None or symbol.kind != "class-template":
        return False
    depth, index = 0, index + 1
    while tokens[index].kind != "EOF":
        depth += {"<": 1, ">": -1, ">>": -2}.get(tokens[index].value, 0)
        index += 1
        if depth <= 0:
            break
    while tokens[index].kind == "ID":
        index += 1
    return tokens[index].value in ends


def _parameters_ahead(tokens, index):
    """The first parameter clause of the member declaration at `index`, as a slice, or None."""
    while tokens[index].value not in ("(", ";", "{", "=") and tokens[index].kind != "EOF":
        index += 1
    if tokens[index].value != "(":
        return None
    start, depth = index + 1, 0
    while tokens[index].kind != "EOF":
        depth += {"(": 1, ")": -1}.get(tokens[index].value, 0)
        if not depth:
            break
        index += 1
    return start, index


def _reference_parameter_ahead(tokens, index, name):
    """Whether the member at `index` takes a reference other than that of a copy declaration."""
    clause = _parameters_ahead(tokens, index)
    if clause is None:
        return False
    start, end = clause
    parameters = [token.value for token in tokens[start:end]]
    if not any(value in ("&", "&&") for value in parameters):
        return False
    if tokens[start - 2].value not in (name, "="):
        return True
    while parameters and parameters[0] == "const":
        parameters = parameters[1:]
    return parameters[:2] != [name, "&"] or "," in parameters or tokens[end + 1].value != ";"


def _deleted_ahead(tokens, index, defaulted=False):
    clause = _parameters_ahead(tokens, index)
    if clause is None:
        return False
    index = clause[1]
    while tokens[index].value not in (";", "{", "=") and tokens[index].kind != "EOF":
        index += 1
    return tokens[index].value == "=" and tokens[index + 1].value == ("default" if defaulted else "delete")


def _exception_specification_ahead(tokens, index, name):
    """Whether the member at `index` has one that no typed Pattern has.

    A constructor and a destructor can have one there that does not depend on a parameter.
    """
    clause = _parameters_ahead(tokens, index)
    if clause is None:
        return False
    special, index = tokens[clause[0] - 2].value == name, clause[1]
    while tokens[index].value not in (";", "{", "=", ":") and tokens[index].kind != "EOF":
        if tokens[index].value == "noexcept" and (not special or tokens[index + 1].value == "("
                                                  and tokens[index + 3].value != ")"):
            return True
        index += 1
    return False


def _defaulted_destructor_ahead(tokens, index):
    while tokens[index].value in ("virtual", "inline"):
        index += 1
    return tokens[index].value == "~" and _deleted_ahead(tokens, index, defaulted=True)


def _grouped_function_ahead(tokens, index):
    """Whether the member at `index` is a function with a declarator such as `(*name(A))(B)`."""
    while tokens[index].value not in ("(", ";", "{", "=", "[", ":") and tokens[index].kind != "EOF":
        index += 1
    return tokens[index].value == "(" and groups_function(tokens, index)


def _function_ahead(tokens, index):
    """Whether the member declaration at `index` declares a function."""
    while tokens[index].value not in ("(", "=", "{", ";"):
        index += 1
    return tokens[index].value == "("


def _alias_needs_binding(tokens, index, partial):
    """Whether the member alias at `index` names a type that has no typed Pattern."""
    while tokens[index].value != ";" and tokens[index].kind != "EOF":
        if tokens[index].value in ("&", "&&", "*", "__underlying_type") or partial and tokens[index].value == "typename":
            return True
        index += 1
    return False


def _handles_exceptions(tokens, index):
    """Whether `try` or a throw-expression is at `index`, not the specification `throw()`."""
    value = tokens[index].value
    return value == "try" or value == "throw" and [token.value for token in tokens[index + 1:index + 3]] != ["(", ")"]


def belongs(parser, pattern, partial):
    """Whether the definition ahead, at its base clause or body, is of this lane."""
    from pcc.frontends.cpp.function_arguments import lane_parameter
    if any(map(lane_parameter, pattern.parameters)):
        return True
    tokens, index = parser.cursor.tokens, parser.cursor.position
    names = {parameter.name for parameter in pattern.parameters if parameter.name}
    from pcc.frontends.cpp.parameter_packs import class_body
    body = class_body(tokens, index)
    if tokens[body].value != "{":
        return False
    if any(token.value in names for token in tokens[index:body]):
        return True
    index = body
    from pcc.frontends.cpp.template_defaults import named_symbol
    end = index
    while end < len(tokens) and tokens[end].value != ";":
        if tokens[end].value == "{":
            end = _balanced_end(tokens, end)
            continue
        end += 1
    for at in range(index, end - 1):
        named = named_symbol(parser, at) if tokens[at + 1].value == "<" else None
        if named is not None and named.kind in ("alias-template", "variable-template"):
            return True
    from pcc.frontends.cpp.retained_types import ahead as expression_argument_ahead
    if any(tokens[at + 1].value == "<" and tokens[at].kind == "ID" and tokens[at - 1].value not in (":", "::")
           and expression_argument_ahead(parser, at, pattern.parameters) for at in range(index, end - 1)):
        return True
    from pcc.frontends.cpp.condition_declarations import ahead as condition_declaration_ahead
    if any(tokens[at].value == "[" and tokens[at - 1].value != "operator" and [token.value for token in tokens[at + 1:at + 3]] == ["]", ";"]  # a flexible array
           or tokens[at].value == "friend" or _handles_exceptions(tokens, at) or condition_declaration_ahead(tokens, at)
           for at in range(index, end - 1)):
        return True
    for start in _member_starts(tokens, index):
        value, following = tokens[start].value, tokens[start + 1].value
        if (value in ("typedef", "template", "explicit", "static_assert", "[", "alignas")
                or value == "constexpr" and following != "static"):
            return True
        if "constexpr" in (value, following) and _function_ahead(tokens, start):
            return True
        if value == "using" and _alias_needs_binding(tokens, start, partial):
            return True
        if _ref_qualified_ahead(tokens, start) or _operator_ahead(tokens, start, pattern.name) or _class_template_member(parser, tokens, start):
            return True
        if _class_result_ahead(parser, tokens, start) or _grouped_function_ahead(tokens, start):
            return True
        if _exception_specification_ahead(tokens, start, pattern.name):
            return True
        if (_deleted_ahead(tokens, start) or _defaulted_destructor_ahead(tokens, start)
                or _reference_parameter_ahead(tokens, start, pattern.name)):
            return True
        if partial and value not in ("using", "enum"):
            return True
    return False


def retain(parser, pattern, primary):
    """Keep the definition ahead. `primary` names the template if `pattern` specializes it."""
    from pcc.frontends.cpp.inline_constructors import collect_body
    from pcc.frontends.cpp.parameter_packs import class_body
    start = parser.cursor.position
    parser.cursor.position = class_body(parser.cursor.tokens, start)
    collect_body(parser)
    pattern.retained_body = tuple(parser.cursor.tokens[start:parser.cursor.position])
    from pcc.frontends.cpp.class_templates import definition_serial
    pattern.definition_serial = definition_serial(primary.dtype)
    pattern.members = ()
    parser._expect(";")
    if pattern is primary.dtype:
        return
    from pcc.frontends.cpp.class_template_partials import declared
    declared(parser, primary, pattern, pattern.coord)
    if pattern.full_specialization:
        from pcc.frontends.cpp.class_templates import specialization
        dtype = specialization(parser, primary, pattern.partial_arguments, pattern.coord)
        dtype.complete_layout(pattern.coord)
        dtype.instantiation.request_all(parser)


def _constant_redeclaration_ahead(parser):
    """The `<`, the last `::` and the `;` of `constexpr T C<...>::m;` here, or None."""
    tokens, index = parser.cursor.tokens, parser.cursor.position
    if tokens[index].value != "constexpr":
        return None
    end = index
    while tokens[end].value not in (";", "(", "{", "=") and tokens[end].kind != "EOF":
        end += 1
    separator = end - 2 if tokens[end - 2].value == "::" else end - 3
    if tokens[end].value != ";" or separator <= index or tokens[separator].value not in ("::", ":") or tokens[
            separator - 1].value != ">":
        return None
    depth, start = 0, separator - 1
    while start > index:
        depth += {">": 1, "<": -1}.get(tokens[start].value, 0)
        if not depth:
            break
        start -= 1
    return start, separator, end


def _same_constant(definition, member, dtype):
    from pcc.frontends.cpp.templates import same_type
    from pcc.frontends.cpp.types import qualify_const
    symbol = definition.scope.names.get(member.value)
    if symbol is None or not getattr(symbol, "constexpr_member", False):
        raise CppDiagnostic("cpp.no-matching-member", "this declaration requires a constexpr static data member",
                            member.coord)
    if not same_type(qualify_const(dtype), symbol.dtype):
        raise CppDiagnostic("cpp.conflicting-object-type", "static data member declaration has a different type",
                            member.coord)


def redeclare_constant(parser, parameters, parent):
    """`template <...> constexpr T C<...>::m;`, if it is ahead: no new definition.

    [depr.static_constexpr]. The type must be that of the member. It is bound
    and compared for each specialization, as the member is.
    """
    found = _constant_redeclaration_ahead(parser)
    if found is None:
        return False
    start, separator, end = found
    tokens, index = parser.cursor.tokens, parser.cursor.position
    template, member = parser.scope.lookup(tokens[start - 1].value), tokens[end - 1]
    arguments = [token.value for token in tokens[start + 1:separator - 1]]
    if (template is None or template.kind != "class-template" or template.owner is not parent
            or template.dtype.retained_body is None):
        unsupported(tokens[start - 1].coord, "this declaration of a class template's static member is not implemented")
    pattern = template.dtype
    if (arguments != ",".join(parameter.name for parameter in parameters).replace(",", " , ").split()
            or len(parameters) != len(pattern.parameters)):
        unsupported(tokens[start].coord, "a member of a partial specialization is not implemented here")
    body = [token.value for token in pattern.retained_body]
    if not any(body[at] == member.value and body[at + 1] in ("=", "{") for at in range(len(body) - 1)):
        raise CppDiagnostic("cpp.no-member", "class template '" + pattern.name + "' has no constexpr data member '"
                            + member.value + "'", member.coord)
    pattern.constant_redeclarations.append((parameters, tuple(tokens[index + 1:start - 1]), member))
    parser.cursor.position = end + 1
    return True


def _check_redeclarations(parser, pattern, arguments, definition):
    for parameters, tokens, member in pattern.constant_redeclarations:
        scope = parameter_scope(pattern.scope, parameters, arguments)
        saved = enter(parser, tokens, scope, scope, pattern.definition_serial)
        try:
            dtype = parser._abstract_pointer_type(parser._type(check_lowering=False))
            if parser._peek().kind != "EOF":
                unsupported(member.coord, "this declarator of a static data member is not implemented")
        finally:
            leave(parser, saved)
        _same_constant(definition, member, dtype)


class Instantiation:
    """The bindings that one specialization's members are bound with."""

    def __init__(self, dtype, pattern, arguments, scope, declaration_scope):
        self.dtype, self.pattern, self.arguments = dtype, pattern, arguments
        # The scope of the template parameters, and that which the class is declared in.
        self.scope, self.declaration_scope = scope, declaration_scope
        self.members = []
        self.specializing = None  # Takes the member that an explicit specialization defines.

    def defer(self, parser, definition):
        """Give each in-class body to the request that first uses it."""
        for pending in definition.inline_constructors + definition.inline_methods:
            if pending.symbol.class_template_instance is None:
                self.add(parser, definition, pending)
        if not self.pattern.full_specialization:
            from pcc.frontends.cpp.outside_members import await_definitions
            await_definitions(definition)

    def add(self, parser, definition, pending):
        member = DeferredMember(self, definition, pending)
        pending.symbol.class_template_instance = member
        bind_member(parser, member)
        self.members.append(member)

    def request_all(self, parser):
        """Bind all members, which checks them. A unit emits those that it uses."""
        for member in self.members:
            member.request(parser, member.pending.coord)

    def instantiate_explicitly(self, parser):
        """[temp.explicit]/10: emit the members that are defined here, also those of the member classes."""
        from pcc.frontends.cpp.classes import complete_if_defined
        for symbol in tuple(self.dtype.definition.scope.names.values()):
            if getattr(unqualified(symbol.dtype), "enclosing_class", None) is self.dtype:
                complete_if_defined(symbol.dtype, symbol.coord)
        self.request_all(parser)
        parser.explicit_instantiations.update(member.pending.symbol for member in self.members)
        self._define_static_members(self.dtype)

    def _define_static_members(self, dtype):
        from pcc.frontends.cpp.classes import is_class_type, require_complete
        for symbol in tuple(dtype.definition.scope.names.values()):
            member = unqualified(symbol.dtype)
            symbol.bind_constant()
            if symbol.kind == "value" and symbol.template_definition is not None:
                symbol.template_definition()
            elif (symbol.kind == "type" and is_class_type(member) and getattr(member, "enclosing_class", None) is dtype
                    and member.instantiation.scope is self.scope):
                if member.definition is not None or getattr(member, "layout_state", None) is not None:
                    require_complete(member, member.coord)
                    self._define_static_members(member)


class DeferredMember:
    """One member body of a specialization, bound on request. `outside` is its definition after the class."""

    def __init__(self, instantiation, definition, pending, outside=None):
        self.instantiation, self.definition, self.pending = instantiation, definition, pending
        self.outside = outside
        self.bound, self.requested = None, False

    def request(self, parser, coord):
        symbol, self.requested = self.pending.symbol, True
        parser.instance_registry.request((symbol, ()), symbol, self)

    def bind(self, parser):
        if self.bound is None and self.outside is None:
            from pcc.frontends.cpp.outside_members import own_names
            with own_names(self.instantiation.scope):
                self.bound = self._bind(parser, self.instantiation.pattern.definition_serial)
        elif self.bound is None:
            with self.outside.names(self.instantiation):
                self.bound = self._bind(parser, self.outside.serial)
        return self.bound

    def _bind(self, parser, serial):
        from pcc.frontends.cpp.inline_constructors import DeferredConstructor, project_definition
        pending = self.pending
        saved = enter(parser, pending.tokens, pending.parameter_scope, self.instantiation.scope, serial)
        try:
            if isinstance(pending, DeferredConstructor):
                from pcc.frontends.cpp.constructors import bind_constructor_body
                pending.function = bind_constructor_body(
                    parser, self.definition, pending.symbol, pending.parameter_scope,
                    pending.declaration, pending.this, pending.coord)
            elif getattr(pending.symbol, "destructor", False):
                from pcc.frontends.cpp.destructors import bind_destructor_body
                pending.function = bind_destructor_body(
                    parser, self.definition, pending.symbol, pending.parameter_scope,
                    pending.declaration, pending.this, pending.coord)
            else:
                pending.function = parser._bind_function_body(
                    pending.symbol, pending.result_type, pending.parameter_scope, pending.parameter_symbols,
                    pending.declaration, pending.this, self.definition, pending.coord)
            if parser._peek().kind != "EOF":
                raise CppDiagnostic("cpp.unsupported.syntax", "unexpected in-class definition tail",
                                    parser._peek().coord)
            pending.symbol.defined = True
            return project_definition(parser, pending)
        except CppDiagnostic as error:
            raise CppDiagnostic(error.code, error.message + " (while instantiating " + pending.symbol.c_name + ")",
                                error.coord)
        finally:
            leave(parser, saved)


# Parser state that belongs to the declaration being parsed, and its value
# where a separately bound definition starts. Lists are created afresh.
_CONTEXT = (
    ("language_linkage", None), ("loop_depth", 0), ("parsing_template", False), ("pack_variant", None),
    ("partial_variant", None),
    ("instantiating_template", False), ("template_function", None), ("default_argument_binding", None),
    ("member_function", None), ("this_symbol", None), ("return_type", None), ("current_function", None),
    ("temporary_storage", None), ("unevaluated_depth", 0), ("placeholder_depth", 0),
    ("function_jumps", None), ("constexpr_if_depth", 0),
    ("class_result_projection", None), ("class_result_constructed_returns", None),
    ("class_result_object", None), ("full_expression", None),
    ("class_template_method", None),
    ("class_template_instance", None), ("template_specialization", None), ("member_template_instance", None),
    ("class_template_member_declaration", False), ("dependent_member_types", False),
    ("class_template_member_alias", False), ("class_template_default_pattern", False),
    ("function_template_type_patterns", False), ("class_template_signature", False), ("signature_parameters", None),
    ("retained_signature", False), ("encoding_signature", False), ("alias_template_ids", None),
    ("free_scalar_reference_parameters", False), ("class_array_alias", False),
    ("default_initializer_receivers", None), ("default_initializer_requests", None),
    ("outside_member", None), ("kept_definition", None), ("last_class_definition", None), ("constant_skipped", 0), ("constant_manifest", 0),
)


def enter(parser, tokens, scope, parameters, serial):
    """Start to bind a retained definition; returns what leave() restores."""
    from pcc.frontends.cpp.lifetimes import AutomaticLifetimes
    from pcc.frontends.cpp.parser import CppToken, TokenCursor
    saved = [(name, getattr(parser, name, initial)) for name, initial in _CONTEXT]
    for name in ("cursor", "scope", "lifetimes", "switch_contexts", "introduced_classes", "retained_parameters"):
        saved.append((name, getattr(parser, name)))
    for name, initial in _CONTEXT:
        setattr(parser, name, initial)
    root = scope.global_scope()
    saved.append((root, root.definition_horizon))
    root.definition_horizon = serial
    parser.cursor = TokenCursor(tuple(tokens) + (CppToken("EOF", "", tokens[-1].coord),))
    parser.scope, parser.lifetimes = scope, AutomaticLifetimes()
    parser.switch_contexts, parser.introduced_classes = [], []
    parser.retained_parameters = parameters
    return saved


def leave(parser, saved):
    root, horizon = saved[-1]
    root.definition_horizon = horizon
    parser.class_template_declarations.extend(parser.introduced_classes)
    for name, value in saved[:-1]:
        setattr(parser, name, value)


def parameter_scope(parent, parameters, arguments):
    """The template parameters as declarations of their arguments."""
    scope = Scope(parent)
    for parameter, argument in zip(parameters, arguments):
        if not parameter.name:
            continue
        declare_argument(scope, parameter.name, argument, parameter.coord, parameter)
    return scope


def declare_argument(scope, name, argument, coord, parameter=None):
    from pcc.frontends.cpp.constants import known
    from pcc.frontends.cpp.templates import (
        FunctionArgument, IntegralArgument, TemplateName, TemplateParameter, TypeParameter, ValueParameter,
    )
    if isinstance(argument, (TemplateName, TemplateParameter)):
        from pcc.frontends.cpp.template_template_parameters import declare_name
        declare_name(scope, name, argument, parameter)
        return
    if isinstance(argument, IntegralArgument):
        symbol = Symbol(name, "template-constant", coord, dtype=argument.dtype)
        symbol.constant_fact = known(argument.dtype, argument.value, coord)
    elif isinstance(argument, FunctionArgument):
        symbol = Symbol(name, "template-function", coord, dtype=argument.dtype)
        symbol.function_argument = argument
    elif isinstance(argument, ValueParameter):
        symbol = Symbol(name, "template-value", coord, dtype=argument.dtype)
        symbol.template_parameter = argument
    elif getattr(argument, "cpp_retained_argument", False):
        symbol = Symbol(name, "retained-argument", coord, dtype=argument)
        symbol.retained_argument = argument
    else:
        # An alias template in a function template's signature can have dependent arguments.
        symbol = Symbol(name, "template-type" if isinstance(argument, TypeParameter) else "type", coord, dtype=argument)
    symbol.names_argument = symbol.stands_for_parameter = True
    scope.declare(symbol)


def names_argument(parser, index, ends):
    """Whether a type in the tokens from `index` to one of `ends` is dependent ([temp.dep.type]/9).

    It names a template parameter, a member type declared with one, or a
    member class of the template.
    """
    if parser.retained_parameters is None:
        return False
    from pcc.frontends.cpp.template_template_parameters import names_parameter
    tokens, start = parser.cursor.tokens, index
    while tokens[index].kind != "EOF" and tokens[index].value not in ends:
        token = tokens[index]
        if token.kind == "ID" and (index == start or tokens[index - 1].value not in (":", "::", ".", "->")):
            symbol = parser.scope.lookup(token.value)
            if (getattr(symbol, "names_argument", False) or _member_class(parser, symbol)
                    or names_parameter(parser, token) is not None):
                return True
        index += 1
    return False


def _member_class(parser, symbol):
    scope = symbol.owner if getattr(symbol, "class_declaration", False) else None
    while scope is not None:
        if scope is parser.retained_parameters:
            return True
        scope = scope.parent
    return False


def _alignment(parser, pattern, scope, parameters):
    """[dcl.align], for each specialization."""
    from pcc.frontends.cpp.classes import requested_alignment
    saved = enter(parser, pattern.alignment, scope, parameters, pattern.definition_serial)
    try:
        return requested_alignment(parser, "class")
    finally:
        leave(parser, saved)


def instantiate(parser, dtype, pattern, arguments, coord):
    """Complete the specialization `dtype` from the tokens of its definition."""
    from pcc.frontends.cpp.classes import _parse_class_definition, project_class_declarations
    from pcc.frontends.cpp.parser import CppToken
    from pcc.frontends.cpp.variadic_templates import bind_pack
    parameters = parameter_scope(pattern.scope, pattern.body_parameters, arguments)
    scope = Scope(parameters)
    # [temp.local]/1: the injected-class-name, which also names the template.
    injected = scope.declare(Symbol(pattern.name, "type", pattern.coord, dtype=dtype))
    injected.class_declaration = True
    injected.injected_template = dtype.template_origin
    dtype.declaration_symbol = injected
    dtype.instantiation = Instantiation(dtype, pattern, arguments, parameters, scope)
    parser.retained_class_records = True
    if pattern.alignment:
        dtype.requested_alignment = _alignment(parser, pattern, scope, parameters)
        dtype.gnu_alignment = parser.requested_gnu_alignment
    body = pattern.member_tokens if pattern.retained_body is None else pattern.retained_body
    tokens = bind_pack(parser, parameters, pattern, arguments, body, pattern.definition_serial, "class")
    saved = enter(parser, tokens, scope, parameters, pattern.definition_serial)
    keyword = CppToken(pattern.class_key, pattern.class_key, pattern.coord)
    keyword.pack_limit = pattern.pack_limit
    try:
        declaration = _parse_class_definition(parser, keyword, dtype)
        definition = dtype.definition
        parser.class_template_declarations.extend(project_class_declarations(declaration, definition))
        _check_redeclarations(parser, pattern, arguments, dtype.definition)
    except CppDiagnostic as error:
        raise CppDiagnostic(error.code, error.message + " (while instantiating class " + pattern.name
                            + " requested at " + str(coord) + ")", error.coord)
    finally:
        leave(parser, saved)
    from pcc.frontends.cpp.outside_members import complete
    complete(parser, dtype.instantiation)


def _contained_records(node):
    """The tags of the records that a member declaration holds by value."""
    node = node.type
    while isinstance(node, c_ast.ArrayDecl):
        node = node.type
    if isinstance(node, c_ast.TypeDecl) and isinstance(node.type, (c_ast.Struct, c_ast.Union)):
        return [node.type.name]
    return []


def order_records(declarations, following=()):
    """Place each record definition after those of the records it contains.

    A specialization can contain a class that the source defines later than
    the first declaration that this lane emits for it. `following` stands after
    all records.
    """
    records, others = {}, []
    for item in declarations:
        record = item.type if isinstance(item, c_ast.Decl) else None
        if isinstance(record, (c_ast.Struct, c_ast.Union)) and record.decls and record.name is not None:
            records[record.name] = item
        else:
            others.append(item)
    ordered, placed = [], set()

    def place(tag):
        if tag in placed or tag not in records:
            return
        placed.add(tag)
        for member in records[tag].type.decls:
            for contained in _contained_records(member):
                place(contained)
        ordered.append(records[tag])

    for tag in records:
        place(tag)
    return ordered + list(following) + others
