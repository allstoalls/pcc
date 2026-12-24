"""Core programs to terms of the functional layer.

`strict(core)` is a term for the value itself, `lazy(core)` one that may be a
suspension. A function returns a value. It takes the arguments that it surely
needs as values, and callers compute them first; a function that is used as
data has a second entry which accepts suspensions.
"""
from pcc.ir.functional import (
    Call, Delay, Field, Float, Force, Global, If, Int, Join, Jump, Lambda, Let, LetRec, Make, Primitive, Raise, Text, Try,
    Var,
)
from pcc.ir.functional.matching import Any, Bind, Check, Clause, Constant, Construct, Evaluated, Matching

from ..source_tree import SourceError
from .core import (
    Abstraction, Apply, Bang, Binder, Bindings, Build, Bytes, Choice, Deconstruct, Equals, Failure, Fall, Match, Named, Number,
    Operation, SUSPENDED, Selection, Sequence, String, Test, Variable, Wildcard,
)
from .simplifier import DICTIONARY, LIMIT, Real, Simplifier, children, falls, head_and_arguments
from .strictness import Strictness, evaluated_name, refutable

QUICK = frozenset(["add", "subtract", "multiply", "equal", "not_equal", "less", "less_equal", "greater", "greater_equal"])
OPEN = " open"  # The entry of a function that accepts suspensions.


