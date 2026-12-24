"""Which values a function surely needs.

The demand of a term is the set of variables that are evaluated whenever the
term is, or None for a term without a result, such as a call of `error`: it
demands everything. Recursive functions start with the best assumption, which
is weakened until it is consistent.
"""
from .core import (
    Abstraction, Apply, Bang, Binder, Bindings, Build, Choice, Deconstruct, Equals, Failure, Fall, Match, Named, Operation,
    Selection, Sequence, Test, Variable, Wildcard, bound_names, components,
)
from .simplifier import DICTIONARY, WORLD, children, uses_of

EMPTY = frozenset()


def both(left, right):
    return None if left is None or right is None else left | right


def either(left, right):
    if left is None:
        return right
    return left if right is None else left & right


def refutable(pattern):
    while isinstance(pattern, Binder):
        pattern = pattern.pattern
    return not isinstance(pattern, Wildcard)


def evaluated_name(name):
    """Dictionaries and the world are passed as plain values everywhere."""
    return name.startswith((DICTIONARY, WORLD))


class Strictness:
    def __init__(self, definitions):
        self.functions = {}  # name: (needed parameters as flags, whether it never returns)
        self.early = {}  # Names of local values: whether they are needed.
        self.changed = False
        for group, _ in _global_groups(definitions):
            for name, core in group:
                if isinstance(core, Abstraction):
                    self.functions[name] = (True,) * len(core.parameters), True
            self.settle(group)

    def settle(self, group):
        self.changed = True
        while self.changed:
            self.changed = False
            for name, core in group:
                if isinstance(core, Abstraction):
                    self.function(name, core)
                else:
                    self.demand(core)

    def function(self, name, core):
        demand = self.demand(core.body)
        flags = tuple(evaluated_name(item) or demand is None or item in demand for item in core.parameters)
        self.record(self.functions, name, (flags, demand is None))

    def record(self, table, name, value):
        if table.get(name) != value:
            table[name], self.changed = value, True

    def demand(self, core):
        if isinstance(core, Variable):
            return frozenset((core.name,))
        if isinstance(core, Apply):
            return self.call(core)
        if isinstance(core, Abstraction):
            self.demand(core.body)
            return EMPTY
        if isinstance(core, Bindings):
            return self.bindings(core)
        if isinstance(core, Test):
            condition = self.demand(core.condition)
            return both(condition, either(self.demand(core.yes), self.demand(core.no)))
        if isinstance(core, Match):
            return self.match(core)
        if isinstance(core, Choice):
            return either(self.demand(core.first), self.demand(core.second))
        if isinstance(core, (Fall, Failure)):
            return None
        if isinstance(core, Sequence):
            return both(self.demand(core.first), self.demand(core.second))
        if isinstance(core, Build):
            result = EMPTY
            flags = (False,) * len(core.constructor.context) + core.constructor.strict
            for flag, item in zip(flags, core.arguments):
                demand = self.demand(item)
                result = both(result, demand) if flag else result
            return result
        if isinstance(core, Operation):
            demands = [self.demand(item) for item in core.arguments]
            if core.name == "raise":
                return None
            if core.name == "catch":
                return EMPTY
            result = EMPTY
            for index, demand in enumerate(demands):
                if {"assign_field": 2, "new_array": 1}.get(core.name) != index:
                    result = both(result, demand)
            return result
        if isinstance(core, Selection):
            return self.demand(core.dictionary)
        return EMPTY

    def call(self, core):
        head = core.function
        result = frozenset((head.name,)) if isinstance(head, Variable) else self.demand(head)
        flags, endless = self.functions.get(head.name, ((), False)) if isinstance(head, (Variable, Named)) else ((), False)
        saturated = flags and len(core.arguments) >= len(flags)
        for index, item in enumerate(core.arguments):
            demand = self.demand(item)
            if saturated and index < len(flags) and flags[index]:
                result = both(result, demand)
        return None if saturated and endless else result

    def bindings(self, core):
        functions = [item for item in core.values if isinstance(item[1], Abstraction)]
        for name, value in functions:
            if name not in self.functions:
                self.functions[name] = (True,) * len(value.parameters), True
        for name, value in functions:
            self.function(name, value)
        demand = self.demand(core.body)
        for name, value in core.values:
            if isinstance(value, Abstraction):
                continue
            inner = self.demand(value)
            needed = demand is not None and name in demand and len(core.values) == 1 and name not in uses_of(value)
            self.record(self.early, name, needed)
            if needed:
                demand = both(demand, inner)
        return None if demand is None else demand - {name for name, _ in core.values}

    def match(self, core):
        for item in core.subjects:
            if not isinstance(item, Variable):
                self.demand(item)
        outcomes = None
        for patterns, body in core.clauses:
            demand = self.demand(body)
            if demand is not None:
                bound = {}
                for subject, pattern in zip(core.subjects, patterns):
                    whole = pattern
                    while isinstance(whole, (Binder, Bang)):
                        if isinstance(whole, Binder):
                            bound[whole.name] = subject
                        whole = whole.pattern
                    if refutable(pattern):
                        demand = both(demand, self.subject(subject))
                    if demand is None:
                        break
                if demand is not None:
                    for name, subject in bound.items():
                        if demand is not None and name in demand:
                            demand = both(demand, self.subject(subject))
                    if demand is not None:
                        demand = demand - {name for pattern in patterns for name in bound_names(pattern)}
            outcomes = either(outcomes, demand)
            self.inside(patterns)
        first = core.clauses[0][0]
        for subject, pattern in zip(core.subjects, first):
            if refutable(pattern):
                return both(outcomes, self.subject(subject))
            if not isinstance(pattern, (Binder, Wildcard)):
                break
        return outcomes

    def subject(self, core):
        return self.demand(core)

    def inside(self, patterns):
        """Visit the tests of literals."""
        for pattern in patterns:
            if isinstance(pattern, (Binder, Bang)):
                self.inside((pattern.pattern,))
            elif isinstance(pattern, Deconstruct):
                self.inside(pattern.fields)
            elif isinstance(pattern, Equals) and pattern.equal is not None:
                self.demand(pattern.equal)


def _global_groups(definitions):
    """The definitions in groups that call each other, users last."""
    names = {name: index for index, name in enumerate(definitions)}
    items, edges = list(definitions.items()), []
    for _, core in items:
        found, pending = {}, [core]
        while pending:
            item = pending.pop()
            if isinstance(item, Named) and item.name in names:
                found[names[item.name]] = None
            pending.extend(child for child, _ in children(item))
        edges.append(list(found))
    return [([items[index] for index in group], recursive) for group, recursive in components(edges)]
