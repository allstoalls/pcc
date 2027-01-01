"""Which implementation of a trait applies, and what associated types are (Reference: trait bounds, implementations).

An `Engine` unifies types and proves predicates in an environment: the bounds of the item that is being checked, or
nothing once all types are concrete. A question about unknown types can have the answer "maybe". An obligation then
waits until inference has found out more.
"""
from __future__ import annotations

from .items import (elaborate, fields, generics, identity, impl_trait, impl_type, item_bounds, predicates,
                    representation, signature, substitute_predicate, type_of, variants)
from .names import TYPES, VALUES
from .tokens import RustError
from .types import (ALIASES, INTEGERS, PARAMETERS, U8, UNIT, USIZE, VARIABLES, describe, make,
                    parts, rebuild, substitute, substitute_all, tuple_of, variable)

NO, MAYBE, YES = 0, 1, 2
_LIMIT = 128
_FUNCTION_TRAITS = {"fn": 0, "fn_mut": 1, "fn_once": 2}
CLOSURE_KINDS = ("fn", "fn_mut", "fn_once")


def head(type):
    """What an implementation is found by. None for a type that every implementation could match."""
    kind = type.kind
    if kind in ("param", "infer", "projection", "opaque", "unevaluated", "constant"):
        return None
    if kind in ("adt", "foreign", "int", "float", "dyn"):
        return kind, type.item
    if kind == "tuple":
        return kind, len(type.args)
    if kind in ("ref", "pointer"):
        return kind, type.extra
    return kind, None


def may_match(pattern, type):
    """A quick test whether an implementation for `pattern` could be one for `type`."""
    if pattern is type:
        return True
    left, right = pattern.kind, type.kind
    if left in ("param", "constant", "projection", "unevaluated", "opaque", "infer") or right in (
            "projection", "unevaluated"):
        return True
    if right == "infer":
        variable = type.item
        if variable.value is not None:
            return may_match(pattern, variable.value)
        return variable.kind in ("type", "constant") or left == {"integer": "int", "float": "float"}[variable.kind]
    if left != right or pattern.item is not type.item and pattern.item != type.item or len(pattern.args) != len(
            type.args):
        return False
    if left in ("ref", "pointer", "function") and pattern.extra != type.extra:
        return False
    for a, b in zip(pattern.args, type.args):
        if not may_match(a, b):
            return False
    return True


class Environment:
    """The bounds that hold, with all that they imply. `crate` is the one whose code relies on them: it cannot see the
    implementations of crates that it does not use, so they do not make an open type ambiguous there."""

    def __init__(self, program, found=(), reveal=False, crate=None):
        self.reveal, self.cache, self.normal, self.crate = reveal, {}, {}, crate
        self.traits, self.types = {}, {}
        self.predicates = []
        found = elaborate(list(found))
        self.add(found)
        if any(a.flags & ALIASES for p in found for a in p[2]):
            engine = Engine(program, self)
            normal = []
            for predicate in found:
                nested = []
                args = tuple([engine.normalize(a, nested) for a in predicate[2]])
                nested = engine.fulfil(nested)
                if any(engine.resolve(a).flags & VARIABLES for p in nested for a in p[2]):
                    args = predicate[2]
                if predicate[0] == "trait":
                    normal.append(("trait", predicate[1], tuple(map(engine.resolve, args))))
                else:
                    normal.append(("type", predicate[1], tuple(map(engine.resolve, args)), predicate[3]))
            self.traits, self.types, self.predicates = {}, {}, []
            self.cache, self.normal = {}, {}
            self.add(list(dict.fromkeys(normal)))

    def add(self, found):
        for predicate in found:
            self.predicates.append(predicate)
            table = self.traits if predicate[0] == "trait" else self.types
            table.setdefault(predicate[1], []).append(predicate)


class LanguageItems(dict):
    """The items with `#[lang = "..."]` by name."""

    def __missing__(self, name):
        raise RustError("no crate defines the language item `" + name + "`")


