"""Friend functions.

N4659 [class.friend], [namespace.memdef]/3, [basic.lookup.argdep]/4 and
[temp.friend]. A function that a friend declaration first declares belongs to
the innermost enclosing namespace. The namespace does not show its name before
it declares the function itself, but argument-dependent lookup finds it through
the class.

A declaration in a class is kept as tokens and parsed when the class is
complete, so its signature can pass the class by value. FriendScope is the
scope of such a declaration: names are looked up in the class, and the function
is one of the namespace. The body of a function that the class defines is bound
when the outermost class is complete, after all friends are declared. A specialization of a class template binds it
when an expression uses the function ([temp.inst]/1).

`friend void n::f(X);`, `friend void f<int>(X);` and `friend int Y::f();` name a
declaration that exists already.
"""
from copy import deepcopy

from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.friend_classes import (
    invalid, parse_elaborated, parse_simple, parse_template, unsupported,
)
from pcc.frontends.cpp.parameter_packs import balanced_end, header_end
from pcc.frontends.cpp.retained_class_templates import DeferredMember
from pcc.frontends.cpp.sema import Scope, declaration_serial
from pcc.frontends.cpp.types import unqualified

_OPERANDS = ('decltype', '__attribute__', 'alignas', '__typeof__', '__underlying_type')
_CLASS_KEYS = ('class', 'struct', 'union')


def _friend_at(tokens, index):
    """The `friend` of the member declaration at `index` and the `<` of its template parameters, or None for each."""
    from pcc.frontends.cpp.retained_templates import attribute_end
    header = None
    while True:
        value = tokens[index].value
        if value == 'friend':
            return index, header
        if value == '__attribute__':
            index = attribute_end(tokens, index)
        elif value == 'template' and tokens[index + 1].value == '<' and header is None:
            header = index + 1
            index = header_end(tokens, header)[0]
        elif value in ('(', ';', '{', '}', '=', ',') or tokens[index].kind == 'EOF':
            return None, None
        else:
            index += 1  # `friend` can stand anywhere among the specifiers.


def ahead(parser):
    return _friend_at(parser.cursor.tokens, parser.cursor.position)[0] is not None


def declared(function):
    """The declaration of a function, or of the template that a specialization comes from."""
    origin = function if function.template_origin is None else function.template_origin
    return origin if origin.pack_variant is None else origin.pack_variant[0].symbol


class FriendFunction:
    """A function, a function template or, with `arguments`, one specialization of a template."""

    def __init__(self, symbol, arguments=None):
        self.symbol, self.arguments = symbol, arguments

    def names(self, function):
        if self.arguments is None:
            return declared(function) is self.symbol
        # The body of a typed Pattern is checked once, for all specializations.
        return function is self.symbol or (
            function.template_origin is self.symbol and function.template_arguments == self.arguments)


class FriendDeclaration:
    """The tokens of a friend function declaration without `friend`."""

    def __init__(self, tokens, name, opening, language_linkage):
        # The indexes of the declared name and of the `(` after the declarator-id.
        self.tokens, self.name, self.opening = tokens, name, opening
        self.language_linkage = language_linkage
        self.template = tokens[0].value == 'template'
        self.coord = tokens[name].coord
        end = name + 1
        if tokens[name].value == 'operator':
            from pcc.frontends.cpp.operators import name_end
            end = name_end(tokens, name)
        self.template_id = tokens[end].value == '<'

    @property
    def qualified(self):
        return self.name > 0 and self.tokens[self.name - 1].value in (':', '::')


def _enclosed_name(tokens, index):
    """The name and the `(` after it of `(name)(` or `(n::name)(`, which starts at `index`, or None ([dcl.meaning]/6)."""
    end = index
    while tokens[end].value == '(':
        end += 1
    depth, name = end - index, None
    while tokens[end].kind == 'ID' or tokens[end].value in (':', '::'):
        name = end if tokens[end].kind == 'ID' else None
        end += 1
    closing = [token.value for token in tokens[end:end + depth + 1]]
    return (name, end + depth) if name is not None and closing == [')'] * depth + ['('] else None


