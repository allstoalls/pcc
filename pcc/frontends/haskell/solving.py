"""Type class constraints: from wanted constraints to dictionaries.

A wanted constraint is an `Evidence`. It is solved by a dictionary that a
signature, an instance or a pattern provides, or by an instance declaration,
whose own context is then wanted. What still depends on an open type variable
stays wanted until the enclosing group is finished.
"""
from ..inference import Constructed, Mismatch, Rigid, Variable as Open, prune, replace, variables_of
from ..source_tree import SourceError
from .core import Abstraction, Apply, Evidence, Named, Selection, Variable
from .types import DOUBLE, INTEGER, STRING, UNIT, Implication, applied, match, same, spine, text_of, unsupported

NUMERIC = frozenset("Prelude." + name for name in (
    "Num", "Integral", "Fractional", "Real", "RealFrac", "Floating", "RealFloat"))
HARMLESS = frozenset("Prelude." + name for name in ("Show", "Eq", "Ord"))


DEFAULTS = (INTEGER, DOUBLE)
DEEPEST = 60  # Instances that need each other's dictionaries.


class Implied:
    """A given dictionary that needs others: a function, their constraints and the way through superclasses."""

    def __init__(self, function, context, path=()):
        self.function, self.context, self.path = function, context, path

    def parent(self, index):
        return Implied(self.function, self.context, (*self.path, index))


