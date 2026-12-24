"""Pattern synonyms, as ordinary functions.

`pattern P x y <- p` defines a function that gives `Just (x, y)` for a value that
matches `p`, and `Nothing` for any other. The pattern `P a b` is then a view of that
function. A synonym that is also an expression has a second function, which builds.
"""
from ..source_tree import Node, SourceError
from .types import TypeReader, unsupported

BUILT = "pcc'"  # Before a name of the base library that no program can hide.
MATCHER, BUILDER = "match ", "build "  # Before the name of a synonym. No written name has a space.
KINDS = ("pattern-signature", "one-way-pattern", "two-way-pattern")


def functions_of(nodes):
    """({name: arity}, the declarations of the functions that stand for the synonyms)."""
    found, written = {}, {}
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
        result.append(_matcher(node, names, pattern))
        builds = node.kind == "two-way-pattern" or bool(clauses)
        if clauses:
            result += [Node("function", item.position, BUILDER + node.value, item.children)
                       for item in _joined(clauses[0].children)]
        elif builds:
            result.append(_function(node.position, BUILDER + node.value, names, _expression(pattern)))
        if node.value in written:
            result += _signatures(node, written.pop(node.value), len(names), builds)
    for name, type_ in written.items():
        raise SourceError(type_.position, f"the signature of the pattern {name} lacks a definition")
    return found, result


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


def _matcher(node, names, pattern):
    position = node.position
    subject = Node("var", position, "subject'")
    rows = ((pattern, Node("apply", position, None, [
        Node("con", position, BUILT + "Just"), _several(position, names)])),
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


def _signatures(node, written, count, builds):
    names, contexts, body = TypeReader.opened(written)
    if len(contexts) > 1 and any(item.children and item.children[0].value != "()" for item in contexts[1:]):
        raise unsupported(written, "a pattern synonym that provides dictionaries", "pattern-synonym-context")
    position = written.position

    def closed(type_):
        for context in reversed(contexts[:1]):
            type_ = Node("qualified", position, None, [context, type_])
        if names is not None:
            binders = Node("binders", position, None, [Node("binder", position, name) for name in names])
            type_ = Node("forall", position, None, [binders, type_])
        return type_
    parameters, rest = [], body
    for _ in range(count):
        while rest.kind == "paren":
            rest = rest.children[0]
        if rest.kind != "function":
            raise SourceError(position, f"the pattern {node.value} has {count} arguments")
        parameters.append(rest.children[0])
        rest = rest.children[-1]
    found = Node("apply", position, None, [Node("con", position, BUILT + "Maybe"), _several(position, parameters)])
    result = [(MATCHER, Node("function", position, None, [rest, found]))]
    if builds:
        result.append((BUILDER, body))
    return [Node("signature", position, None, [Node("var", position, prefix + node.value), closed(type_)])
            for prefix, type_ in result]
