"""Known dictionaries, small functions and known constructors, before lowering.

An overloaded function that is called with known dictionaries gets a copy for
them, so arithmetic on Int is arithmetic and not a search in a dictionary.
Small functions are expanded at their calls. An `IO` action that a function
returns takes the state of the world as one more parameter of the function,
which turns a `do` block into a sequence.

Every binder gets a new name when it is copied, so names stay unique.
"""
import struct

from ..inference import prune
from .core import (
    Abstraction, Apply, Bang, Binder, Bindings, Build, Bytes, Choice, Core, Deconstruct, Equals, Evidence, Failure, Fall,
    Literal, Match, Method, Named, Number, Occurrence, Operation, Selection, Sequence, String, Test, Variable, View,
    Wildcard, bound_names, components,
)
from .types import DOUBLE, FLOAT, INT, INTEGER, is_state, same

DICTIONARY, WORLD = "dictionary.", "world."
SMALL = 14
MANY = 1000
LIMIT, WIDE = 1 << 62, 1 << 63


class Real(Core):
    __slots__ = ("value",)

    def __init__(self, value):
        self.value = value


class Suspended:
    """An argument that is simplified where it is used.

    `expanding` belongs to the place where it was written: an argument is no part of the function it is given to.
    """
    __slots__ = ("core", "env", "expanding")

    def __init__(self, core, env, expanding):
        self.core, self.env, self.expanding = core, env, expanding


class Overloaded:
    """A local function with dictionary parameters, copied for each set of them."""
    __slots__ = ("name", "core", "count", "visible", "copies", "pending")

    def __init__(self, name, core, count, visible):
        self.name, self.core, self.count, self.visible = name, core, count, visible
        self.copies, self.pending = {}, []


def children(core):
    """The direct parts of a term, with whether each is inside of a function."""
    if isinstance(core, Apply):
        return [(core.function, False), *((item, False) for item in core.arguments)]
    if isinstance(core, Abstraction):
        return [(core.body, True)]
    if isinstance(core, Bindings):
        return [*((value, False) for _, value in core.values), (core.body, False)]
    if isinstance(core, Test):
        return [(core.condition, False), (core.yes, False), (core.no, False)]
    if isinstance(core, Match):
        result = [(item, False) for item in core.subjects]
        for patterns, body in core.clauses:
            for pattern in patterns:
                result.extend((item, True) for item in pattern_terms(pattern))
            result.append((body, False))
        return result
    if isinstance(core, Choice) or isinstance(core, Sequence):
        return [(core.first, False), (core.second, False)]
    if isinstance(core, (Build, Operation)):
        return [(item, False) for item in core.arguments]
    if isinstance(core, Selection):
        return [(core.dictionary, False)]
    if isinstance(core, Method):
        return [(core.evidence, False)]
    if isinstance(core, Evidence):
        return [(core.solution, False)]
    if isinstance(core, Occurrence):
        return [(core.value, False), *((Variable(name), False) for name in core.group.parameters)]
    if isinstance(core, Literal):
        return [(core.convert, False)]
    return []


def pattern_terms(pattern):
    """The expressions inside of a pattern."""
    if isinstance(pattern, Deconstruct):
        return [item for field in pattern.fields for item in pattern_terms(field)]
    if isinstance(pattern, (Binder, Bang)):
        return pattern_terms(pattern.pattern)
    if isinstance(pattern, View):
        return [pattern.function, *pattern_terms(pattern.pattern)]
    if isinstance(pattern, Equals):
        return [pattern.literal] + ([] if pattern.equal is None else [pattern.equal])
    return []


def uses_of(core):
    """How often each variable is mentioned; a mention inside of a function counts as `MANY`."""
    counts, pending = {}, [(core, 1)]
    while pending:
        item, weight = pending.pop()
        if isinstance(item, Variable):
            counts[item.name] = counts.get(item.name, 0) + weight
        for child, inside in children(item):
            pending.append((child, MANY if inside else weight))
    return counts


