"""First-class continuations, for programs that capture one.

A program with `Capture` is put into continuation-passing style: a function
gets what follows its call as its first argument and ends with a call of it.
Those calls are tail calls, which never grow the stack, so a continuation is
an ordinary closure that can be called again. Deep recursion then uses the
heap instead of the stack.

Every variable of such a program needs a name of its own.

A function that cannot reach a capture, because it calls only operations and
functions of the same kind, keeps its direct form. A program without `Capture`
is not changed at all.
"""
from dataclasses import replace

from .terms import (
    Call, Capture, Delay, Field, Force, FreeNames, Global, Hole, If, Int, Join, Jump, Lambda, Let, LetRec, Make,
    Primitive, Raise, Spread, Stop, Switch, Try, Var, inert, parts, reachable, rebuild, subterms,
)

ATOMS = (Var, Int)


def captures(program):
    pending = [term for _, term in reachable(program)]
    while pending:
        term = pending.pop()
        if isinstance(term, Capture):
            return True
        pending.extend(parts(term))
    return False


def with_continuations(program):
    return Conversion(program).run() if captures(program) else program


class Following:
    """What happens to a value next: a named function, or code to build around the value."""

    def __init__(self, name=None, build=None):
        self.name, self.build = name, build

    def of(self, value):
        return Call(Var(self.name), (value,)) if self.name is not None else self.build(value)


