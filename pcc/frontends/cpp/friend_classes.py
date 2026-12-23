"""Friend declarations that name a class, and what friendship grants.

N4659 [class.friend], [basic.lookup.elab], [dcl.type.elab] and [temp.friend],
with CWG 138's P1787R6 lookup boundary for using-directives to nested
namespaces. A friend declaration neither adds a class member nor changes
layout, linkage or the nominated declaration's ordinary visibility.

`friend class X;` names the class that lookup finds up to the innermost
enclosing namespace. If there is none, X is the class that this namespace
declares later ([namespace.memdef]/3): FriendName stands for it, and also for
all specializations of a class template. `friend T;` grants nothing if T is no
class. friend_functions.py declares the friend functions.
"""

from pcc.frontends.cpp.classes import ClassType
from pcc.frontends.cpp.declarators import parse_qualified_name
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import unqualified


def unsupported(token, detail):
    raise CppDiagnostic('cpp.unsupported.classes', detail, token.coord)


def invalid(token, detail):
    raise CppDiagnostic('cpp.invalid-friend', detail, token.coord)


class FriendName:
    """The class, or each specialization of the class template, that `scope` declares with this name."""

    def __init__(self, scope, name, template):
        self.scope, self.name, self.template = scope, name, template

    def names(self, dtype):
        origin = getattr(dtype, 'template_origin', None)
        if self.template:
            return origin is not None and origin.name == self.name and origin.owner is self.scope
        return origin is None and dtype.name == self.name and dtype.declaration_scope is self.scope

    def same(self, other):
        return (isinstance(other, FriendName) and self.scope is other.scope and self.name == other.name
                and self.template == other.template)


def befriends(definition, context):
    """Whether this class names a class or a function of an AccessContext as its friend."""
    for friend in getattr(definition, 'friend_classes', ()):
        for item in context.classes:
            if friend is item or isinstance(friend, FriendName) and friend.names(item):
                return True
    for friend in getattr(definition, 'friend_functions', ()):
        if any([friend.names(function) for function in context.functions]):
            return True
    return False


def befriending(context):
    """The classes that name a class or a function of an AccessContext as their friend."""
    found = []
    for item in context.classes:
        found += getattr(item, 'friend_of', ())
        scope = getattr(item, 'declaration_scope', None)
        if scope is not None and scope.friend_names:
            found += [owner for name, owner in scope.friend_names if name.names(item)]
    from pcc.frontends.cpp.friend_functions import declared
    for function in context.functions:
        for owner in declared(function).friend_of:
            if any([friend.names(function) for friend in owner.definition.friend_functions]):
                found.append(owner)
    return found


def _befriend(definition, friend):
    if isinstance(friend, FriendName):
        if any([friend.same(existing) for existing in definition.friend_classes]):
            return
        if friend.scope.friend_names is None:
            friend.scope.friend_names = []
        friend.scope.friend_names.append((friend, definition.dtype))
    elif any([existing is friend for existing in definition.friend_classes]):
        return
    else:
        friend.friend_of.append(definition.dtype)
    definition.friend_classes.append(friend)


def _template_id_ahead(parser):
    """Whether the class name at the cursor has template arguments."""
    tokens, index = parser.cursor.tokens, parser.cursor.position
    while tokens[index].kind == 'ID' or tokens[index].value in (':', '::'):
        index += 1
    return tokens[index].value == '<'


def _found(parser, name, kinds):
    # [namespace.memdef]/3 stops an unqualified friend declaration at the
    # innermost namespace. Retain ordinary type-only lookup within that bound:
    # directives whose common ancestor lies outside it must not supply a name.
    # Qualified names keep ordinary elaborated lookup, including outer scopes.
    if not name.global_scope and len(name.parts) == 1:
        symbol = parser.scope.lookup(name.parts[0], name.coord, kinds, stop_at=parser.scope.namespace())
        parser.scope.check_member_access(symbol, name.coord)
        return symbol
    symbol = parser.scope.resolve_name(name, elaborated_type=True)
    if symbol is None:
        raise CppDiagnostic('cpp.undeclared', 'qualified friend class was not previously declared', name.coord)
    return symbol


def _parse_name(parser):
    parser._inert_attributes()
    return parse_qualified_name(parser.cursor, parser._identifier, reject_template_ids=False)


def _end(parser):
    if parser._peek().value != ';':
        invalid(parser._peek(), 'a friend class declaration ends after the name of the class')
    parser._expect(';')


def parse_template(parser, definition, counts):
    """`template<...> friend class X;`, after the class-key. `counts` has the parameters and whether one is a pack."""
    name = _parse_name(parser)
    if parser._peek().value == '<':
        if parser.cursor.tokens[parser.cursor.position - 1].value == name.parts[-1]:
            unsupported(parser._peek(), 'a member class of a class template as a friend is not implemented')
    _end(parser)
    symbol = _found(parser, name, ('type', 'template-type', 'class-template'))
    if symbol is not None and getattr(symbol, 'injected_template', None) is not None:
        symbol = symbol.injected_template
    if symbol is None:
        _befriend(definition, FriendName(parser.scope.namespace(), name.parts[-1], True))
        return
    if symbol.kind != 'class-template':
        raise CppDiagnostic('cpp.redeclaration', 'this friend template is no class template', name.coord)
    pattern = symbol.dtype
    if counts != (len(pattern.parameters) + bool(pattern.variadic), bool(pattern.variadic)):
        raise CppDiagnostic('cpp.redeclaration', 'class template parameter lists differ', name.coord)
    _befriend(definition, FriendName(symbol.owner, symbol.name, True))


def parse_elaborated(parser, definition):
    """`friend class X;`, at the class-key."""
    parser.cursor.take()
    parser._inert_attributes()
    if _template_id_ahead(parser):
        parse_simple(parser, definition, elaborated=True)
        return
    name = _parse_name(parser)
    _end(parser)
    symbol = _found(parser, name, ('type', 'template-type', 'class-template'))
    if symbol is None:
        _befriend(definition, FriendName(parser.scope.namespace(), name.parts[-1], False))
        return
    if (not getattr(symbol, 'class_declaration', False)
            or not isinstance(symbol.dtype, ClassType)):
        raise CppDiagnostic('cpp.redeclaration', 'elaborated friend requires a class-name, not an alias or other type', name.coord)
    _befriend(definition, symbol.dtype)


def parse_simple(parser, definition, elaborated=False):
    """`friend T;` and `friend class X<A>;`, at the type."""
    start = parser._peek()
    dtype = unqualified(parser._abstract_pointer_type(parser._type(check_lowering=False)))
    if parser._peek().value != ';':
        invalid(parser._peek(), 'a friend declaration names a class or a function')
    parser._expect(';')
    if isinstance(dtype, ClassType):
        _befriend(definition, dtype)
    elif elaborated:
        raise CppDiagnostic('cpp.redeclaration', 'elaborated friend requires a class', start.coord)