def _parameters(tokens, index):
    """The declarator-id and the `(` of the function declared at `index`, or None for a type."""
    from pcc.frontends.cpp.operators import name_end
    depth, name, templated = 0, None, None
    while tokens[index].kind != 'EOF':
        value = tokens[index].value
        if value == 'operator' and not depth:
            name, end = index, name_end(tokens, index)
            if tokens[end].value == '<':
                return name, header_end(tokens, end)[0]
            while tokens[end].value not in ('(', ';', '{', '}') and tokens[end].kind != 'EOF':
                end += 1  # The type of a conversion function.
            return name, end
        if value == '(' and not depth and tokens[index - 1].value not in _OPERANDS:
            enclosed = _enclosed_name(tokens, index)
            if enclosed is not None:
                return enclosed
            return (index - 1 if templated is None or tokens[index - 1].kind == 'ID' else templated), index
        if value in (';', '{', '}') and not depth:
            return None
        if value in ('(', '[', '{'):
            index = balanced_end(tokens, index)
            continue
        if value == '<' and not depth:
            templated = index - 1
        depth += {'<': 1, '>': -1, '>>': -2}.get(value, 0)
        index += 1
    return None


def _end(tokens, index):
    """The token after the declaration, or the definition, whose parameters open at `index`."""
    while tokens[index].kind != 'EOF':
        value = tokens[index].value
        if value == '{':
            return balanced_end(tokens, index)
        if value == ';':
            return index + 1
        index = balanced_end(tokens, index) if value in ('(', '[') else index + 1
    return index


def _local(definition):
    """Whether a function contains the class."""
    scope = definition.scope
    while scope.kind == 'class':
        scope = scope.parent
    return scope.kind != 'namespace' and _instantiation(definition) is None


def parse(parser, definition):
    """The friend declaration at the cursor, in the body of a class."""
    from pcc.frontends.cpp.retained_templates import attribute_end
    tokens, start = parser.cursor.tokens, parser.cursor.position
    friend, header = _friend_at(tokens, start)
    after = friend + 1
    while tokens[after].value == '__attribute__':
        after = attribute_end(tokens, after)
    found = _parameters(tokens, after)
    if found is None:
        _parse_class(parser, definition, friend, header)
        return
    name, opening = found
    for token in tokens[start:opening]:
        if token.value in ('static', 'extern', 'virtual', 'explicit', 'mutable', 'thread_local'):
            invalid(token, "a friend declaration cannot use '" + token.value + "'")
    if tokens[name - 1].value == '~':
        unsupported(tokens[name], 'a destructor as a friend is not implemented')
    end = _end(tokens, opening)
    if _local(definition):
        if tokens[end - 1].value == '}':
            raise CppDiagnostic('cpp.invalid-local-class', 'a local class cannot define a friend function',
                                tokens[friend].coord)  # [class.friend]/6
        unsupported(tokens[friend], 'friend functions of local classes are not implemented')
    kept = tuple(tokens[start:friend]) + tuple(tokens[friend + 1:end])
    definition.friend_declarations.append(FriendDeclaration(
        kept, name - 1 - start, opening - 1 - start, parser.language_linkage))
    parser.cursor.position = end


def _parse_class(parser, definition, friend, header):
    tokens = parser.cursor.tokens
    before = parser.cursor.position if header is None else header_end(tokens, header)[0]
    parser.cursor.position = friend + 1
    parser._inert_attributes()
    if before != friend:
        invalid(tokens[before], 'a friend class declaration has no other specifiers')
    if header is not None:
        if parser._peek().value not in _CLASS_KEYS:
            invalid(parser._peek(), 'a friend template is a class template or a function template')
        parser.cursor.take()
        parse_template(parser, definition, _counts(tokens, header))
    elif parser._peek().value in _CLASS_KEYS:
        parse_elaborated(parser, definition)
    else:
        parse_simple(parser, definition)