class Program:
    """All crates together: the items that the language knows, and the implementations of each trait."""

    def __init__(self):
        self.crates, self.lang, self.impls, self.inherent, self.seen = {}, LanguageItems(), {}, {}, {}
        self.concrete = Environment(self, (), True)
        self.special, self.legacy = {}, {}

    def add(self, crate):
        crate.program = self
        self.crates[crate.name if crate.name not in self.crates else (crate.name, len(self.crates))] = crate
        self.lang.update(crate.lang)
        self.names = {item: name for name, item in self.lang.items()}
        return crate

    def lang_name(self, item):
        return self.names.get(item)

    def index(self):
        """Sort the implementations that are new since the last call."""
        for crate in self.crates.values():
            done = self.seen.get(crate, 0)
            if done == len(crate.impls):
                continue
            self.seen[crate] = len(crate.impls)
            for item in crate.impls[done:]:
                key = head(impl_type(item))
                found = impl_trait(item)
                if found is None:
                    if key == ("dyn", None) or key is not None and key[0] == "dyn":
                        key = key
                    self.inherent.setdefault(key, []).append(item)
                else:
                    self.impls.setdefault(found[0], {}).setdefault(key, []).append(item)
            self.concrete.cache.clear()

    def impls_of(self, trait, own):
        """The implementations of a trait that a type can have."""
        self.index()
        table = self.impls.get(trait)
        if table is None:
            return []
        if own.kind == "infer":
            found = [i for items in table.values() for i in items]
            wanted = {"integer": "int", "float": "float"}.get(own.item.kind)
            if wanted:
                found = [i for i in found if impl_type(i).kind in (wanted, "param", "projection")]
            return found
        key = head(own)
        if key is None:
            return table.get(None, [])
        return table.get(key, []) + table.get(None, []) if None in table else table.get(key, [])

    def specializes(self, one, other):
        """Whether implementation `one` applies only where `other` does too, so that it takes precedence."""
        key = one, other
        found = self.special.get(key)
        if found is None:
            engine = Engine(self, Environment(self, predicates(one)))
            args = engine.fresh(other)
            left, right = impl_trait(one)[1], substitute_all(impl_trait(other)[1], args)
            nested = []
            right = [engine.normalize(t, nested) for t in right]
            found = all([engine.unify(a, b) for a, b in zip(left, right)])
            if found:
                nested += [substitute_predicate(p, args) for p in predicates(other)]
                found = all(engine.evaluate(p, 0, ()) == YES for p in nested)
            self.special[key] = found
        return found


class Closure:
    """A closure expression. Its signature and what it captures are known once its function has been checked.

    `kind` is 0 for `Fn`, 1 for `FnMut` and 2 for `FnOnce`. `depth` is the number of closures around its body.
    """
    __slots__ = ("node", "owner", "number", "inputs", "output", "kind", "captures", "tables", "needed", "module",
                 "parent", "depth", "mentions", "mir")

    def __init__(self, node, owner, number, inputs, output, module, parent=None):
        self.node, self.owner, self.number, self.inputs, self.output = node, owner, number, inputs, output
        self.kind, self.captures, self.tables, self.needed = None, None, None, []
        self.module, self.parent, self.depth = module, parent, 0
        self.mir = None
        self.mentions = False  # Whether it uses variables from outside. Such a closure is no function pointer.

    def path(self):
        return self.owner.path() + "::{closure#%d}" % self.number