def uses_within(core):
    """What `uses_of` gives for `core`, for the body of each function inside and for each `Bindings`, in one pass.

    Returns the counts, and the terms they hold for. Each name has one binder, so one table is enough. It counts
    a mention as `MANY` when a function lies between it and the binder.
    """
    counts, places, depths, pending = {}, [core], {}, [(core, 0)]
    while pending:
        item, depth = pending.pop()
        if isinstance(item, Variable):
            counts[item.name] = counts.get(item.name, 0) + (1 if depths.get(item.name, 0) == depth else MANY)
            continue
        if isinstance(item, Abstraction):
            places.append(item.body)
            depths.update(dict.fromkeys(item.parameters, depth + 1))
        elif isinstance(item, Bindings):
            places.append(item)
            depths.update((name, depth) for name, _ in item.values)
        for child, inside in children(item):
            pending.append((child, depth + inside))
    return counts, places


def size_of(core, limit):
    """The number of nodes, counted up to a limit."""
    total, pending = 0, [core]
    while pending and total <= limit:
        item = pending.pop()
        total += 0 if isinstance(item, (Variable, Fall)) else 1
        pending.extend(child for child, _ in children(item))
    return total


def is_atomic(core):
    return isinstance(core, (Variable, Named, Number, Real)) or isinstance(core, Build) and not core.arguments


def is_evaluated(core):
    return isinstance(core, (Number, Real, Build, Bytes, Abstraction, String)) \
        or isinstance(core, Variable) and core.name.startswith(WORLD)


def head_and_arguments(core):
    return (core.function, core.arguments) if isinstance(core, Apply) else (core, ())