def _counts(tokens, index):
    """The number of the template parameters whose `<` is at `index`, and whether one is a pack."""
    end, pack = header_end(tokens, index)
    depth, count, at = 0, int(end > index + 2), index
    while at < end:
        value = tokens[at].value
        if value in ('(', '[', '{'):
            at = balanced_end(tokens, at)
            continue
        depth += {'<': 1, '>': -1, '>>': -2}.get(value, 0)
        count += value == ',' and depth == 1
        at += 1
    return count, pack


class FriendScope(Scope):
    """Names are looked up in the class. The functions declared here belong to `home`.

    With `nominated`, what a qualified name found, a declaration can only name
    one of its functions.
    """

    def __init__(self, definition, nominated=None):
        Scope.__init__(self, definition.scope, 'friend')
        self.definition, self.home = definition, definition.scope.namespace()
        self.nominated = nominated
        # Whether the last declaration is the first of its function.
        self.introduced = False
        # Whether parameter_packs.py declares the template that a call selects.
        self.declares_variant = False

    def declare_function(self, symbol, definition):
        from pcc.frontends.cpp.block_functions import hide, redeclares
        if self.declares_variant:
            return self.home.declare_function(symbol, definition)
        if self.nominated is not None:
            for candidate in self.nominated.overloads:
                if redeclares(symbol, candidate):
                    self._check_function_contract(candidate, symbol)
                    self.befriend(candidate)
                    return candidate
            raise CppDiagnostic('cpp.namespace-member-not-found',
                                "no declaration of '" + symbol.name + "' matches this friend", symbol.coord)
        home = self.home
        group = home.names.get(symbol.name)
        visible = [] if group is None or group.kind != 'function' else list(group.overloads)
        known = visible + home.hidden_functions
        result = home.declare_function(symbol, definition)
        self.introduced = result not in known
        if result not in visible:
            hide(home, result)
        self.befriend(result)
        return result

    def befriend(self, symbol, arguments=None):
        owner = self.definition
        if not any([friend.symbol is symbol and friend.arguments == arguments for friend in owner.friend_functions]):
            owner.friend_functions.append(FriendFunction(symbol, arguments))
            declared(symbol).friend_of.append(owner.dtype)


def declare(parser, definition):
    """Declare the friend functions of a complete class."""
    for item in definition.friend_declarations:
        declare_one(parser, definition, item, definition.method_declarations)


def declare_one(parser, definition, item, declarations):
    """Declare one friend function, now or when the class of a value in its signature is complete."""
    from pcc.frontends.cpp.pending_signatures import AwaitedClass
    try:
        _declare(parser, definition, item, declarations)
    except AwaitedClass as error:
        error.awaited.awaiting_friends.append((definition, item))


def _instantiation(definition):
    return getattr(definition.dtype, 'instantiation', None)


def _binding(parser, definition):
    """The template parameters and the serial with which the tokens of this class are bound."""
    instantiation = _instantiation(definition)
    if instantiation is None:
        return parser.retained_parameters, parser.scope.global_scope().definition_horizon
    return instantiation.scope, instantiation.pattern.definition_serial


def _declare(parser, definition, item, declarations):
    from pcc.frontends.cpp.retained_class_templates import enter, leave
    tokens = item.tokens
    scope = FriendScope(definition)
    parameters, serial = _binding(parser, definition)
    if item.template and item.template_id:
        invalid(tokens[item.opening - 1], 'a friend template cannot name specializations')
    if item.template and item.qualified:
        scope.nominated, tokens = _nominated_template(parser, scope, item)
    saved = enter(parser, tokens, scope, parameters, serial)
    try:
        parser.language_linkage = item.language_linkage
        if item.template:
            parser._template()
        elif item.qualified or item.template_id:
            _declare_named(parser, scope, item)
        else:
            declaration = parser._function()
            if declaration is not None and scope.introduced:
                declarations.append(declaration)
        if parser._peek().kind != 'EOF':
            invalid(parser._peek(), 'this friend declaration is not valid')
    finally:
        leave(parser, saved)


def _spelling(tokens, name, opening):
    if tokens[name].value != 'operator':
        return tokens[name].value
    return ''.join([token.value for token in tokens[name:opening]])


