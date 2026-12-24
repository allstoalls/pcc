"""Identifiers, scopes and `syntax-rules`.

A macro inserts identifiers of its own as `Alias`es, which are looked up where
the macro was defined unless a binding form in the expansion binds them. So a
macro neither captures the variables of its user nor loses its own.
"""
from pcc.frontends.source_tree import Node, SourceError

ELLIPSIS, UNDERSCORE = "...", "_"


class Alias:
    """An identifier that a macro inserted. Two aliases are the same only if they are one object."""
    __slots__ = ("name", "scope")

    def __init__(self, name, scope):
        self.name, self.scope = name, scope


class Scope:
    def __init__(self, parent=None):
        self.parent, self.names = parent, {}

    def find(self, name):
        """The binding of an identifier, or None for a name that no scope binds."""
        while True:
            scope = self
            while scope is not None:
                if name in scope.names:
                    return scope.names[name]
                scope = scope.parent
            if not isinstance(name, Alias):
                return None
            name, self = name.name, name.scope


def base_name(name):
    while isinstance(name, Alias):
        name = name.name
    return name


def bare(name, position=None):
    return Node("symbol", position, name)


def plain(node):
    """The datum without the marks of macros, as `quote` gives it."""
    if node.kind == "symbol":
        return Node("symbol", node.position, base_name(node.value))
    if node.children:
        return Node(node.kind, node.position, node.value, [plain(child) for child in node.children])
    return node


def is_symbol(node, name=None):
    return node.kind == "symbol" and (name is None or node.value == name)


class Rules:
    """A `syntax-rules` transformer."""

    def __init__(self, node, scope):
        self.scope, self.ellipsis = scope, ELLIPSIS
        parts = node.children[1:]
        if parts and is_symbol(parts[0]):
            self.ellipsis, parts = parts[0].value, parts[1:]
        if not parts or parts[0].kind != "list" or not all(is_symbol(item) for item in parts[0].children):
            raise SourceError(node.position, "invalid syntax-rules")
        self.literals = [item.value for item in parts[0].children]
        self.rules = []
        for rule in parts[1:]:
            if rule.kind != "list" or len(rule.children) != 2 or rule.children[0].kind not in ("list", "dotted"):
                raise SourceError(rule.position, "invalid syntax rule")
            self.rules.append(rule.children)

    def expand(self, form, scope):
        for pattern, template in self.rules:
            found = {}
            # The keyword's own place in the pattern is ignored.
            items, tail = self.items(pattern)
            data, end = self.items(form)
            if self.sequence(items[1:], tail, data[1:], end, scope, found, form.position):
                return self.instance(template, found, {}, form.position)
        raise SourceError(form.position, "no syntax rule matches this use of " + str(base_name(
            form.children[0].value)))

    # Matching ------------------------------------------------------------

    @staticmethod
    def items(node):
        """(elements, tail or None) of a list."""
        return (node.children[:-1], node.children[-1]) if node.kind == "dotted" else (node.children, None)

    def is_ellipsis(self, node):
        return is_symbol(node) and (node.value == self.ellipsis or base_name(node.value) == self.ellipsis == ELLIPSIS)

    def match(self, pattern, form, scope, found):
        if pattern.kind == "symbol":
            name = pattern.value
            if name in self.literals:
                return is_symbol(form) and self.same(name, form.value, scope)
            if base_name(name) != UNDERSCORE:
                found[name] = form
            return True
        if pattern.kind in ("list", "dotted"):
            if form.kind not in ("list", "dotted"):
                return False
            return self.sequence(*self.items(pattern), *self.items(form), scope, found, form.position)
        if pattern.kind == "vector":
            return form.kind == "vector" and self.sequence(pattern.children, None, form.children, None, scope,
                                                           found, form.position)
        return plain(pattern).shape() == plain(form).shape()

    def same(self, literal, name, scope):
        """Both mean the same binding, or both are unbound and spelled alike."""
        left, right = self.scope.find(literal), scope.find(name)
        return left is right and (left is not None or base_name(literal) == base_name(name))

    def sequence(self, patterns, tail, data, end, scope, found, position):
        at = next((index for index, item in enumerate(patterns) if self.is_ellipsis(item)), None)
        if at is None:
            if len(data) < len(patterns) or (tail is None and (len(data) > len(patterns) or end is not None)):
                return False
            if not all(self.match(pattern, item, scope, found) for pattern, item in zip(patterns, data)):
                return False
            return tail is None or self.match(tail, self.rest(data[len(patterns):], end, position), scope, found)
        before, repeated, after = patterns[:at - 1], patterns[at - 1], patterns[at + 1:]
        count = len(data) - len(before) - len(after)
        if count < 0:
            return False
        if not all(self.match(pattern, item, scope, found) for pattern, item in zip(before, data)):
            return False
        matches = []
        for item in data[len(before):len(before) + count]:
            matches.append({})
            if not self.match(repeated, item, scope, matches[-1]):
                return False
        for name in self.variables(repeated):
            found[name] = [match[name] for match in matches]
        return self.sequence(after, tail, data[len(before) + count:], end, scope, found, position)

    @staticmethod
    def rest(data, end, position):
        if end is None:
            return Node("list", position, None, data)
        return Node("dotted", position, None, [*data, end]) if data else end

    def variables(self, pattern):
        if pattern.kind == "symbol":
            name = pattern.value
            skip = name in self.literals or self.is_ellipsis(pattern) or base_name(name) == UNDERSCORE
            return [] if skip else [name]
        return [name for child in pattern.children for name in self.variables(child)]

    # Templates -----------------------------------------------------------

    def instance(self, template, found, aliases, position, escaped=False):
        if template.kind == "symbol":
            name = template.value
            if name in found:
                if isinstance(found[name], list):
                    raise SourceError(template.position, f"{base_name(name)} needs an ellipsis in the template")
                return found[name]
            if name not in aliases:
                aliases[name] = Alias(name, self.scope)
            return Node("symbol", position, aliases[name])
        if template.kind not in ("list", "dotted", "vector"):
            return template
        children = template.children
        if template.kind == "list" and len(children) == 2 and self.is_ellipsis(children[0]) and not escaped:
            return self.instance(children[1], found, aliases, position, True)
        result, index = [], 0
        while index < len(children):
            item, depth = children[index], 0
            index += 1
            while not escaped and index < len(children) and self.is_ellipsis(children[index]):
                depth, index = depth + 1, index + 1
            result.extend(self.repeat(item, depth, found, aliases, position, escaped))
        if template.kind == "dotted":
            *items, end = result
            if end.kind in ("list", "dotted"):
                return Node(end.kind, position, None, [*items, *end.children])
        return Node(template.kind, position, template.value, result)

    def repeat(self, item, depth, found, aliases, position, escaped):
        if depth == 0:
            return [self.instance(item, found, aliases, position, escaped)]
        names = [name for name in self.names(item) if isinstance(found.get(name), list)]
        if not names:
            raise SourceError(item.position, "an ellipsis follows a template without a repeated variable")
        count = max(len(found[name]) for name in names)
        if any(len(found[name]) != count for name in names):
            raise SourceError(position, "variables of one ellipsis have different lengths")
        result = []
        for index in range(count):
            inner = {**found, **{name: found[name][index] for name in names}}
            result.extend(self.repeat(item, depth - 1, inner, aliases, position, escaped))
        return result

    def names(self, node):
        return [node.value] if node.kind == "symbol" else [name for child in node.children
                                                           for name in self.names(child)]