class Conversion:
    def __init__(self, program):
        self.program = replace(program, definitions=reachable(program))
        self.free = FreeNames()
        self.serial = 0
        self.arity = {}     # direct function -> its parameter count, or None with a list of the rest
        self.known = {}     # id of a term -> whether it is direct
        self.kept = []
        self.wrapped = {}   # direct global function -> its form that takes a continuation
        self.cells = set()  # global values, which the continuation of an earlier definition stores

    def fresh(self, name):
        self.serial += 1
        return name + "'" + str(self.serial)

    # Which terms need no continuation ------------------------------------

    def is_direct(self, term):
        found = self.known.get(id(term))
        if found is None:
            found = self.known[id(term)] = self.find_direct(term)
            self.kept.append(term)
        return found

    def find_direct(self, term):
        if isinstance(term, Hole):
            return self.is_direct(term.term)
        if isinstance(term, Lambda):
            return True  # Only the function value; its body is converted on its own.
        if isinstance(term, (Capture, Spread)):
            return False
        if isinstance(term, (Try, Force, Delay)):
            raise ValueError(f"{type(term).__name__} has no form with a continuation")
        if any(isinstance(name, tuple) for name in self.free.of(term)):
            return False  # A jump to a join point that may become a function.
        if isinstance(term, Call):
            return self.calls_directly(term) and all(self.is_direct(item) for item in term.arguments)
        if isinstance(term, Let):
            if isinstance(term.value, Lambda):
                self.decide([(term.name, term.value)], term.body)
            return self.is_direct(term.value) and self.is_direct(term.body)
        if isinstance(term, LetRec):
            self.decide(term.bindings, term.body)
            return self.is_direct(term.body)
        if isinstance(term, Join):
            return self.inside(term.handler) and self.inside(term.body)
        return all(self.is_direct(item) for item in subterms(term))

    def inside(self, term):
        """Whether a part of a join point is direct. Its jumps stay inside a direct one."""
        if isinstance(term, Jump):
            return all(self.is_direct(item) for item in term.arguments)
        if not any(isinstance(name, tuple) for name in self.free.of(term)):
            return self.is_direct(term)
        if isinstance(term, Let) and isinstance(term.value, Lambda):
            self.decide([(term.name, term.value)], term.body)
        elif isinstance(term, LetRec):
            self.decide(term.bindings, term.body)
            return self.inside(term.body)
        elif isinstance(term, Call):
            return self.calls_directly(term) and all(self.inside(item) for item in term.arguments)
        elif isinstance(term, Capture):
            return False
        return all(self.inside(item) for item in parts(term) if not isinstance(item, Lambda))

    def calls_directly(self, term):
        name = term.function.name if isinstance(term.function, (Var, Global)) else None
        key = ("global", name) if isinstance(term.function, Global) else name
        if key not in self.arity:
            return False
        count, rest = self.arity[key]
        return len(term.arguments) >= count - 1 if rest else len(term.arguments) == count

    def decide(self, bindings, body):
        """Functions that are only called, by direct code, keep their direct form."""
        names = [name for name, _ in bindings]
        if any(name in self.arity for name in names) or not all(isinstance(item, Lambda) for _, item in bindings):
            return
        if not all(self.only_called(set(names), item) for item in [body, *(value.body for _, value in bindings)]):
            return
        self.assume({name: value for name, value in bindings})

    def assume(self, functions):
        """Take the functions for direct ones and drop those that turn out not to be."""
        arity, known = self.arity, self.known
        while True:
            # What was found under a wrong assumption, also about inner functions, is forgotten.
            self.arity = {**arity, **{name: (len(value.parameters), value.rest) for name, value in functions.items()}}
            self.known = dict(known)
            right = {name: value for name, value in functions.items() if self.is_direct(value.body)}
            if len(right) == len(functions):
                return
            functions = right

    def only_called(self, names, term):
        if not names & self.free.of(term):
            return True
        if isinstance(term, Var):
            return False
        if isinstance(term, Call) and isinstance(term.function, Var):
            return all(self.only_called(names, item) for item in term.arguments)
        return all(self.only_called(names, item) for item in parts(term))

    # Direct terms --------------------------------------------------------

    def rewrite(self, term):
        """A direct term, whose function values take continuations."""
        if isinstance(term, Lambda):
            return self.function(term)
        if isinstance(term, Global):
            return self.global_value(term.name)
        if isinstance(term, Call):
            function = term.function
            if isinstance(function, Global):
                return Call(function, tuple(self.rewrite(item) for item in term.arguments))
        if isinstance(term, Let) and isinstance(term.value, Lambda):
            return Let(term.name, self.local(term.name, term.value), self.rewrite(term.body))
        if isinstance(term, LetRec):
            return LetRec(tuple((name, self.local(name, value)) for name, value in term.bindings),
                          self.rewrite(term.body))
        return rebuild(term, self.rewrite)

    def local(self, name, value):
        if name in self.arity:
            return Lambda(value.parameters, self.rewrite(value.body), value.name, value.rest)
        return self.function(value)

    def global_value(self, name):
        if name in self.cells:
            return Field(Global(name), 0)
        if ("global", name) in self.arity:
            if name not in self.wrapped:
                self.wrapped[name] = name + "'"
            return Global(self.wrapped[name])
        return Global(name)

    def function(self, term):
        name = self.fresh("next")
        return Lambda((name, *term.parameters), self.convert(term.body, Following(name)), term.name, term.rest)

    # Conversion ----------------------------------------------------------

    def named(self, following, build):
        """`build` may use the continuation several times."""
        if following.name is not None:
            return build(following)
        name, value = self.fresh("next"), self.fresh("value")
        return Let(name, Lambda((value,), following.build(Var(value)), "next"), build(Following(name)))

    def sequence(self, terms, build):
        """Evaluate from left to right, then build a term from the values."""
        values, terms = [], list(terms)

        def step(index):
            if index == len(terms):
                return build(values)
            term = terms[index]
            if isinstance(term, ATOMS):
                values.append(term)
                return step(index + 1)
            if self.is_direct(term):
                # A value that nothing can change may be made later.
                if isinstance(term, (Global, Lambda)) or all(isinstance(item, ATOMS) or inert(item)
                                                            for item in terms[index + 1:]):
                    values.append(self.rewrite(term))
                    return step(index + 1)
            return self.convert(term, Following(build=keep(index)))

        def keep(index):
            def bound(value):
                if isinstance(value, ATOMS):
                    values.append(value)
                    return step(index + 1)
                name = self.fresh("operand")
                values.append(Var(name))
                return Let(name, value, step(index + 1))
            return bound
        return step(0)

    def convert(self, term, following):
        """Evaluate a term and pass its value on."""
        if isinstance(term, Hole):
            return self.convert(term.term, following)
        if isinstance(term, Jump):
            return self.sequence(term.arguments, lambda values: Call(Var(term.name), tuple(values)))
        if self.is_direct(term):
            return following.of(self.rewrite(term))
        if isinstance(term, Let):
            if isinstance(term.value, Lambda):
                return Let(term.name, self.local(term.name, term.value), self.convert(term.body, following))
            return self.convert(term.value, Following(
                build=lambda value: Let(term.name, value, self.convert(term.body, following))))
        if isinstance(term, LetRec):
            return LetRec(tuple((name, self.local(name, value)) for name, value in term.bindings),
                          self.convert(term.body, following))
        if isinstance(term, Raise):
            return self.sequence((term.value,), lambda values: Raise(*values))
        if isinstance(term, Stop):
            return term
        if isinstance(term, Call):
            if self.calls_directly(term):
                return self.sequence(term.arguments, lambda values: following.of(Call(term.function, tuple(values))))
            return self.named(following, lambda following: self.sequence(
                (term.function, *term.arguments),
                lambda values: Call(values[0], (Var(following.name), *values[1:]))))
        if isinstance(term, Spread):
            return self.named(following, lambda following: self.sequence(
                (term.function, term.list),
                lambda values: Spread(values[0], Make(self.program.pair, (Var(following.name), values[1])))))
        if isinstance(term, Capture):
            value, ignored = self.fresh("value"), self.fresh("next")
            return self.named(following, lambda following: Let(
                term.name, Lambda((ignored, value), Call(Var(following.name), (Var(value),)), "continuation"),
                self.convert(term.body, following)))
        if isinstance(term, If):
            return self.named(following, lambda following: self.sequence((term.test,), lambda values: If(
                values[0], self.convert(term.yes, following), self.convert(term.no, following))))
        if isinstance(term, Switch):
            return self.named(following, lambda following: self.sequence((term.subject,), lambda values: Switch(
                values[0], tuple((key, self.convert(body, following)) for key, body in term.cases),
                None if term.default is None else self.convert(term.default, following))))
        if isinstance(term, Join):
            return self.named(following, lambda following: Let(
                term.name, Lambda(term.parameters, self.convert(term.handler, following), term.name),
                self.convert(term.body, following)))
        if isinstance(term, Make):
            return self.sequence(term.fields, lambda values: following.of(Make(term.tag, tuple(values))))
        if isinstance(term, Primitive):
            return self.sequence(term.arguments, lambda values: following.of(Primitive(term.name, tuple(values))))
        if isinstance(term, Field):
            return self.sequence((term.value,), lambda values: following.of(Field(values[0], term.index)))
        raise TypeError(f"no conversion for {type(term).__name__}")

    # Programs ------------------------------------------------------------

    def run(self):
        """One chain of steps, so a continuation includes the rest of the program."""
        functions = {("global", name): term for name, term in self.program.definitions if isinstance(term, Lambda)}
        self.assume(functions)
        steps, definitions = [], []
        for name, term in self.program.definitions:
            if name is not None and not isinstance(term, Lambda) and not inert(term):
                self.cells.add(name)
                definitions.append((name, Make(0, (Int(0),))))
        for name, term in self.program.definitions:
            if isinstance(term, Lambda):
                direct = ("global", name) in self.arity
                definitions.append((name, Lambda(term.parameters, self.rewrite(term.body), term.name, term.rest)
                                    if direct else self.function(term)))
            elif name is not None and name not in self.cells:
                definitions.append((name, rebuild(term, self.rewrite)))
            else:
                steps.append((name, term))
        names = [f"step'{index}" for index in range(len(steps) + 1)]
        for index, (name, term) in enumerate(steps):
            following = Call(Global(names[index + 1]), ())

            def store(value, name=name, following=following):
                if name is not None:
                    value = Primitive("assign_field", (Global(name), Int(0), value))
                return Let("_", value, following)
            definitions.append((names[index], Lambda((), self.convert(term, Following(build=store)), "step")))
        definitions.append((names[-1], Lambda((), Int(0), "step")))
        for name, wrapper in self.wrapped.items():
            definitions.append((wrapper, self.wrapper(name, functions["global", name])))
        definitions.append((None, Call(Global(names[0]), ())))
        return replace(self.program, definitions=tuple(definitions))

    def wrapper(self, name, term):
        """The value of a direct function: it passes its result to a continuation."""
        if term.rest:
            return self.function(term)
        parameters = tuple(self.fresh("argument") for _ in term.parameters)
        values = tuple(Var(item) for item in parameters)
        return Lambda(("next", *parameters), Call(Var("next"), (Call(Global(name), values),)), name, term.rest)