class Solver:
    def __init__(self, inference, fresh):
        self.inference, self.fresh = inference, fresh
        self.defaults = DEFAULTS  # The types to try for a numeric type that nothing decides.
        self.wanted = []
        self.givens = []  # of (class, types, Core)
        self.equal = None  # The class of `a ~ b`.
        self.further = None  # Loads instances that few programs need. Says whether it did.
        self.typeable = self.describe = None  # The class of types with a representation, and what makes an instance of it.
        self.coercible = None  # The class of two types with one representation.
        self.data = {}  # The data types by name.
        self.phantoms = {}  # See `unused`.
        self.nothing = None  # The dictionary of every equality and type family. No program looks into it.
        self.improved = False  # Whether an open type got a value from a constraint.

    def need(self, klass, types, position):
        evidence = Evidence(klass, types, position)
        self.wanted.append(evidence)
        return evidence

    def assume(self, klass, types, core, path=()):
        """A dictionary that exists here, with those of its superclasses. `path` ends cycles of classes."""
        mapping = dict(zip(klass.parameters, types))
        if isinstance(klass, Implication):
            context = tuple((needed, tuple(replace(item, mapping) for item in items)) for needed, items in klass.context)
            self.assume(klass.klass, tuple(replace(item, mapping) for item in klass.types), Implied(core, context), path)
            return
        self.givens.append((klass, types, core))
        if klass is self.equal:
            self.inference.refine(*types)
        if klass is self.equal or klass.family is not None:
            self.reveal()
        if klass in path:
            return
        for index, (parent, arguments) in enumerate(klass.supers):
            self.assume(parent, tuple(replace(item, mapping) for item in arguments),
                        core.parent(klass.super_index(index)) if isinstance(core, Implied)
                        else Selection(core, klass.super_index(index)), (*path, klass))

    def reveal(self):
        """Work out the type families of the givens, after a pattern or a signature told more about types.

        What the equations or another given say about a family is equal to its result here.
        """
        index = 0
        while index < len(self.givens):
            family, types, _ = self.givens[index]
            index += 1
            if family.family is None or not isinstance(prune(types[-1]), Rigid):
                continue
            *arguments, result = types
            for klass, others, _ in self.givens[:index - 1]:
                if klass is family and all(map(same, others, arguments)):
                    self.inference.refine(result, others[-1])
                    break
            else:
                self.expand(family, arguments, result)

    def expand(self, family, arguments, result):
        value = self.inference.fresh()
        further = self.by_instance(Evidence(family, (*arguments, value), "a type family"))
        for item in self.reduce(further) if further else ():
            # A family inside of the equation that is not known yet gets a name.
            open_result = prune(item.types[-1])
            if not isinstance(open_result, Open):
                return
            self.inference.unify(open_result, Rigid((self.fresh("a"),)))
            self.givens.append((item.klass, item.types, self.nothing))
        if further is not None:
            self.inference.refine(result, value)

    def assume_context(self, context, mapping):
        """Assume every constraint; returns the names of the new dictionaries."""
        names = []
        for klass, types in context:
            name = self.fresh("dictionary")
            names.append(name)
            self.assume(klass, tuple(replace(item, mapping) for item in types), Variable(name))
        return tuple(names)

    def reduce(self, wanted):
        """Solve what can be solved now and return the rest."""
        outside, self.improved = self.improved, False
        rest = self.once(wanted)
        while rest and self.improved:
            outside, self.improved = True, False
            rest = self.once(rest)
        self.improved = outside or self.improved
        return rest

    def unify(self, left, right, item):
        try:
            self.inference.unify(left, right)
        except Mismatch:
            raise SourceError(item.position, f"{text_of(left)} and {text_of(right)} are different types, which "
                              f"{constraint_text(item.klass, item.types)} makes equal") from None

    def once(self, wanted):
        pending, rest = [(item, 0) for item in reversed(wanted)], []
        while pending:
            item, depth = pending.pop()
            if depth > DEEPEST:
                raise unsupported(item, "a dictionary that needs itself", "recursive-dictionary")
            if item.solution is not None:
                continue
            if item.klass is self.equal:
                self.unify(*item.types, item)
                self.improved, item.solution = True, self.nothing
                continue
            further = self.by_given(item)
            if further is None and item.klass is self.coercible:
                further = self.coerced(item)
                if further is not None:
                    item.solution = self.nothing
                    pending.extend((other, depth) for other in further)
                    continue
                rest.append(item)
                continue
            if further is None:
                further = self.implication(item) if isinstance(item.klass, Implication) else self.by_instance(item)
            if further is None:
                rest.append(item)
            else:
                pending.extend((other, depth + 1) for other in reversed(further))
        return rest

    def by_given(self, item):
        """Use the dictionary that takes the fewest steps, so a dictionary never needs itself.

        Returns what that dictionary needs, or None if there is no such dictionary.
        """
        found = None
        for klass, types, core in reversed(self.givens):
            if klass is not item.klass:
                continue
            if isinstance(core, Implied):
                bound = {}
                if found is None and all(match(pattern, type_, bound) for pattern, type_ in zip(types, item.types)):
                    found = DEEPEST, core, bound
                continue
            if self.determined(klass, types, item) or all(map(same, types, item.types)):
                steps = steps_of(core)
                if found is None or steps < found[0]:
                    found = steps, core, {}
        if found is None:
            return None
        _, core, bound = found
        if not isinstance(core, Implied):
            item.solution = core
            return ()
        needs = tuple(Evidence(klass, tuple(replace(type_, bound) for type_ in types), item.position)
                      for klass, types in core.context)
        item.solution = Apply(core.function, needs) if needs else core.function
        for index in core.path:
            item.solution = Selection(item.solution, index)
        return needs

    def coerced(self, item):
        """The constraints between the parts of two types with one representation, or None if one is open.

        A newtype has the representation of the type that it wraps.
        """
        left, right = map(prune, item.types)
        for _ in range(DEEPEST):
            if same(left, right):
                return ()
            heads = [spine(left), spine(right)]
            if any(isinstance(head, Open) for head, _ in heads):
                return None
            (first, before), (second, after) = heads
            if first.name == second.name and len(before) == len(after) and len(first.arguments) == len(second.arguments):
                unused = self.unused(first.name)
                pairs = [pair for index, pair in enumerate(zip(before, after)) if index not in unused]
                pairs = [*zip(first.arguments, second.arguments), *pairs]
                return [Evidence(self.coercible, pair, item.position) for pair in pairs]
            inner = self.unwrapped(first, before)
            if inner is not None:
                left = inner
                continue
            inner = self.unwrapped(second, after)
            if inner is None:
                break
            right = inner
        raise SourceError(item.position, "no instance for " + constraint_text(item.klass, item.types))

    def unused(self, name):
        """The places of the parameters that no value of the type depends on, as in `newtype Ptr a = Ptr Addr#`."""
        if name in self.phantoms:
            return self.phantoms[name]
        self.phantoms[name] = frozenset()  # What a recursive type says about itself.
        data = self.data.get(name)
        if data is not None and data.constructors:
            used, pending = set(), [type_ for info in data.constructors for type_ in info.parameters]
            for info in data.constructors:
                pending.extend(type_ for pair in info.equalities for type_ in pair)
                pending.extend(type_ for _, types in info.context for type_ in types)
            while pending:
                head, arguments = spine(pending.pop())
                skipped = frozenset()
                if isinstance(head, Open):
                    used.add(head)
                else:
                    pending.extend(head.arguments)
                    skipped = self.unused(head.name)
                pending.extend(item for index, item in enumerate(arguments) if index not in skipped)
            self.phantoms[name] = frozenset(
                index for index, variable in enumerate(data.parameters) if variable not in used)
        return self.phantoms[name]

    def unwrapped(self, head, arguments):
        data = self.data.get(head.name)
        if data is None or not data.constructors or not data.constructors[0].newtype \
                or len(arguments) < len(data.parameters):
            return None
        count = len(data.parameters)
        return prune(applied(replace(data.constructors[0].parameters[0], dict(zip(data.parameters, arguments))),
                             *arguments[count:]))

    def implication(self, item):
        """Solve a constraint under a quantifier for unknown types that satisfy its context."""
        inner = item.klass
        mapping = {**dict(zip(inner.parameters, item.types)),
                   **{name: Rigid((self.fresh("a"),)) for name in inner.variables}}
        mark = len(self.givens)
        names = self.assume_context(inner.context, mapping)
        result = Evidence(inner.klass, tuple(replace(type_, mapping) for type_ in inner.types), item.position)
        rest = self.reduce([result])
        del self.givens[mark:]
        if rest:
            if any(variables_of(type_) for type_ in item.types):
                return None
            self.ambiguous(rest[0])
        item.solution = Abstraction(names, result) if names else result
        return ()

    def determined(self, klass, types, item):
        """Improve open types through a functional dependency."""
        for sources, targets in klass.dependencies:
            if all(same(types[index], item.types[index]) for index in sources):
                for index in targets:
                    if not same(types[index], item.types[index]):
                        self.unify(types[index], item.types[index], item)
                        self.improved = True
                return all(map(same, types, item.types))
        return False

    def by_instance(self, item):
        """The constraints that the matching instance needs, or None if its choice is still open."""
        still_open, chosen = False, None
        if item.klass is self.typeable:
            head = prune(item.types[0])
            if isinstance(head, Constructed) and not isinstance(head, Rigid) and head.name:
                self.describe(head.name)
        for instance in item.klass.instances:
            found, answer = {}, True
            for pattern, type_ in zip(instance.types, item.types):
                part = match(pattern, type_, found)
                if part is False:
                    answer = False
                    break
                if part is None:
                    answer = None
            if item.klass.closed and not answer and not (answer is False and any(
                    apart(pattern, type_, found) for pattern, type_ in zip(instance.types, item.types))):
                return None  # Whether this equation applies is not known, so no later one does.
            if answer is None and self.improve(instance, item):
                return self.by_instance(item)
            if answer and (chosen is None or more_special(instance, chosen[0])):
                chosen = instance, found
                if item.klass.closed:
                    break
            still_open = still_open or answer is None
        if still_open:
            return None
        if chosen is None:
            if any(self.is_open(type_) for type_ in item.types):
                return None
            if self.further is not None and self.further(item):
                return self.by_instance(item)
            raise SourceError(item.position, "no instance for " + constraint_text(item.klass, item.types))
        instance, found = chosen
        for variable in instance.variables:
            if variable not in found:
                found[variable] = self.inference.fresh()
        for left, right in instance.equalities:
            self.unify(replace(left, found), replace(right, found), item)
            self.improved = True
        needs = [Evidence(klass, tuple(replace(type_, found) for type_ in types), item.position)
                 for klass, types in instance.context]
        if item.klass.family is not None:
            item.solution = self.nothing
        else:
            item.solution = Apply(Named(instance.name), tuple(needs)) if needs else Named(instance.name)
        return needs

    @staticmethod
    def is_open(type_):
        """Whether the outermost constructor is not known yet."""
        type_ = prune(type_)
        while isinstance(type_, Constructed) and type_.name == "":
            type_ = prune(type_.arguments[0])
        return not isinstance(type_, Constructed)

    def improve(self, instance, item):
        """Give open types the form that a functional dependency demands. True when something changed."""
        for sources, targets in item.klass.dependencies:
            found = {}
            if not all(match(instance.types[index], item.types[index], found) for index in sources):
                continue
            for variable in instance.variables:
                if variable not in found:
                    found[variable] = self.inference.fresh()
            changed = False
            for index in targets:
                before = match(instance.types[index], item.types[index], dict(found))
                self.unify(replace(instance.types[index], found), item.types[index], item)
                changed = changed or before is None
            self.improved = self.improved or changed
            return changed
        return False

    # Ambiguous types -----------------------------------------------------

    def default(self, wanted):
        """Choose Integer or Double for types that only numeric constraints mention."""
        wanted = self.reduce(wanted)
        while wanted:
            equal = next((item for item in wanted if item.klass is self.coercible), None)
            if equal is not None:  # Nothing decided the one type, so it is the other one.
                self.unify(*equal.types, equal)
                wanted = self.reduce(wanted)
                continue
            for item in wanted:
                variable = next((v for type_ in item.types for v in variables_of(type_)), None)
                classes = [other.klass for other in wanted if len(other.types) == 1 and prune(other.types[0]) is variable]
                if classes:
                    break
            else:
                self.ambiguous(wanted[0])
            names = {klass.name for klass in classes}
            candidates = self.defaults if names & NUMERIC else (STRING,) if "Prelude.IsString" in names else \
                (UNIT,) if names <= HARMLESS else ()
            choice = next((type_ for type_ in candidates if all(
                any(match(instance.types[0], type_, {}) for instance in klass.instances) for klass in classes)), None)
            if choice is None:
                self.ambiguous(item)
            self.inference.unify(variable, choice)
            wanted = self.reduce(wanted)

    @staticmethod
    def ambiguous(item):
        raise SourceError(item.position, "ambiguous type in " + constraint_text(item.klass, item.types))


