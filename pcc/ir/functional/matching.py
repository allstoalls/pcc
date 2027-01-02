"""Compile pattern matching to a decision tree of `Switch` terms.

Clauses are tried from top to bottom and patterns from left to right, and no
value is examined twice on a path. The body of a clause is emitted once, as
the handler of a join point with the pattern's variables as parameters.
"""
from dataclasses import dataclass

from .terms import Field, Force, If, Int, Join, Jump, Let, Primitive, Switch, Var


class Pattern:
    __slots__ = ()


@dataclass(frozen=True, eq=False)
class Any(Pattern):
    pass


@dataclass(frozen=True, eq=False)
class Evaluated(Pattern):
    """Matches everything, but a value that is suspended is computed first."""


@dataclass(frozen=True, eq=False)
class Bind(Pattern):
    """Matches what `pattern` matches and names the whole value."""
    name: str
    pattern: Pattern = Any()


@dataclass(frozen=True, eq=False)
class Constant(Pattern):
    """A key of `Switch`. `total` counts the keys of its type, or is 0 when open."""
    key: tuple
    total: int = 0


@dataclass(frozen=True, eq=False)
class Construct(Pattern):
    """An object with a tag. A type with one constructor needs no test."""
    tag: int
    fields: tuple
    total: int = 1


@dataclass(frozen=True, eq=False)
class Either(Pattern):
    """Both alternatives bind the same names."""
    left: Pattern
    right: Pattern


@dataclass(frozen=True, eq=False)
class Check(Pattern):
    """`test(value)` is an integer term, zero when the value does not match.

    Equal identities test the same thing and different ones exclude each other.
    A test without one says nothing about another. `fields` match the fields of
    the value after the test succeeds.
    """
    test: object
    identity: object = None
    fields: tuple = ()


@dataclass(frozen=True, eq=False)
class Clause:
    patterns: tuple
    body: object
    guard: object = None  # An integer term over the variables of the patterns.


def variables(pattern):
    """The names that a pattern binds, from left to right."""
    if isinstance(pattern, Bind):
        return (pattern.name, *variables(pattern.pattern))
    if isinstance(pattern, (Construct, Check)):
        return tuple(name for field in pattern.fields for name in variables(field))
    return variables(pattern.left) if isinstance(pattern, Either) else ()


def count_jumps(term, found):
    """Enter the jumps of a match into `found`, by the names of their targets."""
    while isinstance(term, Let):
        term = term.body
    if isinstance(term, Jump):
        found.setdefault(term.name, []).append(term)
    for part in branches(term):
        count_jumps(part, found)


def branches(term):
    if isinstance(term, If):
        return term.yes, term.no
    if isinstance(term, Switch):
        return (*(body for _, body in term.cases), *(() if term.default is None else (term.default,)))
    return ()


def in_place(term, bodies):
    """The match with the bodies in `bodies` where it jumps to them."""
    if isinstance(term, Let):
        return Let(term.name, term.value, in_place(term.body, bodies))
    if isinstance(term, If):
        return If(term.test, in_place(term.yes, bodies), in_place(term.no, bodies))
    if isinstance(term, Switch):
        return Switch(term.subject, tuple((key, in_place(body, bodies)) for key, body in term.cases),
                      None if term.default is None else in_place(term.default, bodies))
    if term.name not in bodies:
        return term
    names, body = bodies[term.name]
    for name, value in zip(reversed(names), reversed(term.arguments)):
        body = Let(name, value, body)
    return body