def _qualifier_start(tokens, index):
    """Where the qualified name starts whose last part is at `index`."""
    while tokens[index - 1].value in (':', '::'):
        while tokens[index - 1].value in (':', '::'):
            index -= 1
        if tokens[index - 1].value in ('>', '>>'):
            unsupported(tokens[index], 'a member of a class template specialization as a friend is not implemented')
        if tokens[index - 1].kind != 'ID':
            return index
        index -= 1
    return index


def _nominated_template(parser, scope, item):
    """What the qualified name of a friend template finds, and the declaration without the qualifier."""
    from pcc.frontends.cpp.declarators import QualifiedName
    from pcc.frontends.cpp.parser import CppToken
    tokens = item.tokens
    start = _qualifier_start(tokens, item.name)
    names = [token for token in tokens[start:item.name] if token.kind == 'ID']
    if names and any([token.value == names[0].value for token in tokens[1:header_end(tokens, 1)[0]]]):
        unsupported(names[0], 'a member of a template parameter as a friend is not implemented')
    last = CppToken('ID', _spelling(tokens, item.name, item.opening), item.coord)
    group = scope.resolve_name(QualifiedName([*names, last], tokens[start].kind != 'ID', item.coord))
    _require_functions(group, last)
    if getattr(group, 'class_owner', None) is not None:
        unsupported(last, 'a member function template as a friend is not implemented')
    return group, tokens[:start] + tokens[item.name:]


def _require_functions(group, name):
    if group is None:
        raise CppDiagnostic('cpp.undeclared', "the friend '" + name.value + "' was not declared before", name.coord)
    if group.kind != 'function':
        raise CppDiagnostic('cpp.redeclaration', "'" + name.value + "' is not a function", name.coord)


def _declare_named(parser, scope, item):
    """A qualified name or a template-id names a function that is already declared ([temp.friend]/1)."""
    from pcc.frontends.cpp.declarators import parse_cv_qualifiers, parse_qualified_name
    from pcc.frontends.cpp.operators import declaration_name
    from pcc.frontends.cpp.sema import Symbol
    while parser._peek().value in ('inline', 'constexpr', '__attribute__'):
        if parser._accept('inline') is None and parser._accept('constexpr') is None:
            parser._inert_attributes()
    if item.qualified:
        _qualifier_start(item.tokens, item.name)
    result = parser._abstract_pointer_type(parser._type(check_lowering=False))
    enclosed = 0
    while parser._accept('('):
        enclosed += 1
    path = parse_qualified_name(parser.cursor, lambda: declaration_name(parser), reject_template_ids=False)
    for _ in range(enclosed):
        parser._expect(')')
    name = path.identifier
    group = scope.resolve_name(path) if item.qualified else scope.home.lookup(name.value, name.coord)
    _require_functions(group, name)
    explicit = parser._explicit_template_arguments(allow_class_types=True) if parser._peek().value == '<' else None
    parser._expect('(')
    parameters, variadic, parent = [], [], parser.scope
    parser.scope = Scope(parent)
    try:
        parser._parameter_clause(parameters, [], variadic, check_lowering=False)
    finally:
        parser.scope = parent
    parser._expect(')')
    const = 'const' in parse_cv_qualifiers(parser.cursor)
    if parser._peek().value in ('&', '&&'):
        unsupported(parser._peek(), 'a function with a ref-qualifier as a friend is not implemented')
    parser._inert_attributes()
    if parser._peek().value == 'noexcept':
        parser._declaration_noexcept(False, scope.definition)
    if parser._peek().value == '{':
        invalid(parser._peek(), 'a friend function that a class defines has an unqualified name')
    parser._expect(';')
    probe = Symbol(name.value, 'function', name.coord, dtype=result,
                   parameters=tuple([unqualified(dtype) for _, dtype in parameters]))
    probe.variadic = bool(variadic)
    if getattr(group, 'class_owner', None) is not None:
        _befriend_member(scope, group, probe, const, explicit)
        return
    if const:
        invalid(name, 'a function outside a class has no cv-qualifier')
    _befriend_function(parser, scope, group, probe, explicit)