def apart(pattern, type_, found):
    """Whether no value of the unknown types makes the type an instance of the pattern."""
    pattern, type_ = prune(pattern), prune(type_)
    if isinstance(pattern, Open):
        if pattern in found:
            return apart(found[pattern], type_, {})
        found[pattern] = type_
        return False
    if isinstance(type_, (Open, Rigid)) or isinstance(pattern, Rigid):
        return False
    return pattern.name != type_.name or len(pattern.arguments) != len(type_.arguments) or any(
        [apart(left, right, found) for left, right in zip(pattern.arguments, type_.arguments)])


def steps_of(core):
    steps = 0
    while isinstance(core, Selection):
        steps, core = steps + 1, core.dictionary
    return steps


def size_of(types):
    """The number of constants and variables in the types."""
    count, pending = 0, list(types)
    while pending:
        item = prune(pending.pop())
        count += not isinstance(item, Constructed) or item.name != ""
        pending.extend(getattr(item, "arguments", ()))
    return count


def more_special(instance, other):
    """Whether every type of `instance` is an instance of the types of `other`."""
    found = {}
    return all(match(pattern, type_, found) is True for pattern, type_ in zip(other.types, instance.types))


class _Named:
    def __init__(self, name):
        self.name = name


def constraint_text(klass, types):
    names = {}
    if getattr(klass, "family", None) is not None:
        return constraint_text(_Named(klass.name), types[:-1]) + " ~ " + text_of(types[-1], names)
    return " ".join([klass.name.rsplit(".", 1)[-1], *(text_of(item, names, 2) for item in types)])