class Simplifier:
    def __init__(self, definitions, dictionaries, basis, without_states):
        self.without_states = without_states  # The constructor of what is left of an unboxed tuple.
        self.originals = {name: flat(core) for name, core in definitions}
        self.environments = {}  # The dictionaries of a copy, for its original term.
        self.instances = {item.instance.name: item for item in dictionaries}
        self.basis = basis
        self.done, self.active = {}, set()
        self.expanding = ()  # Functions whose calls are being expanded, so that functions that call each other end.
        self.uses = {}
        self.serial = 0
        self.kept = []  # Terms whose identity is a key of `uses`.

    def fresh(self, name):
        self.serial += 1
        return name.split(".", 1)[0] + "." + str(self.serial)

    # Top-level definitions ------------------------------------------------

    def definition(self, name):
        """The simplified definition, or None while it is being made."""
        if name in self.done:
            return self.done[name]
        if name in self.active:
            return None
        self.active.add(name)
        outer, self.expanding = self.expanding, ()
        result = self.function(self.simplify(self.originals[name], {}))
        self.expanding = outer
        self.active.discard(name)
        self.done[name] = result
        return result

    def count_uses(self, core):
        found = self.uses.get(id(core))
        if found is None:
            found, places = uses_within(core)
            self.uses.update((id(item), found) for item in places)
            self.kept.append(core)
        return found

    def function(self, core):
        """Give a function that returns an action the parameter for the world."""
        body = core.body if isinstance(core, Abstraction) else core
        if not self.is_action(body):
            return core
        world = self.fresh("world")
        body = self.simplify(body, {}, [Variable(world)])
        return Abstraction((*(core.parameters if isinstance(core, Abstraction) else ()), world), body)

    def is_action(self, core):
        """Whether the value only waits for the world."""
        while True:
            if isinstance(core, (Bindings,)):
                core = core.body
            elif isinstance(core, Sequence):
                core = core.second
            elif isinstance(core, Test):
                return self.is_action(core.yes) or self.is_action(core.no)
            elif isinstance(core, Choice):
                return self.is_action(core.first) or self.is_action(core.second)
            elif isinstance(core, Match):
                return any(self.is_action(body) for _, body in core.clauses)
            elif isinstance(core, Abstraction):
                return len(core.parameters) == 1 and core.parameters[0].startswith(WORLD)
            else:
                break
        head, arguments = head_and_arguments(core)
        if not isinstance(head, Named) or head.name in self.instances:
            return False
        found = self.definition(head.name)
        return isinstance(found, Abstraction) and found.parameters[-1].startswith(WORLD) \
            and len(arguments) == len(found.parameters) - 1

    def closed(self, core):
        """The key of a dictionary that depends on no variable, else None."""
        head, arguments = head_and_arguments(core)
        if not isinstance(head, Named) or head.name not in self.instances:
            return None
        keys = [self.closed(item) for item in arguments]
        if None in keys:
            return None
        return head.name if not keys else head.name + "(" + ",".join(keys) + ")"

    def field(self, dictionary, index):
        """A field of a known instance's dictionary."""
        head, arguments = head_and_arguments(dictionary)
        entry = self.instances[head.name]
        if index < len(entry.methods):
            return entry.methods[index]
        index -= len(entry.methods)
        if index < len(entry.supers):
            return self.simplify(entry.supers[index], dict(zip(entry.parameters, arguments)))
        return arguments[index - len(entry.supers)]

    # Terms ----------------------------------------------------------------

    def value(self, item):
        return self.resume(item, ()) if isinstance(item, Suspended) else item

    def resume(self, item, arguments):
        if is_atomic(item.core):  # It can be used more than once, so that a function could be given to itself for ever.
            return self.simplify(item.core, item.env, arguments)
        outer, self.expanding = self.expanding, item.expanding
        result = self.simplify(item.core, item.env, arguments)
        self.expanding = outer
        return result

    def simplify(self, core, env, arguments=()):
        return getattr(self, "on_" + type(core).__name__.lower())(core, env, list(arguments))

    def applied(self, core, arguments):
        """A call of something that is already simple."""
        if not arguments:
            return core
        if isinstance(core, Abstraction):
            return self.expand(core, arguments, {})
        if isinstance(core, (Bindings, Test, Match, Choice, Sequence)):
            return self.simplify(core, {}, arguments)
        if isinstance(core, Failure):
            return core
        values = tuple(self.value(item) for item in arguments)
        head, given = head_and_arguments(core)
        return Apply(head, given + values)

    def on_variable(self, core, env, arguments):
        found = env.get(core.name, core)
        if found is core and core.name in self.originals:
            return self.on_named(Named(core.name), env, arguments)
        if isinstance(found, Overloaded):
            return self.overloaded(found, arguments)
        if isinstance(found, Suspended):
            return self.resume(found, arguments)
        if isinstance(found, Named):
            return self.on_named(found, env, arguments)
        return self.applied(found, arguments)

    def on_named(self, core, env, arguments):
        name = core.name
        if name in self.instances:
            return self.applied(core, arguments)
        original = self.originals[name]
        if isinstance(original, Abstraction) and arguments:
            count = 0
            while count < len(original.parameters) and original.parameters[count].startswith(DICTIONARY):
                count += 1
            if count and len(arguments) >= count:
                given = [self.value(item) for item in arguments[:count]]
                keys = [self.closed(item) for item in given]
                if None not in keys and sum(key.count("(") for key in keys) < 6:
                    return self.on_named(Named(self.special(name, original, count, given, keys)), env, arguments[count:])
                arguments = given + arguments[count:]
        found = self.definition(name)
        if found is not None and name not in self.expanding and self.is_small(name, found, len(arguments)):
            outer, self.expanding = self.expanding, (*self.expanding, name)
            result = self.expand(found, arguments, {}) if isinstance(found, Abstraction) else self.applied(found, arguments)
            self.expanding = outer
            return result
        return self.applied(Named(name), arguments)

    def special(self, name, original, count, given, keys):
        """The name of the copy of a function for known dictionaries."""
        new = name + " @" + ",".join(keys)
        if new not in self.originals:
            body = original.body if count == len(original.parameters) else \
                Abstraction(original.parameters[count:], original.body)
            self.originals[new] = body
            environment = {**self.environments.get(name, {}), **dict(zip(original.parameters, given))}
            self.environments[new] = environment
            self.active.add(new)
            self.done[new] = None
            outer, self.expanding = self.expanding, ()
            result = self.function(self.simplify(body, environment))
            self.expanding = outer
            self.active.discard(new)
            self.done[new] = result
        return new

    def is_small(self, name, core, count):
        if isinstance(core, Abstraction):
            if count < len(core.parameters):
                return False
            core = core.body
        elif is_atomic(core):
            return not (isinstance(core, Named) and core.name == name)
        else:
            return False
        if size_of(core, SMALL) > SMALL:
            return False
        pending = [core]
        while pending:
            item = pending.pop()
            if isinstance(item, Named) and item.name == name:
                return False
            pending.extend(child for child, _ in children(item))
        return True

    def expand(self, function, arguments, env):
        """Beta reduction. An argument used once moves to its place; others are bound."""
        uses, env, bound = self.count_uses(function.body), dict(env), []
        parameters = function.parameters
        for name, item in zip(parameters, arguments):
            count = uses.get(name, 0)
            if not count:
                continue
            core, scope = (item.core, item.env) if isinstance(item, Suspended) else (item, None)
            if isinstance(core, Variable) and scope is not None and core.name in scope:
                found = scope[core.name]
                if not isinstance(found, Overloaded):
                    item = found
                    core, scope = (found.core, found.env) if isinstance(found, Suspended) else (found, None)
            if count == 1 or isinstance(core, Abstraction) and count == MANY:
                env[name] = item
                continue
            simple = self.value(item)
            if is_atomic(simple) or name.startswith(DICTIONARY):
                env[name] = simple
                continue
            new = self.fresh(name)
            bound.append((new, simple))
            env[name] = Variable(new)
        if len(arguments) < len(parameters):
            rest = tuple(self.renamed(name, env) for name in parameters[len(arguments):])
            result = self.merged(rest, self.simplify(function.body, env))
        else:
            result = self.simplify(function.body, env, arguments[len(parameters):])
        for item in reversed(bound):
            result = Bindings((item,), result)
        return result

    def renamed(self, name, env):
        new = self.fresh(name)
        env[name] = Variable(new)
        return new

    @staticmethod
    def merged(parameters, body):
        if isinstance(body, Abstraction):
            return Abstraction(parameters + body.parameters, body.body)
        if isinstance(body, Choice) and isinstance(body.first, Abstraction):
            return Abstraction(parameters + body.first.parameters, body.first.body)
        return Abstraction(parameters, body)

    def on_abstraction(self, core, env, arguments):
        if arguments:
            return self.expand(core, arguments, env)
        env = dict(env)
        names = tuple(self.renamed(name, env) for name in core.parameters)
        return self.function(self.merged(names, self.simplify(core.body, env)))

    def on_apply(self, core, env, arguments):
        return self.simplify(core.function, env, [
            Suspended(item, env, self.expanding) for item in core.arguments] + arguments)

    def on_number(self, core, env, arguments):
        return core

    on_string = on_bytes = on_fall = on_failure = on_missing = on_real = on_number

    def on_literal(self, core, env, arguments):
        type_, value = prune(core.type), core.value
        whole = isinstance(value, int)
        if whole and (same(type_, INT) or same(type_, INTEGER)):
            return self.integer(value, same(type_, INT))
        if same(type_, DOUBLE) or same(type_, FLOAT):
            return Real(self.fraction(value) if same(type_, DOUBLE) else single(self.fraction(value)))
        if whole:
            return self.simplify(core.convert, env, [self.integer(value, False)])
        mantissa, base, exponent = value
        above, below = (mantissa * base ** exponent, 1) if exponent >= 0 else (mantissa, base ** -exponent)
        from math import gcd
        common = gcd(above, below)
        ratio = Build(self.basis[":%"].info, (self.integer(above // common, False), self.integer(below // common, False)))
        converted = self.simplify(core.convert, env, [ratio])
        head, _ = head_and_arguments(converted)
        if isinstance(head, Named) and head.name.endswith("Prelude.Double fromRational"):
            return Real(self.fraction(value))
        return converted

    @staticmethod
    def fraction(value):
        if isinstance(value, int):
            return float(value)
        mantissa, base, exponent = value
        from fractions import Fraction
        return float(Fraction(mantissa) * Fraction(base) ** exponent)

    def integer(self, value, wrap):
        if -LIMIT <= value < LIMIT:
            return Number(value)
        if wrap:
            return Number(_wrapped(value))
        return Apply(Named(self.basis["integerFromText"].name), (String(str(value)),))

    def on_evidence(self, core, env, arguments):
        return self.simplify(core.solution, env, arguments)

    def on_occurrence(self, core, env, arguments):
        return self.simplify(core.value, env, [
            Suspended(Variable(name), env, self.expanding) for name in core.group.parameters] + arguments)

    def on_selection(self, core, env, arguments):
        dictionary = self.simplify(core.dictionary, env)
        if isinstance(head_and_arguments(dictionary)[0], Named):
            found = self.field(dictionary, core.index)
            if isinstance(found, Named):
                return self.on_named(found, env, arguments)
            return self.applied(found, arguments)
        return self.applied(Selection(dictionary, core.index), arguments)

    def on_method(self, core, env, arguments):
        return self.on_selection(Selection(core.evidence, core.index), env, arguments)

    def on_build(self, core, env, arguments):
        if core.constructor.newtype:
            return self.simplify(core.arguments[0], env, arguments)
        values = tuple(self.simplify(item, env) for item in core.arguments)
        states = [is_state(type_) for type_ in core.types]
        if not any(states):
            return Build(core.constructor, values)
        result = Build(self.without_states(states.count(False)), tuple(
            value for value, state in zip(values, states) if not state))
        for value, state in zip(values, states):
            if state and not is_evaluated(value):
                result = Sequence(value, result)
        return result

    def on_operation(self, core, env, arguments):
        values = tuple(self.simplify(item, env) for item in core.arguments)
        if core.name == "coerce":
            return self.applied(values[0], arguments)
        if core.name == "seq":
            return self.on_sequence(Sequence(*values), {}, arguments)
        if len(values) == 2 and all(isinstance(item, Number) for item in values) and core.name in FOLDED:
            return Number(FOLDED[core.name](values[0].value, values[1].value))
        if core.name == "is_integer" and isinstance(values[0], Number) and -WORDS <= values[0].value < WORDS:
            return Number(1)
        return self.applied(Operation(core.name, values), arguments)

    # Choices --------------------------------------------------------------

    def branches(self, arguments, build):
        """Give several branches the same arguments, which are computed once."""
        bound, simple = [], []
        for item in arguments:
            value = self.value(item)
            if not is_atomic(value):
                name = self.fresh("argument")
                bound.append((name, value))
                value = Variable(name)
            simple.append(value)
        result = build(simple)
        for item in reversed(bound):
            result = Bindings((item,), result)
        return result

    def on_test(self, core, env, arguments):
        condition = self.simplify(core.condition, env)
        if isinstance(condition, (Build, Number)):
            known = condition.value if isinstance(condition, Number) else condition.constructor.key[1]
            return self.simplify(core.yes if known else core.no, env, arguments)
        return self.branches(arguments, lambda given: Test(
            condition, self.simplify(core.yes, env, given), self.simplify(core.no, env, given)))

    def on_choice(self, core, env, arguments):
        if not falls(core.first):
            return self.simplify(core.first, env, arguments)

        def build(given):
            first = self.simplify(core.first, env, given)
            return first if not falls(first) else Choice(first, self.simplify(core.second, env, given))
        return self.branches(arguments, build)

    def on_sequence(self, core, env, arguments):
        first = self.simplify(core.first, env)
        if is_evaluated(first):
            return self.simplify(core.second, env, arguments)
        return Sequence(first, self.simplify(core.second, env, arguments))

    def on_match(self, core, env, arguments):
        subjects = [self.simplify(item, env) for item in core.subjects]
        wrap = []
        for index, subject in enumerate(subjects):
            while isinstance(subject, Bindings):
                wrap.append(subject.values)
                subject = subjects[index] = subject.body
        result = self.known(subjects, core.clauses, env, arguments)
        if result is None:
            result = self.branches(arguments, lambda given: Match(tuple(subjects), tuple(
                self.clause(patterns, body, env, given) for patterns, body in core.clauses)))
        for values in reversed(wrap):
            result = Bindings(values, result)
        return result

    def known(self, subjects, clauses, env, arguments):
        """The body of the clause that surely matches, when that can be seen now."""
        for patterns, body in clauses:
            bound, answer = [], True
            for pattern, subject in zip(patterns, subjects):
                part = self.fits(pattern, subject, bound)
                if part is False:
                    answer = False
                    break
                if part is None:
                    answer = None
            if answer is False:
                continue
            if answer is None or falls(body):
                return None
            inner, around = dict(env), []
            for name, subject in bound:
                if is_atomic(subject):
                    inner[name] = subject
                else:
                    new = self.renamed(name, inner)
                    around.append((new, subject))
            result = self.simplify(body, inner, arguments)
            for item in reversed(around):
                result = Bindings((item,), result)
            return result
        return None

    def fits(self, pattern, subject, bound):
        if isinstance(pattern, Wildcard):
            return True
        if isinstance(pattern, Binder):
            inner = self.fits(pattern.pattern, subject, bound)
            if inner and not isinstance(pattern.pattern, Wildcard) and not is_atomic(subject):
                return None
            bound.append((pattern.name, subject))
            return inner
        if isinstance(pattern, Bang) and is_evaluated(subject):
            return self.fits(pattern.pattern, subject, bound)
        if isinstance(pattern, Deconstruct):
            if pattern.constructor.newtype:
                return self.fits(pattern.fields[0], subject, bound)
            pattern, states = self.stateless(pattern)
            if not isinstance(subject, Build):
                return None
            if subject.constructor is not pattern.constructor:
                return False
            if any(pattern.constructor.strict) or pattern.dictionaries:
                return None
            result = True
            bound.extend((name, Number(0)) for name in states)
            for field, value in zip(pattern.fields, subject.arguments):
                part = self.fits(field, value, bound)
                if part is False:
                    return False
                result = None if part is None or result is None else True
            return result
        if isinstance(pattern, Equals) and pattern.equal is None and isinstance(subject, Number):
            return subject.value == pattern.literal.value
        return None

    def stateless(self, pattern):
        """(the pattern without its parts for states, the names that these bind)."""
        states = [is_state(type_) for type_ in pattern.types]
        if not any(states):
            return pattern, ()
        fields = [field for field, state in zip(pattern.fields, states) if not state]
        return Deconstruct(self.without_states(len(fields)), (), tuple(fields)), [
            name for field, state in zip(pattern.fields, states) if state for name in bound_names(field)]

    def clause(self, patterns, body, env, arguments):
        env = dict(env)
        patterns = tuple(self.pattern(item, env) for item in patterns)
        return patterns, self.simplify(body, env, arguments)

    def pattern(self, pattern, env):
        if isinstance(pattern, Binder):
            inner = self.pattern(pattern.pattern, env)
            return Binder(self.renamed(pattern.name, env), inner)
        if isinstance(pattern, Deconstruct):
            if pattern.constructor.newtype:
                return self.pattern(pattern.fields[0], env)
            pattern, states = self.stateless(pattern)
            env.update((name, Number(0)) for name in states)
            names = tuple(self.renamed(name, env) for name in pattern.dictionaries)
            return Deconstruct(pattern.constructor, names, tuple(self.pattern(item, env) for item in pattern.fields))
        if isinstance(pattern, Bang):
            inner = self.pattern(pattern.pattern, env)
            return inner if isinstance(inner, (Deconstruct, Equals, Bang)) else Bang(inner)
        if isinstance(pattern, View):
            return View(self.simplify(pattern.function, env), self.pattern(pattern.pattern, env))
        if isinstance(pattern, Equals):
            if isinstance(pattern.equal, Abstraction):  # It was simplified before.
                return Equals(pattern.literal, self.simplify(pattern.equal, env))
            literal = self.simplify(pattern.literal, env)
            if isinstance(literal, Number) and (pattern.equal is None or same(pattern.literal.type, INT)
                                                or same(pattern.literal.type, INTEGER)):
                if -LIMIT <= literal.value < LIMIT:
                    return Equals(literal, None)
                subject = self.fresh("subject")
                return Equals(literal, Abstraction((subject,), Operation("wide_equal", (Variable(subject), literal))))
            subject = self.fresh("subject")
            test = self.simplify(pattern.equal, env, [Variable(subject), literal])
            return Equals(literal, Abstraction((subject,), test))
        return pattern

    # Local definitions ----------------------------------------------------

    def on_bindings(self, core, env, arguments):
        env, result = dict(env), []
        uses = self.count_uses(core)
        for group, recursive in ordered(core.values):
            if not recursive:
                (name, value), = group
                count = uses.get(name, 0)
                if not count:
                    continue
                if not (isinstance(value, Abstraction) and value.parameters[0].startswith(DICTIONARY)):
                    if count == 1 or isinstance(value, (Variable, Named)):
                        env = {**env, name: Suspended(value, env, self.expanding)}
                        continue
            elif not any(uses.get(name, 0) for name, _ in group):
                continue
            result.append(self.local_group(group, env, recursive))
        inner = self.simplify(core.body, env, arguments)
        for build in reversed(result):
            inner = build(inner)
        return inner

    def local_group(self, group, env, recursive):
        """Enter one group into `env`. Returns a function that puts it around the simplified body."""
        overloaded, plain = [], []
        for name, value in group:
            count = 0
            if isinstance(value, Abstraction):
                while count < len(value.parameters) and value.parameters[count].startswith(DICTIONARY):
                    count += 1
            if count:
                item = env[name] = Overloaded(self.fresh(name), value, count, frozenset(
                    found.name for found in env.values() if isinstance(found, Variable)))
                overloaded.append(item)
            else:
                plain.append((self.renamed(name, env), value))
        simple = [(name, self.simplify(value, env)) for name, value in plain]
        if recursive:  # An action that repeats itself is a loop, and no value that refers to itself.
            simple = [(name, self.function(value)) for name, value in simple]
            if not overloaded and len(simple) == 1 and isinstance(simple[0][1], Build):
                parts = self.taken_apart(*simple[0])
                if parts is not None:
                    values, env[group[0][0]] = parts
                    return lambda body: Bindings(values, body)
        if not overloaded and len(simple) == 1 and is_atomic(simple[0][1]) and group[0][0] in env:
            env[group[0][0]] = simple[0][1]
            return lambda body: body

        def around(body):
            values = list(simple)
            work = True
            while work:
                work = False
                for item in overloaded:
                    while item.pending:
                        work = True
                        name, given = item.pending.pop()
                        inner = dict(env)
                        inner.update(zip(item.core.parameters, given))
                        rest = item.core.parameters[item.count:]
                        value = Abstraction(rest, item.core.body) if rest else item.core.body
                        if not given:
                            value = item.core
                        values.append((name, self.simplify(value, inner)))
            return Bindings(tuple(values), body) if values else body
        return around

    def taken_apart(self, name, core):
        """A constructor whose functions mention it, without a value that refers to itself.

        `loop = Partial (\\x -> … loop …)` becomes the function `f x = … Partial f …` and `Partial f` for `loop`.
        Returns the bindings and the constructor, or None if a part that is no function mentions it.
        """
        recursive = [name in uses_of(item) for item in core.arguments]
        if not all(isinstance(item, Abstraction) for item, found in zip(core.arguments, recursive) if found):
            return None
        values, arguments = [], []
        for item in core.arguments:
            if not is_atomic(item):
                values.append((self.fresh("part"), item))
                item = Variable(values[-1][0])
            arguments.append(item)
        new = Build(core.constructor, tuple(arguments), core.types)
        return tuple((key, self.simplify(item, {name: new})) for key, item in values), new

    def overloaded(self, item, arguments):
        given = [self.value(argument) for argument in arguments[:item.count]]
        names = [name for value in given for name in uses_of(value)]
        if len(given) == item.count and all(name in item.visible for name in names):
            key = tuple(map(dictionary_key, given))
            rest = arguments[item.count:]
        else:
            key, given, rest = (), [], arguments
        if key not in item.copies:
            item.copies[key] = self.fresh(item.name)
            item.pending.append((item.copies[key], given))
        return self.applied(Variable(item.copies[key]), rest)


def dictionary_key(core):
    if isinstance(core, Selection):
        return (dictionary_key(core.dictionary), core.index)
    if isinstance(core, Apply):
        return tuple(map(dictionary_key, (core.function, *core.arguments)))
    return core.name


def flat(core):
    """A function that returns a function takes all parameters at once."""
    while isinstance(core, Abstraction) and isinstance(core.body, Abstraction):
        core = Abstraction(core.parameters + core.body.parameters, core.body.body)
    return core


def falls(core):
    """Whether the term can fall through to the next clause."""
    if isinstance(core, (Fall, Match)):
        return isinstance(core, Fall) or may_fail(core)
    if isinstance(core, Test):
        return falls(core.yes) or falls(core.no)
    if isinstance(core, Bindings):
        return falls(core.body)
    if isinstance(core, (Choice, Sequence)):
        return falls(core.second)
    return False


def certain(pattern):
    if isinstance(pattern, Wildcard):
        return True
    if isinstance(pattern, (Binder, Bang)):
        return certain(pattern.pattern)
    return isinstance(pattern, Deconstruct) and len(pattern.constructor.data.constructors) == 1 \
        and all(map(certain, pattern.fields))


def may_fail(match):
    """Whether no clause may match. Several constructors are checked only at the outside."""
    keys = set()
    for patterns, body in match.clauses:
        if falls(body):
            continue
        if all(map(certain, patterns)):
            return False
        if len(patterns) == 1:
            pattern = patterns[0]
            while isinstance(pattern, (Binder, Bang)):
                pattern = pattern.pattern
            if isinstance(pattern, Deconstruct) and all(map(certain, pattern.fields)):
                keys.add(pattern.constructor.key)
                if len(keys) == len(pattern.constructor.data.constructors):
                    return False
    return True


def ordered(values):
    """(group, recursive) pairs: every group after those that it uses."""
    names = {name: index for index, (name, _) in enumerate(values)}
    edges = [[names[name] for name in uses_of(value) if name in names] for _, value in values]
    return [(tuple(values[index] for index in group), recursive) for group, recursive in components(edges)]


def single(value):
    """The nearest number of 32 bits."""
    try:
        return struct.unpack("f", struct.pack("f", value))[0]
    except OverflowError:
        return float("inf") if value > 0 else float("-inf")


def _wrapped(value):
    return (value + WIDE) % (2 * WIDE) - WIDE


WORDS = 1 << 62  # The numbers from here on are objects.
FOLDED = {
    "wide_add": lambda a, b: _wrapped(a + b), "wide_subtract": lambda a, b: _wrapped(a - b),
    "wide_multiply": lambda a, b: _wrapped(a * b), "wide_equal": lambda a, b: int(a == b),
    "wide_less": lambda a, b: int(a < b),
}
