"""Operator precedence: from the flat operand and operator lists to nested operations.

The parser cannot know the fixity of an operator, because a declaration may
follow its use or stand in another module. `resolve_fixities` runs when the
fixities of the imported operators are known. It applies the algorithm of
section 10.6 of the Haskell 2010 report, with an explicit stack.
"""
from ..source_tree import Node, SourceError

DEFAULT_FIXITY = ("infixl", 9)
_NEGATION = ("infixl", 6)
_OUTERMOST = ("infix", -1)
_LISTS = {"operators": "operation", "type-operators": "type-operation"}
_FINISHED = frozenset(("operators", "type-operators", "left-section", "right-section"))


def resolve_fixities(module, imported=None):
    """Replace the operator lists of a tree in place and return the tree.

    `imported` maps the name of an imported operator, as the module writes it,
    to ("infixl", "infixr" or "infix", precedence). An operator that neither it
    nor a declaration in scope mentions is infixl 9, as the report says. A list
    becomes `operation` or `type-operation` nodes [left, operator, right] and
    `negation` nodes [operand]. A list that no parenthesization can read raises
    SourceError at the operator in conflict.
    """
    table = dict(imported or {})
    table[":"] = ("infixr", 5)
    scope = _Scope(table, dict(table))
    return _Resolver(module.value).resolve(module, scope)


class _Scope:
    """The fixities of the values and of the types that are visible at one place."""

    def __init__(self, values, types):
        self.values, self.types = values, types

    def without(self, names):
        """The scope in which the variables `names` are bound anew."""
        hidden = [name for name in names if name in self.values]
        if not hidden:
            return self
        values = dict(self.values)
        for name in hidden:
            values.pop(name, None)
        return _Scope(values, self.types)