class Engine:
    """Unification and proofs in one environment."""

    def __init__(self, program, environment):
        self.program, self.environment, self.trail = program, environment, []
        self.reveal = environment.reveal
        self.crates = None if environment.crate is None else environment.crate.visible_crates()

    def impls_of(self, trait, own):
        """The implementations of a trait that a type can have and that this code sees."""
        found = self.program.impls_of(trait, own)
        return found if self.crates is None else [i for i in found if i.crate in self.crates]

    # Variables

    def shallow(self, type):
        while type.kind == "infer":
            found = type.item.value
            if found is None:
                return type
            type = found
        return type

    def resolve(self, type):
        """The type with all that is known filled in."""
        if not type.flags & VARIABLES:
            return type
        if type.kind == "infer":
            found = self.shallow(type)
            return found if found.kind == "infer" else self.resolve(found)
        return rebuild(type, self.resolve)

    def bind(self, variable, type):
        variable.value = type
        self.trail.append(variable)

    def mark(self):
        return len(self.trail)

    def undo(self, mark):
        trail = self.trail
        while len(trail) > mark:
            trail.pop().value = None

    def fresh(self, item, pos=0):
        """New variables for the generic parameters of an item."""
        return tuple([variable("constant" if p.kind == "const" else "type", pos) for p in generics(item).params()])

    def occurs(self, variable, type):
        type = self.shallow(type)
        if type.kind == "infer":
            return type.item is variable
        return bool(type.flags & VARIABLES) and any(self.occurs(variable, a) for a in type.args)

    def unify(self, a, b):
        """Make two types equal. After a failure some variables can be bound: the caller goes back to a mark."""
        a, b = self.shallow(a), self.shallow(b)
        if a is b:
            return True
        if a.kind == "infer" or b.kind == "infer":
            if a.kind != "infer":
                a, b = b, a
            left = a.item
            if b.kind == "infer":
                right = b.item
                if left.kind == right.kind or left.kind == "type":
                    right.diverging = right.diverging or left.diverging
                    self.bind(left, b)
                elif right.kind == "type":
                    left.diverging = left.diverging or right.diverging
                    self.bind(right, a)
                else:
                    return False
                return True
            if left.kind == "integer":
                if b.kind != "int":
                    return False
            elif left.kind == "float":
                if b.kind != "float":
                    return False
            elif b.flags & VARIABLES and self.occurs(left, b):
                return False
            self.bind(left, b)
            return True
        if a.kind != b.kind:
            if "unevaluated" in (a.kind, b.kind):
                left, right = self.evaluated(a), self.evaluated(b)
                return left is right or (left is not a or right is not b) and self.unify(left, right)
            return False
        if a.kind == "dyn":
            if a.item is not b.item or a.extra[1] != b.extra[1] or len(a.extra[0]) != len(b.extra[0]):
                return False
            for ((left, inner), bound), ((right, other), second) in zip(a.extra[0], b.extra[0]):
                if left is not right or not self.unify(bound, second):
                    return False
                if not all([self.unify(x, y) for x, y in zip(inner, other)]):
                    return False
        elif a.item is not b.item and a.item != b.item or a.extra != b.extra or len(a.args) != len(b.args):
            return False
        elif a.kind in ("value", "param"):
            return False
        for x, y in zip(a.args, b.args):
            if not self.unify(x, y):
                return False
        return True

    def evaluated(self, constant):
        if constant.kind == "unevaluated":
            constant = self.resolve(constant)
            if not constant.flags & (PARAMETERS | VARIABLES):
                from .evaluation import evaluated
                return evaluated(constant, self.program)
        return constant

    # Associated types

    def normalize(self, type, nested, depth=0):
        """The type with its associated types replaced by what they are. New obligations go to `nested`."""
        if not type.flags & ALIASES:
            return type
        if depth > _LIMIT:
            raise RustError("overflow while normalizing `" + describe(type) + "`")
        cacheable = not type.flags & VARIABLES
        if cacheable:
            found = self.environment.normal.get(type)
            if found is not None:
                return found
        before = len(nested)
        kind = type.kind
        if kind == "projection":
            args = tuple([self.normalize(a, nested, depth + 1) for a in type.args])
            found = self.project(type.item, args, nested, depth)
        elif kind == "opaque" and type.item.item.kind == "fn" and type.item.item.parent is not None and (
                type.item.item.parent.kind == "trait"):
            args = tuple([self.normalize(a, nested, depth + 1) for a in type.args])
            found = self.implemented(type.item, args, nested, depth)
        elif kind == "opaque" and self.reveal:
            found = self.revealed(type, nested, depth)
        elif kind == "unevaluated":
            args = tuple([self.normalize(a, nested, depth + 1) for a in type.args])
            found = self.evaluated(make(kind, type.item, args, type.extra))
        else:
            found = rebuild(type, lambda t: self.normalize(t, nested, depth))
        if cacheable and len(nested) == before and not found.flags & VARIABLES:
            self.environment.normal[type] = found
        return found

    def revealed(self, type, nested, depth):
        from .bodies import hidden_type
        return self.normalize(substitute(hidden_type(type.item), type.args), nested, depth + 1)

    def implemented(self, opaque, args, nested, depth):
        """An `impl Trait` in the result of a trait's function: the implementation for the type says what it is."""
        item, own = opaque.item, self.shallow(args[0])
        trait, type = item.parent, make("opaque", opaque, args)
        if own.kind == "infer" and own.item.kind == "type":
            return type
        count = generics(trait).count
        candidate = self.select(trait, args[:count], depth, ())
        if candidate is MAYBE or candidate is NO or candidate[0] != "impl":
            return type
        impl = candidate[1]
        while impl is not None:
            member = impl.members.get((VALUES, item.name))
            if member is not None:
                fresh, more = self.commit_impl(impl, args[:count])
                nested += more
                return self.normalize(substitute(opaque_results(member, item)[opaque], fresh + args[count:]), nested,
                                      depth + 1)
            impl = self.wider_impl(impl, trait, args[:count])
        return self.revealed(type, nested, depth) if self.reveal else type

    def project(self, item, args, nested, depth):
        """The associated type `item` of the trait for `args`, a variable while that is not known."""
        trait = item.parent
        count = generics(trait).count
        found = self.projected(item, trait, args, count, nested, depth)
        if found is MAYBE:
            found = variable("type")
            nested.append(("type", item, args, found))
        elif found is NO:
            raise Unproved(("trait", trait, args[:count]))
        elif found.flags & ALIASES and not (found.kind == "projection" and found.item is item and found.args == args):
            found = self.normalize(found, nested, depth + 1)
        return found

    def projected(self, item, trait, args, count, nested, depth):
        """The type before it is normalized, MAYBE or NO."""
        own = self.shallow(args[0])
        if own.kind == "infer" and own.item.kind == "type":
            return MAYBE
        for predicate in self.environment.types.get(item, ()):
            mark = self.mark()
            if self.unify_all(predicate[2], args):
                return predicate[3]
            self.undo(mark)
        if own.kind in ("projection", "opaque"):
            for predicate in elaborate(item_bounds(own)):
                if predicate[0] == "type" and predicate[1] is item:
                    mark = self.mark()
                    if self.unify_all(predicate[2], args):
                        return predicate[3]
                    self.undo(mark)
        elif own.kind == "dyn":
            found = self.object_projection(own, item, args)
            if found is not None:
                return found
        found = self.builtin_projection(item, trait, own, args, nested)
        if found is not None:
            return found
        candidate = self.select(trait, args[:count], depth, ())
        if candidate is MAYBE or candidate is NO:
            return candidate
        if candidate[0] != "impl":
            return make("projection", item, args)
        impl = candidate[1]
        own_args = args[count:]
        while True:
            fresh, more = self.commit_impl(impl, args[:count])
            member = impl.members.get((TYPES, item.name))
            if member is not None:
                if "default" in _qualifiers(member) and not self.reveal:
                    return make("projection", item, args)
                nested += more
                return substitute(type_of(member), fresh + own_args)
            wider = self.wider_impl(impl, trait, args[:count])
            if wider is None:
                break
            impl = wider
        if item.node.type is None:
            raise RustError("`" + repr(impl) + "` does not define the associated type `" + item.name + "`", impl.pos)
        return substitute(type_of(item), args)

    def wider_impl(self, impl, trait, args):
        """The next implementation that `impl` specializes."""
        found = None
        for other in self.impls_of(trait, self.shallow(args[0])):
            if other is not impl and self.program.specializes(impl, other) and (
                    found is None or self.program.specializes(other, found)):
                found = other
        return found

    def object_projection(self, own, item, args):
        for (member, inner), bound in own.extra[0]:
            if member is item and len(inner) == len(args) - 1:
                return bound
        return None

    def builtin_projection(self, item, trait, own, args, nested):
        """The associated types that the compiler decides. None if this is not one."""
        name = self.program.lang_name(trait)
        kind = own.kind
        if name == "fn_once":
            if kind in ("item", "function", "closure"):
                return self.call_signature(own)[1]
        elif name == "pointee_trait":
            if kind in ("str", "slice"):
                return USIZE
            if kind == "dyn":
                return make("adt", self.program.lang["dyn_metadata"], (own,))
            if kind == "adt" and own.item.kind == "struct" and fields(own.item):
                last = self.normalize(substitute(fields(own.item)[-1].type, own.args), nested)
                return UNIT if not self.may_be_unsized(last) else make("projection", item, (last,))
            if kind == "tuple" and own.args:
                return make("projection", item, (own.args[-1],))
            if kind == "infer" and own.item.kind == "type":
                return MAYBE
            if kind in ("param", "projection", "opaque"):
                sized = ("trait", self.program.lang["sized"], (own,))
                return UNIT if self.evaluate(sized, 0, ()) == YES else make("projection", item, args)
            return UNIT
        elif name == "discriminant_kind":
            if kind == "infer" and own.item.kind == "type":
                return MAYBE
            if kind in ("param", "projection", "opaque"):
                return make("projection", item, args)
            return discriminant_type(own)
        return None

    def may_be_unsized(self, type):
        type = self.shallow(type)
        if type.kind in ("str", "slice", "dyn", "param", "projection", "opaque", "infer"):
            return True
        if type.kind == "adt" and type.item.kind == "struct" and fields(type.item):
            return self.may_be_unsized(substitute(fields(type.item)[-1].type, type.args))
        return type.kind == "tuple" and bool(type.args) and self.may_be_unsized(type.args[-1])

    def is_unsized(self, type):
        """Whether it is already known that a type has no fixed size."""
        type = self.shallow(type)
        while type.kind == "adt" and type.item.kind == "struct" and fields(type.item):
            type = self.shallow(substitute(fields(type.item)[-1].type, type.args))
        return type.kind in ("str", "slice", "dyn")

    def call_signature(self, own):
        """The parameters as a tuple, and the result, of something that can be called."""
        if own.kind == "function":
            return tuple_of(own.args[:-1]), own.args[-1]
        if own.kind == "item":
            found = signature(own.item).substituted(own.args)
            return tuple_of(found.inputs), found.output
        closure = own.item
        return tuple_of(substitute_all(closure.inputs, own.args)), substitute(closure.output, own.args)

    # Proofs

    def unify_all(self, left, right):
        for a, b in zip(left, right):
            if not self.unify(a, b):
                return False
        return True

    def holds(self, trait, *args):
        """Whether the types have the trait for certain."""
        mark = self.mark()
        found = self.evaluate(("trait", trait, args), 0, ())
        self.undo(mark)
        return found == YES

    def evaluate(self, predicate, depth, stack):
        """Whether a predicate holds: YES, MAYBE or NO. It binds no variables for the caller."""
        if depth > _LIMIT:
            return MAYBE
        mark = self.mark()
        try:
            result, args, nested = self.normal_parts(predicate[2], depth, stack)
            if result == NO:
                return NO
            if predicate[0] == "trait":
                trait = predicate[1]
                key = trait, args
                plain = not any(a.flags & VARIABLES for a in args)
                if plain:
                    found = self.environment.cache.get(key)
                    if found is not None and not nested:
                        return found
                for number, known in enumerate(stack):
                    if known == key:
                        coinductive = all(self.is_coinductive(t) for t, _ in stack[number:])
                        return YES if coinductive else NO
                candidate = self.select(trait, args, depth, stack)
                if candidate is MAYBE or candidate is NO:
                    result = candidate
                else:
                    nested += self.commit(candidate, trait, args)
                    stack = (*stack, key)
            else:
                plain = False
                found = self.project(predicate[1], args, nested, depth)
                right = self.normalize(predicate[3], nested, depth)
                if not self.unify(found, right):
                    return NO
            result = min(result, self.evaluate_all(nested, depth + 1, stack))
            if plain and not stack[:-1] and result != MAYBE:
                self.environment.cache[key] = result
            return result
        except Unproved:
            return NO
        finally:
            self.undo(mark)

    def normal_parts(self, args, depth, stack):
        """The arguments of a predicate, normalized, and what is left to prove for that. If they are not known without
        it, it is evaluated first."""
        nested = []
        args = tuple([self.resolve(self.normalize(a, nested, depth)) for a in args])
        if not nested or not any(a.flags & VARIABLES for a in args):
            return YES, args, nested
        answer = self.evaluate_all(nested, depth + 1, stack)
        return answer, tuple(map(self.resolve, args)), []

    def evaluate_all(self, waiting, depth, stack):
        """Whether all of the predicates hold. An associated type can decide what the others are about."""
        if depth > _LIMIT:
            return MAYBE if waiting else YES
        while waiting:
            later, further = [], False
            for predicate in waiting:
                if predicate[0] == "trait":
                    answer = self.evaluate(predicate, depth, stack)
                    if answer == NO:
                        return NO
                    if answer == MAYBE:
                        later.append(predicate)
                    continue
                mark = self.mark()
                answer, args, nested = self.normal_parts(predicate[2], depth, stack)
                if answer == NO:
                    return NO
                if answer == MAYBE:
                    self.undo(mark)
                    later.append(predicate)
                    continue
                found = self.project(predicate[1], args, nested, depth)
                if nested and nested[-1] == ("type", predicate[1], args, found):
                    self.undo(mark)  # It is not known yet.
                    later.append(predicate)
                    continue
                if not self.unify(found, self.normalize(predicate[3], nested, depth)):
                    return NO
                later += nested
                further = True
            if not further:
                return MAYBE if later else YES
            waiting = later
        return YES

    def fulfil(self, waiting):
        """Prove predicates as far as the known types allow, which can make more types known. It gives the others."""
        changed = True
        while changed and waiting:
            changed, left = False, []
            for predicate in waiting:
                nested = []
                try:
                    done = self.step(predicate, nested)
                except Unproved:
                    done = False
                if done:
                    changed = True
                    left += nested
                else:
                    left.append(predicate)
            waiting = left
        return waiting

    def step(self, predicate, nested):
        """Use one predicate. It is false if the known types do not decide it, and `Unproved` if it does not hold."""
        args = tuple([self.resolve(a) for a in predicate[2]])
        rest = tuple([self.resolve(a) for a in predicate[3:]])
        if any(a.flags & ALIASES for a in args + rest):
            found = []
            normal = tuple([self.resolve(self.normalize(a, found)) for a in args])
            wanted = tuple([self.resolve(self.normalize(a, found)) for a in rest])
            if normal != args or wanted != rest:  # What is known about the parts is asked for once.
                nested += [*found, (*predicate[:2], normal, *wanted)]
                return True
        if predicate[0] == "trait":
            trait = predicate[1]
            if not any(a.flags & VARIABLES for a in args) and self.environment.cache.get((trait, args)) == YES:
                return True
            candidate = self.select(trait, args, 0, ())
            if candidate is MAYBE:
                return False
            if candidate is NO:
                raise Unproved(predicate)
            nested += self.commit(candidate, trait, args)
            return True
        item = predicate[1]
        count = generics(item.parent).count
        found = self.projected(item, item.parent, args, count, nested, 0)
        if found is MAYBE:
            return False
        if found is NO:
            raise Unproved(("trait", item.parent, args[:count]))
        if not (found.kind == "projection" and found.item is item and found.args == args):
            found = self.normalize(found, nested, 1)
        if not self.unify(found, predicate[3]):
            raise Unproved(predicate)
        return True

    def is_coinductive(self, trait):
        return trait.node.automatic or self.program.lang_name(trait) in ("sized", "meta_sized", "pointee_sized")

    def select(self, trait, args, depth, stack):
        """The one way to prove that `args` have the trait, MAYBE or NO."""
        own = self.shallow(args[0])
        environment = self.environment.traits.get(trait, ())
        found = []
        for predicate in environment:
            mark = self.mark()
            if self.unify_all(predicate[2], args):
                found.append(("bound", predicate[2]))
            self.undo(mark)
        if own.kind == "infer" and own.item.kind == "type":
            return MAYBE
        if len(found) > 1:
            exact = [c for c in found if all(a is self.resolve(b) for a, b in zip(c[1], args))]
            if exact:
                return exact[0]
            unique = {c[1] for c in found}
            return found[0] if len(unique) == 1 else MAYBE
        if found:
            return found[0]
        if own.kind in ("projection", "opaque"):
            for predicate in elaborate(item_bounds(own)):
                if predicate[0] == "trait" and predicate[1] is trait:
                    known = self.normal_args(predicate[2])
                    mark = self.mark()
                    if self.unify_all(known, args):
                        found.append(("bound", known))
                    self.undo(mark)
            if found:
                return found[0]
        builtin = self.builtin(trait, own, args)
        if builtin is not None:
            return builtin
        if own.kind == "dyn" and own.item is not None:
            for predicate in elaborate([("trait", own.item, (own, *own.args))]):
                if predicate[0] == "trait" and predicate[1] is trait:
                    known = self.normal_args(predicate[2])
                    mark = self.mark()
                    if self.unify_all(known, args):
                        found.append(("object", known))
                    self.undo(mark)
            if found:
                return found[0] if len(found) == 1 else MAYBE
        return self.select_impl(trait, own, args, depth, stack)

    def normal_args(self, args):
        """The arguments of a trait after its `Self`, normalized."""
        if not any([a.flags & ALIASES for a in args[1:]]):
            return args
        nested = []
        found = tuple([args[0], *[self.normalize(a, nested) for a in args[1:]]])
        self.fulfil(nested)
        return tuple([self.resolve(a) for a in found])

    def select_impl(self, trait, own, args, depth, stack):
        found = []
        for impl in self.impls_of(trait, own):
            pattern = impl_trait(impl)[1]
            if not all([may_match(p, self.shallow(a)) for p, a in zip(pattern, args)]):
                continue
            mark = self.mark()
            fresh, nested = self.match_impl(impl, args)
            if fresh is not None:
                found.append((impl, nested))
            self.undo(mark)
        if trait.node.automatic:
            return self.select_auto(trait, own, found, depth, stack)
        if len(found) > 1:  # `impl<T> From<!> for T` only reserves the right to exist.
            found = [f for f in found if "rustc_reservation_impl" not in f[0].attributes]
        if not found:
            return NO
        if len(found) > 1:
            possible = []
            for impl, _ in found:
                mark = self.mark()
                fresh, nested = self.match_impl(impl, args)
                try:
                    answer = self.evaluate_all(nested, depth + 1, (*stack, (trait, args)))
                except Unproved:
                    answer = NO
                self.undo(mark)
                if answer != NO:
                    possible.append((impl, answer))
            if not possible:
                return NO
            if len(possible) > 1:
                best = [i for i, answer in possible if all(
                    j is i or self.program.specializes(i, j) for j, _ in possible)]
                if not best:
                    if "marker" not in trait.attributes or any(
                            a.flags & VARIABLES for a in map(self.resolve, args)):
                        return MAYBE
                    best = [possible[0][0]]
                if dict(possible)[best[0]] == MAYBE:
                    return MAYBE
                possible = [(best[0], YES)]
            found = possible
        impl = found[0][0]
        if impl.node.negative:
            return NO
        return "impl", impl

    def match_impl(self, impl, args):
        """Variables for the parameters of an implementation that fits, and its bounds."""
        fresh = self.fresh(impl)
        nested = []
        for pattern, arg in zip(impl_trait(impl)[1], args):
            pattern = substitute(pattern, fresh)
            if pattern.flags & ALIASES:
                try:
                    pattern = self.normalize(pattern, nested)
                except Unproved:
                    return None, None
            if not self.unify(pattern, arg):
                return None, None
        return fresh, nested + [substitute_predicate(p, fresh) for p in predicates(impl)]

    def commit_impl(self, impl, args):
        fresh, nested = self.match_impl(impl, args)
        if fresh is None:
            raise RustError("internal error: an implementation no longer fits", impl.pos)
        return fresh, nested

    def commit(self, candidate, trait, args):
        """Use a candidate: bind what it decides and give what is left to prove."""
        kind = candidate[0]
        if kind == "impl":
            return self.commit_impl(candidate[1], args)[1]
        if kind in ("bound", "object"):
            self.unify_all(candidate[1], args)
            return []
        for left, right in candidate[2]:
            if not self.unify(left, right):
                raise Unproved(("trait", trait, args))
        return candidate[1]

    def select_auto(self, trait, own, found, depth, stack):
        """An auto trait: an implementation for the type decides, otherwise its parts do."""
        if found:
            found.sort(key=lambda f: head(impl_type(f[0])) is None)
            impl = found[0][0]
            return NO if impl.node.negative else ("impl", impl)
        inside = self.constituents(own)
        if inside is None:
            return NO
        if inside is MAYBE:
            return MAYBE
        return "builtin", [("trait", trait, (t,)) for t in inside], ()

    def constituents(self, own):
        """The types whose auto traits a type inherits, None if it has none by itself."""
        kind = own.kind
        if kind in ("ref", "pointer", "slice"):
            return [own.args[0]]
        if kind == "array":
            return [own.args[0]]
        if kind == "tuple":
            return list(own.args)
        if kind == "adt":
            item = own.item
            if item.kind == "enum":
                return [substitute(f.type, own.args) for v in variants(item) for f in fields(v)]
            return [substitute(f.type, own.args) for f in fields(item)]
        if kind == "closure":
            if own.item.captures is None:
                return MAYBE
            return [substitute(c.type, own.args) for c in own.item.captures]
        if kind == "opaque":
            from .bodies import hidden_type
            return [substitute(hidden_type(own.item), own.args)]
        if kind in ("dyn", "param", "projection", "foreign"):
            return None
        return []

    # Traits that the compiler implements

    def builtin(self, trait, own, args):
        """A candidate for a trait that the language gives to types. None if implementations decide."""
        name = self.program.lang_name(trait)
        if name is None:
            if own.kind == "dyn" and trait in own.extra[1]:
                return "builtin", [], ()
            return None
        kind = own.kind
        yes = "builtin", [], ()
        if name == "sized":
            if kind in ("str", "slice", "dyn", "foreign", "param", "projection", "opaque"):
                return NO
            if kind == "adt" and own.item.kind == "struct" and fields(own.item):
                last = fields(own.item)[-1].type
                if last.kind in ("param", "projection", "adt", "str", "slice", "dyn", "tuple"):
                    return "builtin", [("trait", trait, (substitute(last, own.args),))], ()
            elif kind == "tuple" and own.args:
                return "builtin", [("trait", trait, (own.args[-1],))], ()
            return yes
        if name in ("meta_sized", "pointee_sized", "destruct", "discriminant_kind", "pointee_trait"):
            return yes
        if name in ("copy", "clone"):
            if kind == "tuple":
                return "builtin", [("trait", trait, (t,)) for t in own.args], ()
            if kind in ("item", "function"):
                return yes
            if kind == "closure":
                if own.item.captures is None:
                    return MAYBE
                return "builtin", [("trait", trait, (substitute(c.type, own.args),)) for c in own.item.captures], ()
            if kind == "infer":
                return yes
            return None
        if name in _FUNCTION_TRAITS:
            if kind == "closure":
                closure = own.item
                if closure.kind is None:
                    closure.needed.append(_FUNCTION_TRAITS[name])
                elif closure.kind > _FUNCTION_TRAITS[name]:
                    return NO
            elif kind == "function":
                if own.extra[0] or own.extra[2]:
                    return NO
            elif kind != "item" or signature(own.item).unsafe or signature(own.item).variadic:
                return None
            return "builtin", [], ((self.instantiated(self.call_signature(own)[0]), args[1]),)
        if name == "fn_ptr_trait":
            return yes if kind == "function" else NO
        if name == "tuple_trait":
            return yes if kind == "tuple" else NO
        if name == "unsize":
            return self.unsize(own, args[1], trait)
        if own.kind == "dyn" and trait in own.extra[1]:
            return yes
        return None

    def instantiated(self, type):
        """The type of a call, whose associated types may still have to be replaced."""
        if type.flags & ALIASES:
            nested = []
            type = self.normalize(type, nested)
        return type

    def unsize(self, own, target, trait):
        """Whether a value of type `own` can be seen as one of the unsized type `target` through a pointer."""
        target = self.shallow(target)
        kind = target.kind
        if kind == "infer":
            return MAYBE
        if own.kind == "array" and kind == "slice":
            return "builtin", [], ((own.args[0], target.args[0]),)
        if kind == "dyn":
            if own.kind == "dyn":
                return self.upcast(own, target)
            lang = self.program.lang
            nested = [("trait", lang["sized"], (own,))]
            if target.item is not None:
                nested.append(("trait", target.item, (own, *target.args)))
            nested += [("trait", auto, (own,)) for auto in target.extra[1]]
            for (member, inner), bound in target.extra[0]:
                nested.append(("type", member, (own, *inner), bound))
            return "builtin", nested, ()
        if own.kind == "adt" and kind == "adt" and own.item is target.item and own.item.kind == "struct" and (
                fields(own.item)):
            *others, last = fields(own.item)
            changing = {t.item for t in parts(last.type) if t.kind in ("param", "constant")}
            changing -= {t.item for f in others for t in parts(f.type) if t.kind in ("param", "constant")}
            if not changing:
                return NO
            mixed = tuple([b if n in changing else a for n, (a, b) in enumerate(zip(own.args, target.args))])
            nested = [("trait", trait, (substitute(last.type, own.args), substitute(last.type, mixed)))]
            return "builtin", nested, tuple(zip(mixed, target.args))
        return NO

    def upcast(self, own, target):
        """From one trait object to another: fewer auto traits, or a supertrait."""
        if any(auto not in own.extra[1] and not self.holds(auto, own) for auto in target.extra[1]):
            return NO
        if target.item is None:
            return "builtin", [], ()
        for predicate in elaborate([("trait", own.item, (own, *own.args))]) if own.item is not None else ():
            if predicate[0] == "trait" and predicate[1] is target.item:
                mark = self.mark()
                fits = self.unify_all(predicate[2][1:], target.args)
                self.undo(mark)
                if fits:
                    return "builtin", [], tuple(zip(predicate[2][1:], target.args))
        return NO


