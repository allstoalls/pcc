"""What the check of a body knows about types so far: obligations that wait, coercions and dereferences.

Reference: type coercions. An obligation is a predicate that must hold. One that the
known types do not decide yet waits, and is tried again after a variable in it has got a value.
"""
from __future__ import annotations

from .items import Lowering, generics, predicates, signature
from .names import TYPES
from .tokens import RustError
from .traits import MAYBE, NO, Engine, Environment, Unproved, describe_predicate
from .types import (ALIASES, NEVER, VARIABLES, describe, function, make, pointer, reference,
                    substitute, variable)


class Local:
    """A variable of a body. `depth` is the number of closures around its declaration."""
    __slots__ = ("name", "type", "mutable", "pos", "depth", "captured")

    def __init__(self, name, type, mutable, pos, depth):
        self.name, self.type, self.mutable, self.pos, self.depth = name, type, mutable, pos, depth
        self.captured = False

    def __repr__(self):
        return self.name


class Adjustment:
    """An implicit step on the value of an expression. `type` is the type after it.

    "deref": the place that a reference, a pointer or a `Box` refers to. "overloaded": the same through `Deref`, or
    `DerefMut` if `mutable`. "borrow" and "raw": a reference or a pointer to the place. "unsize": a pointer to an
    unsized type. "never": the end of an expression that does not return. "function": a function item, a closure or a
    safe function pointer as a function pointer. "constant": a `*mut` as a `*const`.
    `nested` holds what a step requires if it is taken.
    """
    __slots__ = ("kind", "type", "mutable", "nested")

    def __init__(self, kind, type, mutable=False, nested=()):
        self.kind, self.type, self.mutable, self.nested = kind, type, mutable, nested

    def __repr__(self):
        return self.kind + (" mut" if self.mutable else "") + ": " + describe(self.type)


class Tables:
    """What a body means.

    `types` has the types of expressions and patterns before their adjustments, `resolved` what paths, operators and
    calls refer to, `modes` how a pattern binds a variable and `implicit` the references that a pattern looks through.
    """

    def __init__(self, item):
        self.item = item
        self.types, self.adjustments, self.resolved = {}, {}, {}
        self.modes, self.implicit, self.locals, self.closures, self.extra = {}, {}, [], [], {}
        self.parameters, self.value, self.result = [], None, None


def environment_of(item):
    """The bounds that hold in a body."""
    found = item.__dict__.get("environment")
    if found is None:
        found = item.__dict__["environment"] = Environment(item.crate.program, predicates(item), crate=item.crate)
    return found


