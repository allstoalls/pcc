"""Pattern synonyms, as ordinary functions.

`pattern P x y <- p` defines a function that gives `Just (x, y)` for a value that
matches `p`, and `Nothing` for any other. The pattern `P a b` is then a view of that
function. A synonym that is also an expression has a second function, which builds.
When the signature says what a match provides, as in `pattern P :: () => Show a => a -> T`,
the parts are in a data type of their own, whose constructor has that context.
"""
from ..source_tree import Node, SourceError
from .types import TypeReader, unsupported

BUILT = "pcc'"  # Before a name of the base library that no program can hide.
MATCHER, BUILDER, FOUND = "match ", "build ", "Found "  # Before the name of a synonym. No written name has a space.
KINDS = ("pattern-signature", "one-way-pattern", "two-way-pattern")


def functions_of(nodes):
    """({name: arity}, the declarations of the functions that stand for the synonyms, and of the types that they need)."""
    found, written, types = {}, {}, []
    for node in nodes:
        if node.kind == "pattern-signature":
            *names, type_ = node.children
            written.update({name.value: type_ for name in names})
    result = []
    for node in nodes:
        if node.kind not in ("one-way-pattern", "two-way-pattern"):
            continue
        parameters, pattern, *clauses = node.children
        if parameters.kind == "record":
            raise unsupported(node, "a pattern synonym with fields", "pattern-synonym-fields")
        names = parameters.children
        found[node.value] = len(names)
        signature = _Signature(node, written.pop(node.value), len(names)) if node.value in written else None
        if signature is not None and signature.provides:
            types.append(signature.carrier())
        result.append(_matcher(node, names, pattern, signature is not None and signature.provides))
        builds = node.kind == "two-way-pattern" or bool(clauses)
        if clauses:
            result += [Node("function", item.position, BUILDER + node.value, item.children)
                       for item in _joined(clauses[0].children)]
        elif builds:
            result.append(_function(node.position, BUILDER + node.value, names, _expression(pattern)))
        if signature is not None:
            result += signature.declarations(builds)
    for name, type_ in written.items():
        raise SourceError(type_.position, f"the signature of the pattern {name} lacks a definition")
    return found, result, types


def _joined(functions):
    """One function with the clauses of all."""
    first = functions[0]
    return [Node("function", first.position, first.value, [part for item in functions for part in item.children])]


def _function(position, name, patterns, body):
    return Node("function", position, name, [Node("clause", position, None, [
        Node("patterns", position, None, patterns), Node("right-side", position, None, [body])])])


def _several(position, items):
    if len(items) == 1:
        return items[0]
    return Node("tuple", position, None, items) if items else Node("con", position, "()")


def _matcher(node, names, pattern, provides):
    position = node.position
    if provides:
        parts = Node("con", position, FOUND + node.value)
        parts = Node("apply", position, None, [parts, *names]) if names else parts
    else:
        parts = _several(position, names)
    subject = Node("var", position, "subject'")
    rows = ((pattern, Node("apply", position, None, [
        Node("con", position, BUILT + "Just"), parts])),
            (Node("wildcard", position), Node("con", position, BUILT + "Nothing")))
    return _function(position, MATCHER + node.value, [subject], Node("case", position, None, [
        subject, Node("alternatives", position, None, [
            Node("alternative", position, None, [Node("patterns", position, None, [left]),
                                                 Node("right-side", position, None, [right])])
            for left, right in rows])]))


def _expression(pattern):
    if pattern.kind in ("bang", "lazy", "view", "wildcard", "as", "record"):
        raise SourceError(pattern.position, "this pattern is no expression, so the synonym needs `<-`")
    return Node(pattern.kind, pattern.position, pattern.value, [_expression(item) for item in pattern.children])


def _variables(node):
    """The names of the type variables in a written type, in order."""
    found = [node.value] if node.kind == "var" else []
    for item in node.children:
        found += _variables(item)
    return list(dict.fromkeys(found))


class _Signature:
    """`pattern P :: needed => provided => a -> b -> T`. One context alone is what a match needs."""

    def __init__(self, node, written, count):
        self.name, self.position = node.value, written.position
        names, contexts, rest = TypeReader.opened(written)
        inner = None
        if rest.kind == "forall":
            inner, more, rest = TypeReader.opened(rest)
            contexts = [*(contexts or [Node("context", self.position)]), *more]
        self.names, self.inner, self.contexts, self.body = names, inner, contexts, rest
        self.parameters = []
        for _ in range(count):
            while rest.kind == "paren":
                rest = rest.children[0]
            if rest.kind != "function":
                raise SourceError(self.position, f"the pattern {self.name} has {count} arguments")
            self.parameters.append(rest.children[0])
            rest = rest.children[-1]
        self.subject = rest
        # Without a `forall`, the variables of the subject and of what a match needs come from outside.
        self.outer = _variables(Node("tuple", self.position, None, [rest, *contexts[:1]])) if names is None else names
        provided = [item for part in contexts[1:] for item in part.children if item.value != "()"]
        self.hidden = [name for name in _variables(Node("tuple", self.position, None, [*self.parameters, *provided]))
                       if name not in self.outer]
        self.provides = bool(provided or self.hidden and (names is None or inner))
        self.provided = provided

    def binders(self, names, kind="binders", value=None):
        return Node(kind, self.position, value, [Node("binder", self.position, name) for name in names])

    def carrier(self):
        """The data type for the parts."""
        fields = [Node("paren", self.position, None, [item]) for item in self.parameters]
        parts = [*([self.binders(self.hidden)] if self.hidden else []),
                 *([Node("context", self.position, None, self.provided)] if self.provided else []), *fields]
        return Node("data", self.position, None, [
            self.binders(self.outer, "head", FOUND + self.name),
            Node("constructors", self.position, None, [Node("constructor", self.position, FOUND + self.name, parts)])])

    def closed(self, type_, names, contexts):
        for context in reversed(contexts):
            type_ = Node("qualified", self.position, None, [context, type_])
        return type_ if names is None else Node("forall", self.position, None, [self.binders(names), type_])

    def declarations(self, builds):
        position = self.position
        if self.provides:
            parts = Node("con", position, FOUND + self.name)
            if self.outer:
                parts = Node("apply", position, None, [parts, *(Node("var", position, name) for name in self.outer)])
        else:
            parts = _several(position, self.parameters)
        found = Node("apply", position, None, [Node("con", position, BUILT + "Maybe"), parts])
        result = {MATCHER: self.closed(Node("function", position, None, [self.subject, found]), self.names, self.contexts[:1])}
        if builds:
            names = self.names if self.names is None or self.inner is None else [*self.names, *self.inner]
            result[BUILDER] = self.closed(self.body, names, self.contexts)
        return [Node("signature", position, None, [Node("var", position, prefix + self.name), type_])
                for prefix, type_ in result.items()]