def _befriend_member(scope, group, probe, const, explicit):
    from pcc.frontends.cpp.block_functions import redeclares
    from pcc.frontends.cpp.templates import same_type
    for candidate in group.overloads:
        if redeclares(probe, candidate) and bool(candidate.method_const) == const and same_type(
                candidate.dtype, probe.dtype) and explicit is None:
            scope.check_named_member_access(candidate, probe.coord)
            scope.befriend(candidate)
            return
    if any([candidate.template_parameters for candidate in group.overloads]):
        raise CppDiagnostic('cpp.unsupported.classes',
                            'a specialization of a member function template as a friend is not implemented', probe.coord)
    raise CppDiagnostic('cpp.no-matching-member',
                        "no member function '" + probe.name + "' matches this friend", probe.coord)


def _befriend_function(parser, scope, group, probe, explicit):
    from pcc.frontends.cpp.block_functions import redeclares
    from pcc.frontends.cpp.explicit_instantiations import matching_specializations
    from pcc.frontends.cpp.templates import same_type
    if explicit is None:
        for candidate in group.overloads:
            if redeclares(probe, candidate):
                if not same_type(candidate.dtype, probe.dtype):
                    raise CppDiagnostic('cpp.return-type-overload',
                                        'functions cannot differ only in return type', probe.coord)
                scope.befriend(candidate)
                return
    found = matching_specializations(parser, group, probe.parameters, probe.dtype, explicit)
    if not found:
        raise CppDiagnostic('cpp.namespace-member-not-found',
                            "no declaration of '" + probe.name + "' matches this friend", probe.coord)
    if len(found) > 1:
        raise CppDiagnostic('cpp.unsupported.classes',
                            'partial ordering of the templates that a friend names is not implemented', probe.coord)
    scope.befriend(found[0].template_origin, found[0].template_arguments)


class FriendBody(DeferredMember):
    """The body of a friend function that a class defines."""

    def __init__(self, parser, definition, pending, linkage):
        DeferredMember.__init__(self, _instantiation(definition), definition, pending)
        self.parameters, self.serial = _binding(parser, definition)
        self.linkage = linkage

    def bind(self, parser):
        from pcc.frontends.cpp.retained_class_templates import enter, leave
        pending = self.pending
        saved = enter(parser, pending.tokens, pending.parameter_scope, self.parameters, self.serial)
        try:
            function = parser._bind_function_body(
                pending.symbol, pending.result_type, pending.parameter_scope, pending.parameter_symbols,
                pending.declaration, None, None, pending.coord)
        except CppDiagnostic as error:
            if self.instantiation is None:
                raise
            raise CppDiagnostic(error.code, error.message + " (while instantiating " + pending.symbol.c_name + ")",
                                error.coord)
        finally:
            leave(parser, saved)
        function.decl = deepcopy(pending.declaration)
        function.decl.definition_linkage = self.linkage
        return function


def defer(parser, scope, symbol, result_type, parameter_scope, parameter_symbols, declaration, coord):
    """Keep the body ahead of a function that a class defines. Returns the prototype."""
    from pcc.frontends.cpp.constant_calls import ConstantBody
    from pcc.frontends.cpp.inline_constructors import collect_body
    from pcc.frontends.cpp.inline_methods import DeferredMethod
    tokens = collect_body(parser)
    linkage, declaration.definition_linkage = declaration.definition_linkage, 'external'
    definition = scope.definition
    body = FriendBody(parser, definition, DeferredMethod(
        symbol, result_type, parameter_scope, parameter_symbols, declaration, None, tokens, coord), linkage)
    if symbol.constexpr_function:
        serial, names = body.serial, body.parameters
        if body.instantiation is None:
            serial, names = declaration_serial() if serial is None else serial, None
        symbol.constant_body = ConstantBody(tokens, parameter_scope.parent, serial, parameter_symbols, names)
    if body.instantiation is not None:
        symbol.class_template_instance = body
    else:
        definition.friend_bodies.append(body)
    return declaration


def bind(parser, definition):
    """Bind the bodies of the friends that a complete class and its member classes define."""
    for nested in definition.nested_definitions:
        bind(parser, nested)
    for body in definition.friend_bodies:
        definition.method_declarations.append(body.bind(parser))