class Inference:
    """The state of the check of one body, with the operations on types that all its parts need."""

    def __init__(self, item, module=None):
        self.item, self.program = item, item.crate.program
        self.lang = self.program.lang
        self.engine = Engine(self.program, environment_of(item))
        self.module = module or item.module
        self.lowering = Lowering(item, self.module, self.unknown)
        self.tables = Tables(item)
        self.waiting, self.running, self.numbers, self.diverging = [], False, [], []
        self.begun = set()  # The obligations without variables whose parts are proved or wait.
        self.enclosing = []  # The closures around the expression that is being checked.
        self.speculative = 0  # Whether what is found out now can be taken back: nothing is proved then.

    # Errors and variables

    def error(self, message, pos):
        raise RustError(message, pos)

    def mismatch(self, expected, found, pos):
        expected, found = self.engine.resolve(expected), self.engine.resolve(found)
        self.error("mismatched types: expected `" + describe(expected) + "`, found `" + describe(found) + "`", pos)

    def unknown(self, kind, pos, type=None, segment=None):
        """A variable for what is left out in a type."""
        if kind == "member":
            return None
        return variable(kind, pos, type)

    def number(self, kind, pos):
        found = variable(kind, pos)
        self.numbers.append(found)
        return found

    def fresh(self, item, pos, args=()):
        """Arguments for an item: `args`, then new variables."""
        params = generics(item).params()
        return (*args, *[variable("constant", pos) if p.kind == "const" else variable("type", pos)
                         for p in params[len(args):]])

    # Obligations

    def require(self, predicate, pos):
        """`predicate` must hold."""
        if any(a.flags & ALIASES for a in predicate[2]) or predicate[0] == "type" and predicate[3].flags & ALIASES:
            nested = []
            try:
                args = tuple([self.engine.normalize(a, nested) for a in predicate[2]])
                predicate = (*predicate[:2], args) if predicate[0] == "trait" else (
                    "type", predicate[1], args, self.engine.normalize(predicate[3], nested))
            except Unproved as error:
                self.unproved(error.predicate, pos)
            self.waiting += [(p, pos, None) for p in nested]
        self.waiting.append((predicate, pos, None))

    def require_all(self, found, pos):
        for predicate in found:
            self.require(predicate, pos)

    def require_trait(self, name, pos, *args):
        self.require(("trait", self.lang[name], args), pos)

    def unproved(self, predicate, pos):
        resolve = self.engine.resolve
        predicate = (*predicate[:2], tuple(map(resolve, predicate[2])), *map(resolve, predicate[3:]))
        self.error("the bound " + describe_predicate(predicate) + " is not satisfied", pos)

    def progress(self):
        """Prove what the known types decide. This can make more types known."""
        if self.running:
            return
        self.running = True
        try:
            changed = True
            while changed:
                changed, waiting, self.waiting = False, self.waiting, []
                for number, entry in enumerate(waiting):
                    predicate, pos, stalled = entry
                    if stalled and all([v.value is None for v in stalled]):
                        self.waiting.append(entry)
                        continue
                    try:
                        done = self.step(predicate, pos)
                    except Unproved as error:
                        self.unproved(error.predicate, pos)
                    if not done:
                        found = set()
                        for arg in predicate[2]:
                            _variables(self.engine.resolve(arg), found)
                        self.waiting.append((predicate, pos, tuple(found)))
                    else:
                        changed = True
        finally:
            self.running = False

    def step(self, predicate, pos):
        """Try one obligation. It is false if that must wait."""
        if predicate[0] == "trait" and not self.speculative and not any([a.flags & VARIABLES for a in predicate[2]]):
            key = predicate[1], predicate[2]
            if key in self.begun:  # Such as `Send` of a type that contains itself.
                return True
        else:
            key = None
        nested = []
        done = self.engine.step(predicate, nested)
        if done and key is not None:
            self.begun.add(key)
        self.require_all(nested, pos)
        return done

    def may_hold(self, name, *args):
        """Whether the types can have a trait that the language knows."""
        trait = self.lang.get(name)
        return trait is not None and self.engine.evaluate(("trait", trait, args), 0, ()) != NO

    def sized_variable(self, type):
        """Whether something says that an unknown type is sized."""
        sized = self.lang["sized"]
        return any(p[1] is sized and self.engine.shallow(p[2][0]) is type for p, _, _ in self.waiting
                   if p[0] == "trait")

    # Types

    def normalize(self, type, pos):
        if not type.flags & ALIASES:
            return type
        nested = []
        try:
            found = self.engine.normalize(type, nested)
        except Unproved as error:
            self.unproved(error.predicate, pos)
        self.require_all(nested, pos)
        return found

    def type(self, tree):
        """The type that is written in a body."""
        self.lowering.defaults = True
        try:
            found = self.lowering.type(tree)
        finally:
            self.lowering.defaults = False
        return self.normalize(found, tree.pos)

    def known(self, type):
        """The type with its outermost part known if anything decides it."""
        type = self.engine.shallow(type)
        if type.kind == "infer" and not self.speculative:
            self.progress()
            type = self.engine.shallow(type)
        return type

    def settled(self, type):
        """The type with everything filled in that the obligations decide by now."""
        type = self.engine.resolve(type)
        if type.flags & VARIABLES and not self.speculative:
            self.progress()
            type = self.engine.resolve(type)
        return type

    def attempt(self, action, *args):
        """The result of an action that finds out whether something is possible. None takes back what it did."""
        mark = self.engine.mark()
        self.speculative += 1
        try:
            found = action(*args)
        finally:
            self.speculative -= 1
        if found is None:
            self.engine.undo(mark)
        return found

    def must_know(self, type, pos):
        type = self.known(type)
        if type.kind == "infer" and type.item.kind == "type":
            self.error("type annotations needed", pos)
        return type

    def equal(self, expected, found, pos):
        mark = self.engine.mark()
        if not self.engine.unify(expected, found):
            self.engine.undo(mark)
            self.mismatch(expected, found, pos)
        return expected

    def fits(self, a, b):
        """Make two types equal if that is possible."""
        mark = self.engine.mark()
        if self.engine.unify(a, b):
            return True
        self.engine.undo(mark)
        return False

    def projected(self, name, pos, *args):
        """An associated type of a language trait: `name` is that of the type in its trait, as "deref.Target"."""
        trait, _, member = name.partition(".")
        item = self.lang[trait].members[TYPES, member]
        return self.normalize(make("projection", item, args), pos)

    def is_box(self, type):
        return type.kind == "adt" and type.item is self.lang.get("owned_box")

    # Dereferences

    def dereference(self, type, explicit=False):
        """What `*value` has: an adjustment, or None if the type cannot be dereferenced."""
        type = self.known(type)
        kind = type.kind
        if kind == "ref" or explicit and kind == "pointer" or self.is_box(type):
            return Adjustment("deref", type.args[0])
        if kind in ("adt", "param", "projection", "opaque") and "deref" in self.lang:
            if kind == "adt" and not self.program.impls_of(self.lang["deref"], type):
                return None
            if self.may_hold("deref", type):
                target = self.lang["deref"].members[TYPES, "Target"]
                nested = []
                try:
                    found = self.engine.normalize(make("projection", target, (type,)), nested)
                except Unproved:
                    return None
                return Adjustment("overloaded", found, False, nested)
        return None

    def dereferences(self, type):
        """The type and what it dereferences to, each with the adjustments that lead there."""
        steps, seen = [], 0
        while True:
            type = self.known(type)
            yield type, steps
            found = self.dereference(type)
            seen += 1
            if found is None or seen > 128:
                return
            type, steps = found.type, [*steps, found]

    def adjust(self, node, steps):
        if steps:
            self.tables.adjustments[node] = self.tables.adjustments.get(node, []) + list(steps)
            for step in steps:
                self.waiting += [(p, node.pos, None) for p in step.nested]

    # Coercions

    def coerce(self, node, actual, target, pos=None):
        """Make the value of `node` one of type `target`."""
        found = self.coercion(node, self.settled(actual), target)
        if found is None:
            self.mismatch(target, actual, node.pos if pos is None else pos)
        steps, nested = found
        self.adjust(node, steps)
        self.waiting += [(p, node.pos, None) for p in nested]
        return target

    def coercion(self, node, actual, target):
        """The adjustments that turn `actual` into `target` and what they require, or None."""
        engine = self.engine
        actual, target = self.known(actual), engine.shallow(target)
        if actual is target and not (actual.kind == "ref" and actual.extra):  # A `&mut` is borrowed again, not moved.
            return [], []
        if actual.kind == "never":
            if target.kind == "infer":
                target.item.diverging = True
                self.diverging.append(target)
            return [Adjustment("never", target)], []
        if actual.kind == "infer" or target.kind == "infer" and target.item.kind == "type":
            return ([], []) if self.fits(actual, target) else None
        found = self.attempt(self.unsizing, actual, target)
        if found is not None:
            return found
        kind = target.kind
        if kind == "pointer":
            return self.to_pointer(actual, target)
        if kind == "ref":
            return self.to_reference(actual, target)
        if kind == "function" and actual.kind in ("item", "closure", "function"):
            return self.to_function(actual, target)
        return ([], []) if self.fits(actual, target) else None

    def to_pointer(self, actual, target):
        if actual.kind not in ("ref", "pointer") or target.extra and not actual.extra:
            return None
        if not self.fits(actual.args[0], target.args[0]):
            return None
        if actual.kind == "ref":
            return [Adjustment("deref", actual.args[0]), Adjustment("raw", target, target.extra)], []
        return ([Adjustment("constant", target)] if actual.extra != target.extra else []), []

    def to_reference(self, actual, target):
        """A reference to what another one refers to after enough dereferences."""
        if actual.kind != "ref" or target.extra and not actual.extra:
            return None
        for type, steps in self.dereferences(actual):
            if not steps:
                continue
            if self.fits(target.args[0], type):
                if len(steps) == 1 and not actual.extra:
                    return [], []
                for step in steps:
                    step.mutable = target.extra and step.kind == "overloaded"
                return [*steps, Adjustment("borrow", target, target.extra)], []
        return None

    def to_function(self, actual, target):
        nested = []
        if actual.kind == "closure":
            if actual.item.mentions:
                return None
            inputs = [substitute(t, actual.args) for t in actual.item.inputs]
            found = function(inputs, substitute(actual.item.output, actual.args), target.extra[0])
        elif actual.kind == "item":
            found = signature(actual.item).substituted(actual.args).pointer()
            found = self.engine.normalize(found, nested)
        else:
            found = actual
        if target.extra[0] and not found.extra[0]:
            found = function(found.args[:-1], found.args[-1], True, *found.extra[1:])
        if not self.fits(found, target):
            return None
        if actual.kind == "function" and actual.extra == target.extra:
            return [], nested
        return [Adjustment("function", target)], nested

    def unsizing(self, actual, target):
        """`&[T; 3]` as `&[T]`, `Box<T>` as `Box<dyn Trait>` and so on."""
        engine, kind, lang = self.engine, actual.kind, self.lang
        steps, source = [], actual
        if kind in ("ref", "pointer") and target.kind in ("ref", "pointer"):
            if kind == "pointer" and target.kind == "ref" or target.extra and not actual.extra:
                return None
            own, wanted = self.known(actual.args[0]), self.known(target.args[0])
            if wanted.kind not in ("slice", "dyn", "adt") and lang["unsize"] not in engine.environment.traits or (
                    own is wanted or wanted.kind == "infer"):
                return None
            if wanted.kind == "slice" and own.kind != "array":
                return None
            if wanted.kind == "adt" and (own.kind != "adt" or own.item is not wanted.item or own.item.kind != "struct"
                                         or not engine.may_be_unsized(wanted) or self.fits(own, wanted)):
                return None
            if own.kind == "infer" and own.item.kind == "type" and not self.sized_variable(own):
                return None
            if wanted.kind == "dyn" and own.kind == "dyn" and self.fits(own, wanted):
                return None
            if kind == "ref":
                steps.append(Adjustment("deref", own))
                source = (reference if target.kind == "ref" else pointer)(own, target.extra)
                steps.append(Adjustment("borrow" if target.kind == "ref" else "raw", source, target.extra))
            nested = [("trait", lang["unsize"], (own, wanted))]
        elif kind == "adt" and target.kind == "adt" and actual.item is target.item and "coerce_unsized" in lang:
            if not self.program.impls_of(lang["coerce_unsized"], actual):
                return None
            if engine.resolve(actual) is engine.resolve(target) or not self.unsized_inside(actual, target):
                return None
            nested = [("trait", lang["coerce_unsized"], (actual, target))]
        else:
            return None
        waiting, later = nested, []
        while waiting:
            predicate = waiting.pop()
            if predicate[0] != "trait" or predicate[1] not in (lang["unsize"], lang["coerce_unsized"]):
                later.append(predicate)
                continue
            more = []
            try:
                args = tuple([engine.resolve(engine.normalize(a, more)) for a in predicate[2]])
                candidate = engine.select(predicate[1], args, 0, ())
                if candidate is NO:
                    return None
                if candidate is MAYBE:
                    own, wanted = args
                    if predicate[1] is lang["unsize"] and own.kind == "infer" and wanted.kind == "dyn" and (
                            self.sized_variable(own)):
                        later.append(predicate)
                        continue
                    return None
                waiting += engine.commit(candidate, predicate[1], args)
            except Unproved:
                return None
            later += more
        steps.append(Adjustment("unsize", target))
        return steps, later

    def unsized_inside(self, actual, target):
        """A quick test before the search for `CoerceUnsized`: some argument of the target is an unsized type."""
        for a, b in zip(actual.args, target.args):
            a, b = self.engine.shallow(a), self.engine.shallow(b)
            if a is b:
                continue
            if b.kind in ("dyn", "slice", "str"):
                return a.kind != b.kind or b.kind == "dyn" and not self.fits(a, b)
            if b.kind == "adt" and a.kind == "adt" and a.item is b.item and (
                    self.unsized_inside(a, b) or self.engine.may_be_unsized(b)):
                return True
            if b.kind in ("ref", "pointer") and a.kind in ("ref", "pointer") and self.known(b.args[0]).kind in (
                    "dyn", "slice"):
                return True
        return False