class _Resolver:
    def __init__(self, module_name):
        self.module_name = module_name

    def resolve(self, module, scope):
        """Visit the tree with an explicit stack: a chain of arrows is as deep as it is long."""
        holder = Node("holder", module.position, None, [module])
        work = [(holder, 0, scope, False)]
        while work:
            parent, index, scope, finished = work.pop()
            node = parent.children[index]
            if finished:
                parent.children[index] = self.finish(node, scope)
                continue
            if node.kind in _FINISHED:
                work.append((parent, index, scope, True))
            scopes = self.scopes(node, scope)
            for place in range(len(scopes) - 1, -1, -1):
                work.append((node, place, scopes[place], False))
        return holder.children[0]

    def finish(self, node, scope):
        """The node that takes the place of a list or section whose operands are resolved."""
        if node.kind in _LISTS:
            return self.nested(node, scope)
        if node.kind == "left-section":
            self.check_section(node.children[1], node.children[0], scope, "infixl")
        else:
            self.check_section(node.children[0], node.children[1], scope, "infixr")
        return node

    # Scopes.

    def scopes(self, node, scope):
        """The scope of each child."""
        kind, children = node.kind, node.children
        if kind in ("do", "mdo", "guards", "qualifiers", "rec"):
            return self.sequence(node, scope)[0]
        if kind == "guarded":
            return [scope, self.sequence(children[0], scope)[1]]
        if kind == "comprehension":
            inner = scope  # The branches are independent; the body sees the variables of all of them.
            for branch in children[1:]:
                for item in branch.children:
                    inner = self.after(item, inner)
            return [inner] + [scope] * (len(children) - 1)
        if kind == "module":
            scope = self.declared(children[-1].children, scope, top=True)
        elif kind == "quoted-declarations":
            scope = self.declared(children, scope, top=True)
        elif kind == "let":
            scope = self.declared(children[0].children, scope)
        elif kind == "right-side" and children[-1].kind == "where":
            scope = self.declared(children[-1].children, scope)
        elif kind in ("clause", "lambda", "alternative", "proc"):
            scope = scope.without(_bound_names(children[:1]))
        return [scope] * len(children)

    def sequence(self, node, scope):
        """(the scope of each statement, the scope after them); a recursive block sees all its names."""
        scopes = []
        if node.kind in ("mdo", "rec"):
            for item in node.children:
                scope = self.after(item, scope)
        for item in node.children:
            following = self.after(item, scope)
            scopes.append(following if item.kind == "let-statement" else scope)
            scope = following
        return scopes, scope

    def after(self, statement, scope):
        """The scope that a statement leaves to the ones after it."""
        if statement.kind == "bind":
            return scope.without(_bound_names(statement.children[:1]))
        if statement.kind == "let-statement":
            return self.declared(statement.children, scope)
        if statement.kind == "rec":
            for item in statement.children:
                scope = self.after(item, scope)
        return scope

    def declared(self, declarations, scope, top=False):
        """The scope of a group of declarations: its names hide outer ones, then its fixities apply."""
        values, types, fixities = set(), set(), []
        for item in declarations:
            kind = item.kind
            if kind == "function":
                values.add(item.value)
            elif kind == "pattern-binding":
                values.update(_bound_names(item.children[:1]))
            elif kind in ("one-way-pattern", "two-way-pattern"):
                values.add(item.value)
            elif kind == "foreign-import":
                values.add(item.children[0].value)
            elif kind == "fixity":
                fixities.append(item)
            for part in item.children if top else ():
                if part.kind == "head":
                    types.add(part.value)
                elif part.kind in ("constructors", "gadt-constructors"):
                    values.update(_constructor_names(part))
                elif part.kind == "where" and kind == "class":
                    fixities += [inner for inner in part.children if inner.kind == "fixity"]
                    values.update(name.value for inner in part.children if inner.kind == "signature"
                                  for name in inner.children[:-1])
        if not fixities and not any(name in scope.values for name in values) \
                and not any(name in scope.types for name in types):
            return scope
        result = _Scope({name: fixity for name, fixity in scope.values.items() if name not in values},
                        {name: fixity for name, fixity in scope.types.items() if name not in types})
        self.add_fixities(fixities, result, top)
        return result

    def add_fixities(self, declarations, scope, top):
        seen = set()
        for item in declarations:
            names, namespace = item.children, None
            if names[0].kind == "namespace":
                names, namespace = names[1:], names[0].value
            for name in names:
                for space, table in (("data", scope.values), ("type", scope.types)):
                    if namespace is not None and namespace != space:
                        continue
                    if (space, name.value) in seen:
                        raise SourceError(name.position, f"a second fixity declaration for {name.value}")
                    seen.add((space, name.value))
                    table[name.value] = item.value
                    if top and self.module_name:
                        table[self.module_name + "." + name.value] = item.value

    # The algorithm.

    def fixity(self, operator, scope, types):
        table = scope.types if types or operator.kind == "promoted-operator" else scope.values
        return table.get(operator.value, DEFAULT_FIXITY)

    def nested(self, node, scope):
        """One tree for the list. Each frame holds an operator that still waits for its right operand."""
        types, frames = node.kind == "type-operators", []
        fixity, operand = _OUTERMOST, None
        for item in node.children:
            if item.kind == "minus":
                if fixity[1] >= 6:
                    raise SourceError(item.position, f"cannot apply a prefix minus after {_named(frames[-1], fixity)}")
                frames.append((fixity, item, None))
                fixity = _NEGATION
            elif item.kind not in ("operator", "promoted-operator"):
                operand = item
            else:
                following = self.fixity(item, scope, types)
                while True:
                    if fixity[1] == following[1] and (fixity[0] != following[0] or fixity[0] == "infix"):
                        raise SourceError(item.position, f"cannot mix {_named(frames[-1], fixity)} and "
                                          f"{_named((None, item, None), following)} without parentheses")
                    if fixity[1] < following[1] or fixity[1] == following[1] and fixity[0] == "infixr":
                        break
                    fixity, operand = self.reduced(frames.pop(), operand, node.kind)
                frames.append((fixity, item, operand))
                fixity = following
        while frames:
            fixity, operand = self.reduced(frames.pop(), operand, node.kind)
        return operand

    def reduced(self, frame, operand, kind):
        """The fixity outside a finished operation, and the operation."""
        fixity, operator, left = frame
        if operator.kind == "minus":
            return fixity, Node("negation", operator.position, None, [operand])
        return fixity, Node(_LISTS[kind], left.position, None, [left, operator, operand])

    def check_section(self, operator, operand, scope, side):
        """`(a + b *)` and the like: the operand must bind tighter than the operator of the section."""
        outer = self.fixity(operator, scope, False)
        if operand.kind == "negation":
            inner, name = _NEGATION, "prefix -"
        elif operand.kind == "operation":
            inner = self.fixity(operand.children[1], scope, False)
            name = operand.children[1].value
        else:
            return
        if inner[1] < outer[1] or inner[1] == outer[1] and not inner[0] == outer[0] == side:
            raise SourceError(operator.position, f"the operand of this section needs parentheses: {name} "
                              f"[{inner[0]} {inner[1]}] does not bind tighter than "
                              f"{operator.value} [{outer[0]} {outer[1]}]")


def _named(frame, fixity):
    operator = frame[1]
    name = "prefix -" if operator.kind == "minus" else operator.value
    return f"{name} [{fixity[0]} {fixity[1]}]"


def _constructor_names(part):
    names = []
    for item in part.children:
        if item.kind == "gadt-constructor":
            names += [name.value for name in item.children[:-1]]
        else:
            names.append(item.value)
    return names


def _bound_names(patterns):
    """The variables that patterns bind. View functions and types bind nothing."""
    names, pending = [], list(patterns)
    while pending:
        node = pending.pop()
        kind = node.kind
        if kind == "var":
            names.append(node.value)
        elif kind in ("typed", "type-argument", "embedded-type", "splice", "typed-splice", "quasi-quote", "operator"):
            if kind == "typed":
                pending.append(node.children[0])
        elif kind == "view":
            pending.append(node.children[1])
        else:
            if kind in ("as", "field-pun"):
                names.append(node.value)
            pending += node.children
    return names
