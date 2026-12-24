"""Choose the clauses of a call by one argument, and try them in order.

The first argument that is not a variable in every clause selects. A value of
it leads to the clauses that can match, so a call with one such clause leaves
no choice point.
"""
from pcc.ir.functional import Let, Switch, Var

from .clauses import SUCCESS, Alternative, Environment, Goals, Mode, Point, Proceed
from .code import CHOICES, VARIABLE, get

CUT = "#cut"  # The key of the choice point at the start of the predicate.
LONG = 64  # Longer lists of clauses are not compared with others.


class Selection:
    def __init__(self, program, predicate):
        self.program, self.compiler, self.predicate = program, program.clauses, predicate
        self.code = program.code
        self.names = [f"a{index}" for index in range(predicate.arity)]
        self.keys = tuple(f"#{name}" for name in self.names) + (SUCCESS,)
        self.position = self.selector()
        self.points = {}   # A list of clauses -> the function that tries them
        self.starts = {}   # Clause number -> how often it is compiled as the first of a list
        self.bodies = {}   # (clause number, goal number) -> the function for the rest of the clause

    def selector(self):
        clauses = self.predicate.clauses
        if len(clauses) > 1:
            for index in range(self.predicate.arity):
                if any(clause.arguments[index].kind != "var" for clause in clauses):
                    return index
        return None

    def key(self, clause):
        """The key of a switch for the selecting argument of a clause; None matches several values."""
        node = clause.arguments[self.position]
        if node.kind == "var":
            return None
        found = self.compiler.constant(node)
        if found is not None:
            return found[1]
        name, arguments = self.compiler.parts(node)
        return self.code.tag(name, len(arguments))

    def define(self):
        self.compiler.module, self.compiler.owner = self.predicate.module, self.predicate.function
        clauses = self.predicate.clauses
        parameters = (*self.names, "k")
        everything = Chain(range(len(clauses)), "all")
        if self.position is None:
            self.count([everything])
            body = self.attempt(everything, False)
        else:
            by_key, general = {}, []
            keys = [self.key(clause) for clause in clauses]
            for key in keys:
                if key is not None:
                    by_key.setdefault(key, [])
            for number, key in enumerate(keys):
                if key is None:
                    # A float has no key, so its clause is only reached by default.
                    general.append(number)
                    if clauses[number].arguments[self.position].kind == "var":
                        for numbers in by_key.values():
                            numbers.append(number)
                else:
                    by_key[key].append(number)
            chains = [(key, Chain(numbers)) for key, numbers in by_key.items()]
            default = Chain(general)
            self.count([everything, default, *(chain for _, chain in chains)])
            cases = [(key, self.attempt(chain, True)) for key, chain in chains]
            cases.append((("tag", VARIABLE), self.attempt(everything, False)))
            name = self.names[self.position]
            body = Let(name, self.code.call("deref", Var(name)), Switch(
                Var(name), tuple(cases), self.attempt(default, False)))
        self.code.define(self.predicate.function, parameters, body)

    def count(self, chains):
        seen = set()
        for chain in chains:
            for index, number in enumerate(chain.numbers):
                part = chain.part(index)
                if part not in seen:
                    seen.add(part)
                    self.starts[number] = self.starts.get(number, 0) + 1

    def attempt(self, chain, known, index=0):
        """Try the clauses from `index` on. With `known`, the selecting argument has their key."""
        if index == len(chain.numbers):
            return self.code.call("fail")
        environment = Environment(dict(zip(self.keys, (*self.names, "k"))) | {CUT: "barrier"})
        alternative = None
        if index + 1 < len(chain.numbers):
            alternative = Alternative(self.point(chain, known, index + 1), environment)
        number = chain.numbers[index]
        clause = self.predicate.clauses[number]
        compiler = self.compiler
        compiler.voids = clause.voids
        goals = Goals(compiler, clause.goals, CUT, Proceed(), shared=self.sharing(number, clause))

        def head(order, environment, mode):
            if not order:
                return goals.emit(compiler, environment, mode)
            position, *rest = order
            return compiler.match(
                clause.arguments[position], self.names[position], environment, mode,
                lambda after, inner: head(rest, after, inner), known=known and position == self.position)

        # What binds nothing comes first, so that a test can still follow it without a choice point.
        order = sorted(range(len(clause.arguments)), key=lambda position: not (
            known and position == self.position or clause.arguments[position].kind == "var"))
        body = head(order, environment, Mode(alternative, True))
        return Let("barrier", get(CHOICES), body) if "barrier" in environment.used else body

    def sharing(self, number, clause):
        """Bodies that several lists of clauses contain are compiled once."""
        if self.starts.get(number, 0) < 2:
            return None
        return self.bodies.setdefault(number, {})

    def point(self, chain, known, index):
        key = chain.part(index), known
        found = self.points.get(key)
        if found is None:
            function = self.compiler.fresh(self.predicate.function)
            self.compiler.waiting.append((function, [*self.names, "k"], frozenset(), self.predicate.module,
                                          self.predicate.function, Attempt(self, chain, known, index), None))
            found = self.points[key] = Point(self.code, function, self.keys)
        return found


class Attempt:
    """The function that tries the clauses of a list from one of them on."""

    def __init__(self, selection, chain, known, index):
        self.selection, self.chain, self.known, self.index = selection, chain, known, index

    def emit(self, compiler, environment, mode):
        return self.selection.attempt(self.chain, self.known, self.index)


class Chain:
    """Clause numbers in order."""

    def __init__(self, numbers, name=None):
        self.numbers = tuple(numbers)
        self.name = name if name is not None or len(self.numbers) <= LONG else id(self)

    def part(self, index):
        """What identifies the clauses from `index` on."""
        return self.numbers[index:] if self.name is None else (self.name, index)