class Merge:
    """The common type of several expressions: the branches of an `if`, the arms of a `match`, `break` values."""

    def __init__(self, inference, target=None):
        self.inference, self.target = inference, target if target is not None else variable("type")
        self.type, self.nodes = None, []

    def add(self, node, type):
        """Take one more expression. `node` is None for a missing value, whose type is `()`."""
        inference = self.inference
        type = inference.known(type)
        if self.type is None:
            if node is None:
                inference.equal(self.target, type, 0)
            else:
                inference.coerce(node, type, self.target)
            self.type = self.target
        else:
            self.join(node, type)
        if node is not None:
            self.nodes.append(node)

    def join(self, node, type):
        inference = self.inference
        engine = inference.engine
        merged = inference.known(self.type)
        if node is None:
            inference.equal(merged, type, self.nodes[0].pos if self.nodes else 0)
            return
        if merged.kind in ("item", "closure") and type.kind in ("item", "closure") and merged is not type and (
                engine.resolve(merged) is not engine.resolve(type)):
            wanted = self.pointer_of(merged)
            if wanted is not None and self.pointer_of(type) is not None:
                for one, own in [*[(n, merged) for n in self.nodes], (node, type)]:
                    if not self.never(one):
                        inference.coerce(one, own, wanted)
                self.type = wanted
                return
        found = inference.coercion(node, type, merged)
        if found is not None:
            inference.adjust(node, found[0])
            inference.waiting += [(p, node.pos, None) for p in found[1]]
            return
        simple = all(not inference.tables.adjustments.get(n) or self.never(n) for n in self.nodes)
        if simple and merged.kind != "never":
            steps = [(n, inference.coercion(n, merged, type)) for n in self.nodes if not self.never(n)]
            if all(s is not None for _, s in steps):
                for one, (more, nested) in steps:
                    inference.adjust(one, more)
                    inference.waiting += [(p, one.pos, None) for p in nested]
                self.type = type
                return
        inference.mismatch(merged, type, node.pos)

    def never(self, node):
        steps = self.inference.tables.adjustments.get(node)
        return bool(steps) and steps[-1].kind == "never"

    def pointer_of(self, type):
        if type.kind == "closure":
            if type.item.mentions:
                return None
            return function([substitute(t, type.args) for t in type.item.inputs],
                            substitute(type.item.output, type.args))
        return self.inference.normalize(signature(type.item).substituted(type.args).pointer(), 0)

    def result(self):
        return self.type if self.type is not None else NEVER


def _variables(type, found):
    if type.flags & VARIABLES:
        if type.kind == "infer":
            found.add(type.item)
        for arg in type.args:
            _variables(arg, found)
        if type.kind == "dyn":
            for (_, inner), bound in type.extra[0]:
                for arg in inner:
                    _variables(arg, found)
                _variables(bound, found)