class Lowering:
    def __init__(self, simplifier, basis):
        self.simplifier, self.basis = simplifier, basis
        self.instances = simplifier.instances
        self.constants = {}  # Known dictionaries: key to the name of a global value.
        self.constant_definitions = []
        self.serial = 0
        self.matching = Matching(self.fresh, lazy=True)
        self.names = {}  # Core variable: the term variable that holds its value.
        self.open_uses = set()

    def fresh(self, name):
        self.serial += 1
        return name.split(".", 1)[0] + "_" + str(self.serial)

    # The reachable program ------------------------------------------------

    def program(self, entry):
        """The definitions that `entry` needs, as (name, term) pairs."""
        reached, pending = {}, [Named(entry), *(Named(self.basis[name].name) for name in ("patternFailed", "unpack"))]
        while pending:
            item = pending.pop()
            if isinstance(item, Named) and item.name not in reached:
                if item.name in self.instances:
                    reached[item.name] = None
                    entry = self.instances[item.name]
                    pending.extend(entry.methods)
                    pending.extend(self.simplifier.simplify(parent, {}) for parent in entry.supers)
                else:
                    reached[item.name] = found = self.simplifier.definition(item.name)
                    pending.append(found)
            pending.extend(child for child, _ in children(item))
        self.definitions = {name: core for name, core in reached.items() if core is not None}
        self.strictness = Strictness(self.definitions)
        functions, values = [], []
        for name, core in self.definitions.items():
            if isinstance(core, Abstraction):
                functions.append((name, self.function(name, core)))
            else:
                values.append((name, Delay(self.strict(core))))
        for name in reached:
            if name in self.instances and self.instances[name].parameters:
                functions.append((name, self.open_dictionary(self.instances[name])))
        for name in self.definitions:
            if name in self.open_uses:
                functions.append((name + OPEN, self.entry(name, Global(name))))
        return (*functions, *self.constant_definitions, *values)

    def flags(self, name):
        found = self.strictness.functions.get(name)
        return found[0] if found else ()

    def needs_entry(self, name):
        """Whether a caller that knows nothing must use the open entry."""
        core = self.parameters_of.get(name) if name in self.parameters_of else None
        return any(flag and not evaluated_name(item) for flag, item in zip(self.flags(name), core or ()))

    @property
    def parameters_of(self):
        found = self.__dict__.get("_parameters")
        if found is None:
            found = self._parameters = {
                name: core.parameters for name, core in self.definitions.items() if isinstance(core, Abstraction)}
        return found

    def function(self, name, core):
        for flag, item in zip(self.flags(name), core.parameters):
            if flag:
                self.settle(item, item)
        return Lambda(core.parameters, self.strict(core.body), name)

    def entry(self, name, target):
        parameters = self.parameters_of[name]
        names = tuple(self.fresh(item) for item in parameters)
        return Lambda(names, Call(target, tuple(
            Force(Var(item)) if flag and not evaluated_name(old) else Var(item)
            for item, old, flag in zip(names, parameters, self.flags(name)))), name)

    def settle(self, name, term_name):
        """The variable has a value, held by a variable of the term."""
        self.names[name] = term_name
        self.matching.settled.add(term_name)

    # Dictionaries ---------------------------------------------------------

    def method(self, core):
        return self.lazy(core)

    def open_dictionary(self, entry):
        """A function from the dictionaries of the context to the one of the instance."""
        names = {name: Variable(name) for name in entry.parameters}
        supers = [self.dictionary(self.simplifier.simplify(parent, names)) for parent in entry.supers]
        return Lambda(entry.parameters, Make(0, (
            *map(self.method, entry.methods), *supers, *(Var(name) for name in entry.parameters))), entry.instance.name)

    def dictionary(self, core):
        key = self.simplifier.closed(core)
        if key is None:
            if isinstance(core, Variable):
                return Var(core.name)
            if isinstance(core, Selection):
                return Field(self.dictionary(core.dictionary), core.index)
            if isinstance(core, Abstraction):
                return Lambda(core.parameters, self.dictionary(core.body), "dictionary")
            head, arguments = head_and_arguments(core)
            function = Global(head.name) if isinstance(head, Named) else self.dictionary(head)
            return Call(function, tuple(map(self.dictionary, arguments)))
        if key not in self.constants:
            head, arguments = head_and_arguments(core)
            entry = self.instances[head.name]
            names = dict(zip(entry.parameters, arguments))
            self.constants[key] = "dictionary " + key
            supers = [self.dictionary(self.simplifier.simplify(parent, names)) for parent in entry.supers]
            given = [self.dictionary(item) for item in arguments]
            self.constant_definitions.append((self.constants[key], Make(0, (
                *map(self.method, entry.methods), *supers, *given))))
        return Global(self.constants[key])

    def is_dictionary(self, core):
        if isinstance(core, Abstraction):
            return core.parameters[0].startswith(DICTIONARY) and self.is_dictionary(core.body)
        while isinstance(core, Selection):
            core = head_and_arguments(core.dictionary)[0]
        head, _ = head_and_arguments(core)
        return isinstance(head, Variable) and head.name.startswith(DICTIONARY) and head is core or \
            isinstance(head, Named) and head.name in self.instances

    # Terms ----------------------------------------------------------------

    def strict(self, core, fail=None):
        return getattr(self, "strict_" + type(core).__name__.lower())(core, fail)

    def value_of(self, name):
        """The variable when its value is known, else None."""
        found = self.names.get(name)
        return found if found is not None else name if evaluated_name(name) else None

    def strict_variable(self, core, fail):
        found = self.value_of(core.name)
        if found is not None:
            return Var(found)
        if core.name in self.parameters_of:
            return self.lazy(core)
        return Force(Var(core.name))

    def strict_named(self, core, fail):
        if core.name in self.instances:
            return self.dictionary(core)
        if core.name in self.parameters_of:
            return self.lazy(core)
        return Force(Global(core.name))

    def strict_number(self, core, fail):
        if -LIMIT <= core.value < LIMIT:
            return Int(core.value)
        return Primitive("wide_join", (Int(core.value >> 32), Int(core.value & 0xFFFFFFFF)))

    def strict_real(self, core, fail):
        return Float(core.value)

    def strict_string(self, core, fail):
        if not core.text:
            return Int(0)
        return Call(Global(self.basis["unpack"].name), (Text(core.text.encode("utf-8", "surrogatepass")), Int(0)))

    def strict_bytes(self, core, fail):
        return Primitive("text_address", (Text(core.data),))

    def strict_abstraction(self, core, fail):
        return Lambda(core.parameters, self.strict(core.body))

    def strict_apply(self, core, fail):
        head, arguments = core.function, core.arguments
        if isinstance(head, (Variable, Named)) and head.name in self.parameters_of:
            flags = self.flags(head.name)
            target = Var(head.name) if isinstance(head, Variable) else Global(head.name)
            if len(arguments) >= len(flags):
                given = [self.strict(item) if index < len(flags) and flags[index] else self.lazy(item)
                         for index, item in enumerate(arguments)]
                return Call(target, tuple(given))
            return Call(self.lazy(head), tuple(map(self.lazy, arguments)))
        if self.is_dictionary(core):
            return self.dictionary(core)
        return Call(self.strict(head), tuple(map(self.lazy, arguments)))

    def strict_selection(self, core, fail):
        return Field(self.dictionary(core.dictionary), core.index)

    def strict_build(self, core, fail):
        info = core.constructor
        if info.key[0] == "int":
            return Int(info.key[1])
        flags = (False,) * len(info.context) + info.strict
        return Make(info.key[1], tuple(
            self.strict(item) if flag else self.lazy(item) for flag, item in zip(flags, core.arguments)))

    def strict_operation(self, core, fail):
        if core.name == "raise":
            return Raise(self.lazy(core.arguments[0]))
        if core.name == "catch":
            (action, handler), world = core.arguments, Number(0)
            error = self.fresh("error")
            return Try(self.strict(Apply(action, (world,))), error, self.strict(Apply(handler, (Variable(error), world))))
        kept = SUSPENDED.get(core.name)
        operands = tuple(self.lazy(item) if index == kept else self.strict(item)
                         for index, item in enumerate(core.arguments))
        if core.name == "read_field":
            return Make(0, (Primitive("field_at", operands),))
        return Primitive(core.name, operands)

    def strict_sequence(self, core, fail):
        name = self.fresh("unused")
        if isinstance(core.first, Variable) and self.value_of(core.first.name) is None \
                and core.first.name not in self.parameters_of:
            old = self.names.get(core.first.name)
            first = self.strict(core.first)
            self.settle(core.first.name, name)
            second = self.strict(core.second, fail)
            self.forget(core.first.name, old)
            return Let(name, first, second)
        return Let(name, self.strict(core.first), self.strict(core.second, fail))

    def forget(self, name, old):
        if old is None:
            self.names.pop(name, None)
        else:
            self.names[name] = old

    def strict_test(self, core, fail):
        return If(self.strict(core.condition), self.strict(core.yes, fail), self.strict(core.no, fail))

    def strict_fall(self, core, fail):
        if fail is None:
            return self.strict_failure(Failure("Non-exhaustive patterns"), None)
        return Jump(fail)

    def strict_missing(self, core, fail):
        raise SourceError(core.position, core.message, code="haskell.unsupported." + core.code)

    def strict_failure(self, core, fail):
        return self.strict_apply(Apply(Named(self.basis["patternFailed"].name), (String(core.message),)), None)

    def strict_choice(self, core, fail):
        label = self.fresh("next")
        first = self.strict(core.first, label)
        return Join(label, (), self.strict(core.second, fail), first)

    # Matching -------------------------------------------------------------

    def strict_match(self, core, fail):
        first, names, wrap, saved = core.clauses[0][0], [], [], []
        certain = True
        for subject, pattern in zip(core.subjects, first):
            certain = certain and (refutable(pattern) or isinstance(pattern, (Binder, Wildcard)))
            force = certain and refutable(pattern)
            name = self.value_of(subject.name) if isinstance(subject, Variable) else None
            if name is None:
                if isinstance(subject, Variable) and not force and subject.name not in self.parameters_of:
                    name = subject.name
                else:
                    name = self.fresh("subject")
                    wrap.append((name, self.strict(subject) if force else self.lazy(subject)))
                    if force:
                        self.matching.settled.add(name)
                        if isinstance(subject, Variable):
                            saved.append((subject.name, self.names.get(subject.name)))
                            self.settle(subject.name, name)
            names.append(name)
            if force and not self.only_constructor(pattern):
                certain = False
        result = self.rows(names, core.clauses, fail)
        for name, old in saved:
            self.forget(name, old)
        for name, term in reversed(wrap):
            result = Let(name, term, result)
        return result

    @staticmethod
    def only_constructor(pattern):
        while isinstance(pattern, (Binder, Bang)):
            pattern = pattern.pattern
        return isinstance(pattern, Wildcard) or isinstance(pattern, Deconstruct) \
            and len(pattern.constructor.data.constructors) == 1 and not any(map(refutable, pattern.fields))

    def rows(self, names, clauses, fail):
        """Clauses up to the first that can fall through go into one decision tree."""
        count = next((index + 1 for index, (_, body) in enumerate(clauses) if falls(body)), len(clauses))
        after = self.fresh("next") if count < len(clauses) else fail
        run = []
        for patterns, body in clauses[:count]:
            checked = tuple(self.pattern(item, name) for item, name in zip(patterns, names))
            run.append(Clause(checked, self.strict(body, after)))
        failure = self.strict_fall(None, after)
        result = self.matching.compile(names, run, failure)
        if count < len(clauses):
            result = Join(after, (), self.rows(names, clauses[count:], fail), result)
        return result

    def pattern(self, pattern, subject=None):
        """The pattern for shared matching. `subject` names a value that is known already."""
        if isinstance(pattern, Wildcard):
            return Any()
        if isinstance(pattern, Binder):
            if refutable(pattern) or subject in self.matching.settled:
                self.settle(pattern.name, pattern.name)
            return Bind(pattern.name, self.pattern(pattern.pattern, subject))
        if isinstance(pattern, Bang):
            inner, names = pattern.pattern, []
            while isinstance(inner, (Bang, Binder)):
                if isinstance(inner, Binder):
                    self.settle(inner.name, inner.name)
                    names.append(inner.name)
                inner = inner.pattern
            found = Evaluated() if isinstance(inner, Wildcard) else self.pattern(inner, subject)
            for name in reversed(names):
                found = Bind(name, found)
            return found
        if isinstance(pattern, Equals):
            if pattern.equal is None:
                return Constant(("int", pattern.literal.value))
            test = pattern.equal
            return Check(lambda value: self.equality(test, value))
        info = pattern.constructor
        total = len(info.data.constructors)
        if info.key[0] == "int":
            return Constant(info.key, total)
        for item, strict in zip(pattern.fields, info.strict):
            while strict and isinstance(item, Binder):
                self.settle(item.name, item.name)
                item = item.pattern
        return Construct(info.key[1], (*map(Bind, pattern.dictionaries), *map(self.pattern, pattern.fields)), total)

    def equality(self, test, value):
        self.settle(test.parameters[0], value.name)
        return self.strict(test.body)

    # Local definitions ----------------------------------------------------

    def strict_bindings(self, core, fail):
        functions = [(name, value) for name, value in core.values if isinstance(value, Abstraction)]
        for name, value in functions:
            self.parameters_of[name] = value.parameters
        if not functions and len(core.values) == 1:
            (name, value), = core.values
            if self.strictness.early.get(name):
                term = self.strict(value)
                self.settle(name, name)
                return Let(name, term, self.strict(core.body, fail))
            if name not in _mentioned(value):
                if self.is_value(value):
                    self.settle(name, name)
                return Let(name, self.lazy(value), self.strict(core.body, fail))
        bindings = [(name, self.function(name, value) if isinstance(value, Abstraction) else Delay(self.strict(value)))
                    for name, value in core.values]
        body = self.strict(core.body, fail)
        for name, _ in functions:
            if name in self.open_uses:
                bindings.append((name + OPEN, self.entry(name, Var(name))))
        return LetRec(tuple(bindings), body)

    @staticmethod
    def is_value(core):
        return isinstance(core, (Number, Real)) or isinstance(core, Build) and not any(core.constructor.strict)

    # Suspended terms -------------------------------------------------------

    def lazy(self, core):
        if isinstance(core, Variable):
            if core.name in self.parameters_of:
                return Var(self.entry_name(core.name))
            return Var(self.names.get(core.name, core.name))
        if isinstance(core, Named):
            if core.name in self.instances:
                return self.dictionary(core)
            return Global(self.entry_name(core.name) if core.name in self.parameters_of else core.name)
        if isinstance(core, (Number, Real, Bytes, Abstraction, Selection)) or self.is_dictionary(core) \
                or isinstance(core, String) and not core.text:
            return self.strict(core)
        if isinstance(core, Build):
            flags = (False,) * len(core.constructor.context) + core.constructor.strict
            if all(not flag or self.is_ready(item) for flag, item in zip(flags, core.arguments)):
                return self.strict(core)
        if isinstance(core, Operation) and core.name in QUICK and all(map(self.is_ready, core.arguments)):
            return self.strict(core)
        if isinstance(core, Apply) and isinstance(core.function, (Variable, Named)) \
                and len(core.arguments) < len(self.parameters_of.get(core.function.name, ())):
            return self.strict(core)
        return Delay(self.strict(core))

    def entry_name(self, name):
        if self.needs_entry(name):
            self.open_uses.add(name)
            return name + OPEN
        return name

    def is_ready(self, core):
        """Whether the value exists already."""
        return isinstance(core, (Number, Real)) or isinstance(core, Variable) and self.value_of(core.name) is not None \
            or isinstance(core, Build) and core.constructor.key[0] == "int"


def _mentioned(core):
    from .simplifier import uses_of
    return uses_of(core)


def lower(definitions, dictionaries, basis, without_states, entry):
    simplifier = Simplifier(definitions, dictionaries, basis, without_states)
    return Lowering(simplifier, basis).program(entry)