class Matching:
    """`fresh(name)` gives an unused name. With `lazy`, a value is forced before a test."""

    def __init__(self, fresh, lazy=False):
        self.fresh, self.lazy = fresh, lazy
        self.settled = set()  # Names of variables whose values are not suspended.

    def compile(self, subjects, clauses, failure):
        """Match variables against clauses; `failure` is the term for no match."""
        joins, rows = [], []
        for clause in clauses:
            names = tuple(name for pattern in clause.patterns for name in variables(pattern))
            label = self.fresh("body")
            joins.append((label, names, clause.body))
            rows.append((list(clause.patterns), {}, label, names, clause.guard))
        fail = self.fresh("fail")
        joins.append((fail, (), failure))
        result = self.match([Var(name) for name in subjects], rows, fail)
        jumps = {}
        count_jumps(result, jumps)
        # A body that is reached in one place stands there, so a long sequence of matches is one chain of bindings.
        once = {label: (names, body) for label, names, body in joins if len(found := jumps.get(label, ())) == 1
                and not {item.name for item in found[0].arguments} & set(names)}
        result = in_place(result, once)
        for label, names, body in joins:
            if label in jumps and label not in once:
                result = Join(label, names, body, result)
        return result

    def match(self, subjects, rows, fail):
        rows = [row for item in rows for row in self.simplify(subjects, item)]
        if not rows:
            return Jump(fail)
        patterns, bound, label, names, guard = rows[0]
        column = next((index for index, item in enumerate(patterns) if not isinstance(item, Any)), None)
        if column is None:
            jump = Jump(label, tuple(bound[name] for name in names))
            if guard is None:
                return jump
            # The guard sees the variables, and the body gets the same ones.
            result = If(guard, Jump(label, tuple(Var(name) for name in names)), self.match(subjects, rows[1:], fail))
            for name in names:
                result = Let(name, bound[name], result)
            return result
        if self.lazy and subjects[column].name not in self.settled:
            forced = self.fresh("value")
            self.settled.add(forced)
            value = subjects[column]
            subjects = [*subjects[:column], Var(forced), *subjects[column + 1:]]
            rows = [(item[0], self.rename(item[1], value, Var(forced)), *item[2:]) for item in rows]
            return Let(forced, Force(value), self.choose(subjects, rows, column, fail))
        return self.choose(subjects, rows, column, fail)

    @staticmethod
    def rename(bound, old, new):
        """A variable for a forced value names the result, not the suspension."""
        return {name: new if value is old else value for name, value in bound.items()}

    def simplify(self, subjects, row):
        """Split alternatives and turn variables into bindings."""
        patterns, bound, label, names, guard = row
        for index, pattern in enumerate(patterns):
            while isinstance(pattern, Bind):
                bound = {**bound, pattern.name: subjects[index]}
                pattern = pattern.pattern
            if isinstance(pattern, Either):
                left, right = ([*patterns[:index], part, *patterns[index + 1:]]
                               for part in (pattern.left, pattern.right))
                yield from self.simplify(subjects, (left, bound, label, names, guard))
                yield from self.simplify(subjects, (right, bound, label, names, guard))
                return
            if pattern is not patterns[index]:
                patterns = [*patterns[:index], pattern, *patterns[index + 1:]]
        yield patterns, bound, label, names, guard

    def choose(self, subjects, rows, column, fail):
        subject = subjects[column]
        if any(isinstance(row[0][column], Evaluated) for row in rows):  # Now it is.
            return self.match(subjects, [([*row[0][:column], Any(), *row[0][column + 1:]], *row[1:])
                                         if isinstance(row[0][column], Evaluated) else row for row in rows], fail)
        if any(isinstance(row[0][column], Check) for row in rows):
            rows = [([*row[0][:column], self.as_check(row[0][column]), *row[0][column + 1:]], *row[1:])
                    for row in rows]
            return self.check(subjects, rows, column, fail)
        keys, total = {}, 0
        for row in rows:
            pattern = row[0][column]
            if isinstance(pattern, Constant):
                keys.setdefault(pattern.key)
                total = pattern.total
            elif isinstance(pattern, Construct):
                keys.setdefault(("tag", pattern.tag))
                total = pattern.total
        cases = [(key, self.case(subjects, rows, column, key, fail)) for key in keys]
        if len(cases) == total:
            if total == 1:
                return cases[0][1]
            return Switch(subject, tuple(cases))
        return Switch(subject, tuple(cases), self.match(*self.others(subjects, rows, column), fail))

    @staticmethod
    def as_check(pattern):
        """An integer among tests of other kinds, such as a range of characters. The subject may be an object."""
        if not isinstance(pattern, Constant):
            return pattern
        return Check(lambda value: Primitive("same_word", (value, Int(pattern.key[1]))), pattern.key)

    @staticmethod
    def others(subjects, rows, column):
        """What is left when the subject has none of the tested forms."""
        rest = [row for row in rows if isinstance(row[0][column], Any)]
        return subjects, rest

    def case(self, subjects, rows, column, key, fail):
        chosen = [row for row in rows if isinstance(row[0][column], Any) or self.key(row[0][column]) == key]
        return self.open(subjects, chosen, column, fail)

    def open(self, subjects, chosen, column, fail):
        """Match the fields that a pattern names; the column itself is settled."""
        fields_of = lambda row: getattr(row[0][column], "fields", ())
        width = max((len(fields_of(row)) for row in chosen), default=0)
        used = [index for index in range(width) if any(
            fields_of(row) and not isinstance(fields_of(row)[index], Any) for row in chosen)]
        names = {index: self.fresh("field") for index in used}
        result = []
        for row in chosen:
            patterns, *rest = row
            fields = [fields_of(row)[index] if fields_of(row) else Any() for index in used]
            result.append(([*patterns[:column], Any(), *patterns[column + 1:], *fields], *rest))
        term = self.match([*subjects, *(Var(names[index]) for index in used)], result, fail)
        for index in reversed(used):
            term = Let(names[index], Field(subjects[column], index), term)
        return term

    @staticmethod
    def key(pattern):
        return pattern.key if isinstance(pattern, Constant) else ("tag", pattern.tag)

    def check(self, subjects, rows, column, fail):
        """A test that no `Switch` can express, such as the bytes of a string."""
        first = rows[0][0][column]
        same = lambda pattern: pattern is first or (first.identity is not None
                                                    and pattern.identity == first.identity)
        yes, no, again = [], [], []
        for row in rows:
            pattern = row[0][column]
            if isinstance(pattern, Any):
                yes.append(row)
                no.append(row)
            elif same(pattern):
                yes.append(row)
            else:
                no.append(row)
                if first.identity is None or pattern.identity is None:
                    again.append(len(yes))  # Both tests may succeed.
                    yes.append(row)
        return If(first.test(subjects[column]), self.settled_rows(subjects, yes, again, column, fail),
                  self.match(subjects, no, fail))

    def settled_rows(self, subjects, rows, again, column, fail):
        """The rows after a test succeeded. Rows in `again` still have a test of the same value."""
        if not again:
            return self.open(subjects, rows, column, fail)
        extra = [([*row[0], row[0][column] if index in again else Any()], *row[1:]) for index, row in enumerate(rows)]
        cleared = [([*row[0][:column], Any(), *row[0][column + 1:]], *row[1:]) if index in again else row
                   for index, row in enumerate(extra)]
        return self.open([*subjects, subjects[column]], cleared, column, fail)
