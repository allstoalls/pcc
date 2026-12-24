"""Clauses of a predicate to terms of the functional layer.

A clause is compiled from left to right. While its goals are only tests, the
next alternative is just the other branch of an `If`. The first goal that can
bind an older variable or call a predicate pushes a choice point for it. So a
clause that begins with tests and a cut leaves none, and neither does a call
whose first argument selects one clause.

What follows a goal is a `Rest`. It becomes the success continuation of a call,
or a function of its own when several places continue with it.
"""
from dataclasses import dataclass

from pcc.ir.functional import Call, Field, Float, If, Int, Join, Jump, Lambda, Let, Switch, Text, Var
from pcc.frontends.source_tree import Node, SourceError

from .arithmetic import COMPARISONS, Expressions
from .code import CHOICES, FAILED, LARGEST, SIGNAL, THROWN, VARIABLE, do, get, let
from .goals import atom, compound, conjunction, has_cut

V, I = Var, Int
COMPARISON_KEYS = frozenset((name, 2) for name in COMPARISONS)
SUCCESS = "#k"  # The key of the success continuation. No variable of a clause starts with a number sign.
NESTING = 10  # Goals after each other in one function, and levels of a pattern matched in place.
SHORT_TEXT = 4


class Environment:
    """Which variable of the function holds each variable of the clause."""

    def __init__(self, names, used=None):
        self.names = names
        self.used = set() if used is None else used  # Shared by the environments of one function.

    def has(self, key):
        return key in self.names

    def value(self, key):
        self.used.add(self.names[key])
        return Var(self.names[key])

    def bind(self, key, name):
        return Environment({**self.names, key: name}, self.used)


@dataclass(frozen=True)
class Mode:
    """What a failing goal continues with, and what a cut has to remove."""
    alternative: object = None  # Where to go on when a test fails; no choice point holds it yet.
    clean: bool = False  # No choice point is newer than the barrier of the clause.


FAILING = Mode()


@dataclass(frozen=True)
class Alternative:
    target: object  # Point or Proceed
    environment: Environment

    def go(self):
        return self.target.call(self.environment)

    def closure(self):
        return self.target.closure(None, self.environment)


@dataclass(frozen=True)
class Proceed:
    """The end of the clause."""
    names = frozenset((SUCCESS,))

    def call(self, environment):
        return Call(environment.value(SUCCESS), ())

    def emit(self, compiler, environment, mode):
        return compiler.settled(mode, lambda _: self.call(environment))

    def closure(self, compiler, environment):
        return environment.value(SUCCESS)


@dataclass(frozen=True)
class Point:
    """A top-level function that continues, with the keys of its parameters."""
    code: object
    function: str
    keys: tuple

    @property
    def names(self):
        return frozenset(self.keys)

    def call(self, environment):
        return self.code.call(self.function, *(environment.value(key) for key in self.keys))

    def emit(self, compiler, environment, mode):
        return compiler.settled(mode, lambda _: self.call(environment))

    def closure(self, compiler, environment):
        return Lambda((), self.call(environment), "continue")


class Rest:
    def closure(self, compiler, environment):
        return Lambda((), self.emit(compiler, environment, FAILING), "continue")


class Goals(Rest):
    """The goals from `index` on, then `after`. A cut among them returns to `barrier`.

    `shared` keeps the functions of a clause that is compiled at several places.
    """

    def __init__(self, compiler, goals, barrier, after, index=0, shared=None):
        self.goals, self.barrier, self.after, self.index, self.shared = goals, barrier, after, index, shared
        self.names = after.names.union(*(compiler.names_of(goal) for goal in goals[index:]))
        if any(has_cut(goal) for goal in goals[index:]):
            self.names |= {barrier}

    def emit(self, compiler, environment, mode):
        if self.index == len(self.goals):
            return self.after.emit(compiler, environment, mode)
        if mode.alternative is None:
            if self.shared is not None and self.index + 1 < len(self.goals):
                if self.index not in self.shared:
                    alone = Goals(compiler, self.goals, self.barrier, self.after, self.index)
                    self.shared[self.index] = compiler.point(alone, environment)
                return self.shared[self.index].call(environment)
            if compiler.nesting >= NESTING:
                return compiler.point(self, environment).call(environment)
        following = Goals(compiler, self.goals, self.barrier, self.after, self.index + 1, self.shared)
        if following.index == len(self.goals):
            following = self.after
        compiler.nesting += 1
        result = compiler.goal(self.goals[self.index], self.barrier, following, environment, mode)
        compiler.nesting -= 1
        return result