class Unproved(Exception):
    """A type does not have the trait whose associated type is needed."""

    def __init__(self, predicate):
        self.predicate = predicate


def _qualifiers(member):
    return ("default",) if getattr(member.node, "default", False) or member.parent.node.default else ()


def discriminant_type(type):
    """The type of the discriminant of an enum. Everything else has `u8`."""
    if type.kind == "adt" and type.item.kind == "enum":
        return INTEGERS[representation(type.item).integer or "isize"]
    return U8


def describe_predicate(predicate):
    args = predicate[2]
    if predicate[0] == "trait":
        rest = args[1:]
        return "`" + describe(args[0]) + ": " + predicate[1].name + (
            "<" + ", ".join(map(describe, rest)) + ">" if rest else "") + "`"
    return "`<%s as %s>::%s == %s`" % (describe(args[0]), predicate[1].parent.name, predicate[1].name,
                                       describe(predicate[3]))


def opaque_results(member, item):
    """What a function of an implementation has for each `impl Trait` in the result that the trait declares."""
    found = member.__dict__.get("opaque_results")
    if found is None:
        program = member.crate.program
        engine = Engine(program, Environment(program, predicates(member), crate=member.crate))
        given = impl_trait(member.parent)[1] + identity(member)[generics(member.parent).count:]
        places, nested = {}, []

        def opened(type):
            if type.kind == "opaque" and type.item.item is item:
                return places.setdefault(type.item, variable("type"))
            return rebuild(type, opened)
        declared = engine.normalize(opened(substitute(signature(item).output, given)), nested)
        if not engine.unify(declared, engine.normalize(signature(member).output, nested)):
            raise RustError("the result of `" + item.name + "` is not the one that the trait declares", member.pos)
        found = member.__dict__["opaque_results"] = {o: engine.resolve(v) for o, v in places.items()}
    return found