class Commit(Rest):
    """The end of a condition: its choice points go, and the ones of the clause stay."""

    def __init__(self, barrier, then, clean):
        self.barrier, self.then, self.clean = barrier, then, clean
        self.names = then.names | {barrier}

    def emit(self, compiler, environment, mode):
        rest = self.then.emit(compiler, environment, Mode(None, self.clean))
        return rest if mode.clean else do(compiler.code.call("cut", environment.value(self.barrier)), rest)


class InModule(Rest):
    """What follows a goal of another module."""

    def __init__(self, module, after):
        self.module, self.after, self.names = module, after, after.names

    def emit(self, compiler, environment, mode):
        return compiler.in_module(self.module, lambda: self.after.emit(compiler, environment, mode))


class LeaveHandler(Rest):
    """The end of a goal under catch/3."""

    def __init__(self, choice, outer, after):
        self.choice, self.outer, self.after = choice, outer, after
        self.names = after.names | {choice, outer}

    def emit(self, compiler, environment, mode):
        return do(compiler.code.call("leave_handler", environment.value(self.choice), environment.value(self.outer)),
                  self.after.emit(compiler, environment, FAILING))


class ClauseCompiler:
    """`program` resolves names and gives the function of a predicate. `control` has the control constructs."""

    def __init__(self, program, control):
        self.program, self.code, self.control = program, program.code, control
        self.expressions = Expressions(self)
        self.serial = 0
        self.nesting = 0
        self.sets = {}  # Node -> names of its variables
        self.kept = []  # The keys are identities, so the nodes must stay alive.
        self.waiting = []  # Functions whose bodies are not made yet.
        self.voids = frozenset()  # Variables that occur once in their clause.
        self.module = None
        self.owner = ""  # The predicate, for the names of its functions.

    def fresh(self, name):
        self.serial += 1
        return f"{name}.{self.serial}"

    def names_of(self, node):
        found = self.sets.get(id(node))
        if found is None:
            names, pending = set(), [node]
            while pending:
                item = pending.pop()
                if item.kind == "var":
                    names.add(item.value)
                pending.extend(item.children)
            found = self.sets[id(node)] = frozenset(names) - self.voids
            self.kept.append(node)
        return found

    # Functions ---------------------------------------------------------------

    def point(self, rest, environment, name="rest"):
        """A function for `rest`, or `rest` itself when it is only a call."""
        if isinstance(rest, (Proceed, Point)):
            return rest
        keys = tuple(sorted(key for key in rest.names if environment.has(key)))
        function = self.fresh(f"{self.owner} {name}")
        parameters = [f"p{index}" for index in range(len(keys))]
        inner = Environment(dict(zip(keys, parameters)))
        self.waiting.append((function, parameters, self.voids, self.module, self.owner, rest, inner))
        return Point(self.code, function, keys)

    def finish(self):
        """Make the bodies of the functions that were put off."""
        while self.waiting:
            function, parameters, self.voids, self.module, self.owner, rest, environment = self.waiting.pop()
            self.nesting = 0
            self.code.define(function, parameters, rest.emit(self, environment, FAILING))

    def settled(self, mode, body):
        """Push the pending alternative, then go on with `body(mode)`."""
        if mode.alternative is None:
            return body(mode)
        return do(self.code.call("push", mode.alternative.closure()), body(FAILING))

    def failed(self, mode):
        return self.code.call("fail") if mode.alternative is None else mode.alternative.go()

    def test(self, condition, mode, rest):
        return If(condition, rest, self.failed(mode))

    # Terms -------------------------------------------------------------------

    def integer(self, node):
        if not -LARGEST - 1 <= node.value <= LARGEST:
            raise SourceError(node.position, "an integer of more than 63 bits", code="prolog.unsupported.big-integers")
        return Int(node.value)

    def constant(self, node):
        """(term, key of a switch or None) of an atomic term, or None."""
        if node.kind == "integer":
            return self.integer(node), ("int", node.value)
        if node.kind == "atom" or node.kind in ("string", "codes") and not node.value:
            name = node.value if node.kind == "atom" else "[]"
            return self.code.atom(name), self.code.atom_key(name)
        if node.kind == "float":
            return Float(node.value), None
        return None

    def build(self, node, environment, use):
        return self.build_all((node,), environment, lambda terms, inner: use(terms[0], inner))

    def build_all(self, nodes, environment, use):
        """Give `use` the values of the terms and the environment with their new variables."""
        bindings = []
        terms = []
        for node in nodes:
            term, environment = self.construct(node, environment, bindings)
            terms.append(term)
        result = use(terms, environment)
        for name, value in reversed(bindings):
            result = Let(name, value, result)
        return result

    def construct(self, node, environment, bindings):
        def named(term):
            name = self.fresh("t")
            bindings.append((name, term))
            return Var(name)

        found = self.constant(node)
        if found is not None:
            return found[0], environment
        if node.kind == "var":
            if not environment.has(node.value):
                name = self.fresh("v")
                bindings.append((name, self.code.call("variable")))
                if node.value in self.voids:
                    return Var(name), environment
                environment = environment.bind(node.value, name)
            return environment.value(node.value), environment
        if node.kind in ("string", "codes"):
            data, codes = node.value.encode("utf-8"), node.kind == "codes"
            if len(node.value) > SHORT_TEXT:
                return named(self.code.call("literal", Text(data), I(int(codes)))), environment
            term = self.code.atom("[]")
            for item in reversed(node.value):
                term = self.code.make(".", I(ord(item)) if codes else self.code.atom(item), term)
            return named(term), environment
        terms = []
        for child in node.children:
            term, environment = self.construct(child, environment, bindings)
            terms.append(term)
        if node.kind == "compound":
            return named(self.code.make(node.value, *terms)), environment
        result = terms.pop() if node.value == "|" else self.code.atom("[]")
        for term in reversed(terms):
            result = named(self.code.make(".", term, result))
        return result, environment

    def pair(self, node):
        """The first element and the rest of a list that is no constant."""
        if node.kind in ("string", "codes"):
            first = Node("integer", node.position, ord(node.value[0])) if node.kind == "codes" else atom(
                node.value[0], node.position)
            return first, Node(node.kind, node.position, node.value[1:])
        items = node.children[1:]
        if node.value == "|" and len(items) == 1:
            return node.children[0], items[0]
        return node.children[0], Node("list", node.position, node.value, items) if items else atom("[]", node.position)

    def parts(self, node):
        """(name, arguments) of a compound term."""
        return (node.value, node.children) if node.kind == "compound" else (".", self.pair(node))

    # Matching ----------------------------------------------------------------

    def match(self, pattern, name, environment, mode, rest, known=False, depth=0):
        """Unify a term of the clause with the value of the variable `name`.

        `rest(environment, mode)` is what follows. With `known`, the value has
        the functor or the constant of the pattern.
        """
        code = self.code
        if pattern.kind == "var":
            if pattern.value in self.voids:
                return rest(environment, mode)
            if not environment.has(pattern.value):
                return rest(environment.bind(pattern.value, name), mode)
            return self.settled(mode, lambda inner: self.test(
                code.call("unify", environment.value(pattern.value), Var(name)), inner, rest(environment, inner)))
        found = self.constant(pattern)
        if found is not None:
            term, key = found
            if known:
                return rest(environment, mode)
            if key is None:
                return self.settled(mode, lambda inner: self.test(
                    code.call("unify", Var(name), term), inner, rest(environment, inner)))
            value, join = self.fresh("d"), self.fresh("same")

            def constant(inner):
                return Join(join, (), rest(environment, inner), Switch(Var(value), (
                    (key, Jump(join)), (("tag", VARIABLE), do(code.call("bind", Var(value), term), Jump(join)))),
                    self.failed(inner)))
            return let(value, code.call("deref", Var(name)), self.unless_different(value, key, mode, constant))
        functor, arguments = self.parts(pattern)
        if known:
            return self.fields(arguments, name, environment, mode, rest, depth)
        if depth > NESTING:
            return self.settled(mode, lambda inner: self.build(pattern, environment, lambda term, after: self.test(
                code.call("unify", Var(name), term), inner, rest(after, inner))))
        value, join, key = self.fresh("d"), self.fresh("matched"), code.tag(functor, len(arguments))

        def structure(inner):
            new = sorted(item for item in self.names_of(pattern) if not environment.has(item))
            parameters = tuple(self.fresh("m") for _ in new)
            after = environment
            for item, parameter in zip(new, parameters):
                after = after.bind(item, parameter)

            def done(bound, _):
                return Jump(join, tuple(bound.value(item) for item in new))
            return Join(join, parameters, rest(after, inner), Switch(Var(value), (
                (key, self.fields(arguments, value, environment, inner, done, depth)),
                (("tag", VARIABLE), self.build(pattern, environment, lambda term, bound: do(
                    code.call("bind", Var(value), term), done(bound, inner))))), self.failed(inner)))
        return let(value, code.call("deref", Var(name)), self.unless_different(value, key, mode, structure))

    def unless_different(self, value, key, mode, body):
        """No choice point is needed when the value cannot match."""
        if mode.alternative is None:
            return body(mode)
        possible = Switch(Var(value), ((key, I(1)), (("tag", VARIABLE), I(1))), I(0))
        return If(possible, self.settled(mode, body), mode.alternative.go())

    def fields(self, patterns, name, environment, mode, rest, depth):
        """Match the arguments of the object in the variable `name`."""
        # A variable at its first occurrence binds nothing, so it comes first.
        order = sorted(range(len(patterns)), key=lambda index: patterns[index].kind != "var")

        def field(position, environment, mode):
            if position == len(order):
                return rest(environment, mode)
            index = order[position]
            pattern = patterns[index]
            if pattern.kind == "var" and pattern.value in self.voids:
                return field(position + 1, environment, mode)
            value = self.fresh("f")
            return let(value, Field(Var(name), index), self.match(
                pattern, value, environment, mode, lambda after, inner: field(position + 1, after, inner),
                depth=depth + 1))
        return field(0, environment, mode)

    # Goals -------------------------------------------------------------------

    def goal(self, goal, barrier, rest, environment, mode):
        position = goal.position
        if goal.kind == "var":
            goal = compound("call", position, goal)
        elif goal.kind not in ("atom", "compound"):
            goal = compound("call", position, goal)  # The program finds the error when it gets here.
        name, arguments = goal.value, goal.children
        key = name, len(arguments)
        if key in self.control:
            return self.control[key](self, goal, barrier, rest, environment, mode)
        if key == (":", 2) and arguments[0].kind == "atom" and arguments[1].kind in ("atom", "compound"):
            after = InModule(self.module, rest)
            return self.in_module(self.program.module(arguments[0]), lambda: self.goal(
                arguments[1], barrier, after, environment, mode))
        if key in COMPARISON_KEYS:
            return self.expressions.comparison(goal, environment, lambda test: self.test(
                test, mode, rest.emit(self, environment, mode)))
        return self.program.goal(self, goal, rest, environment, mode)

    def in_module(self, module, body):
        """What `body` gives while names mean what they mean in the module."""
        previous, self.module = self.module, module
        result = body()
        self.module = previous
        return result

    def call_predicate(self, function, arguments, rest, environment, mode):
        return self.settled(mode, lambda _: self.build_all(arguments, environment, lambda terms, after: self.code.call(
            function, *terms, rest.closure(self, after))))

    def outcome(self, term, mode, use):
        """The value of a builtin that can fail or raise an error; `use(name)` gives the rest."""
        name = self.fresh("r")
        return let(name, term, Switch(Var(name), (
            (("special", SIGNAL, FAILED), self.failed(mode)),
            (("special", SIGNAL, THROWN), self.code.call("throw_waiting"))), use(name)))

    def initialized(self, names, environment, use):
        """Make variables that several branches or what follows them share."""
        missing = sorted(name for name in names if not environment.has(name))
        created = []
        for name in missing:
            created.append(self.fresh("v"))
            environment = environment.bind(name, created[-1])
        result = use(environment)
        for name in reversed(created):
            result = Let(name, self.code.call("variable"), result)
        return result

    def with_barrier(self, environment, body):
        """`body(key, environment)` with a new barrier at the newest choice point."""
        key, name = self.fresh("#barrier"), self.fresh("b")
        result = body(key, environment.bind(key, name))
        return Let(name, get(CHOICES), result) if name in environment.used else result

    def branches(self, condition, first, second, barrier, rest, environment, mode):
        """(condition -> first ; second), or (first ; second) when there is no condition."""
        if second is not None and second.kind == "atom" and second.value in ("fail", "false"):
            second = None
        branch = self.names_of(first) if condition is None else self.names_of(condition) | self.names_of(first)
        rests = frozenset() if second is None else self.names_of(second)
        shared = (branch & rests) | ((branch | rests) & rest.names)

        def split(mode):
            def choose(environment):
                after = self.point(rest, environment)
                if second is None:
                    alternative = None
                else:
                    other = after if second.kind == "atom" and second.value == "true" else self.point(Goals(
                        self, conjunction(second), barrier, after), environment, "else")
                    alternative = Alternative(other, environment)
                chosen = Goals(self, conjunction(first), barrier, after)
                if condition is None:
                    return chosen.emit(self, environment, Mode(alternative, mode.clean))
                return self.with_barrier(environment, lambda key, inner: Goals(
                    self, conjunction(condition), key, Commit(key, chosen, mode.clean)).emit(
                        self, inner, Mode(alternative, True)))
            return self.initialized(shared, environment, choose)
        return self.settled(mode, split)
