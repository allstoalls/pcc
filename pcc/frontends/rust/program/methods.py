"""Finding methods and associated items (Reference: method-call expressions, paths to associated items).

A method is looked for on the type of the receiver and on what it dereferences to, each by value, then through `&` and
through `&mut`. At each step what the type itself has comes before the traits in scope.
"""
from __future__ import annotations

from .inference import Adjustment, Inference
from .items import elaborate, generics, impl_trait, impl_type, predicates, signature, substitute_predicate
from .names import TYPES, VALUES, Def, Module, follow, glob_source
from .traits import NO, Unproved, head, may_match
from .types import pointer, reference, slice_of, substitute


def _visible_traits(module, viewer, seen):
    """The traits that `module` has names for and that `viewer` can use."""
    if module in seen:
        return
    seen.add(module)
    names = list(module.names[TYPES]) + [n for n in module.imports if n not in module.names[TYPES]]
    for name in names:
        binding = module.find(name, TYPES)
        if binding is not None and isinstance(binding.entity, Def) and binding.entity.kind == "trait" and (
                binding.visibility is None or viewer.within(binding.visibility)):
            yield binding.entity
    for item in module.unnamed:
        binding = follow(item, TYPES)
        if binding is not None and isinstance(binding.entity, Def) and binding.entity.kind == "trait" and (
                item.visibility is None or viewer.within(item.visibility)):
            yield binding.entity
    for item in module.globs:
        source = glob_source(item)
        if isinstance(source, Module) and (item.visibility is None or viewer.within(item.visibility)):
            yield from _visible_traits(source, viewer, seen)


def traits_in_scope(module):
    """The traits whose methods can be called in a module, by the names of their items."""
    if module.traits is None:
        table, seen, visited = {}, {}, set()
        current = module
        while True:
            for trait in _visible_traits(current, module, visited):
                seen[trait] = True
            if current.kind != "block":
                break
            current = current.parent
        prelude = module.crate.prelude
        if prelude is not None:
            for trait in _visible_traits(prelude, module, visited):
                seen[trait] = True
        for trait in seen:
            for space, name in trait.members:
                if space == VALUES:
                    table.setdefault(name, []).append(trait)
        module.traits = table
    return module.traits


class Candidate:
    """A method that could be meant. `kind` is "impl", "bound", "object" or "trait"; `args` those of the parent."""
    __slots__ = ("kind", "item", "args")

    def __init__(self, kind, item, args=None):
        self.kind, self.item, self.args = kind, item, args


class Methods(Inference):
    """The part of the check of a body that finds methods."""

    # Candidates

    def inherent(self, type, name):
        """What a type itself has under a name, without traits that must be in scope."""
        found, kind = [], type.kind
        if kind == "infer":
            return found
        self.program.index()
        if kind not in ("param", "projection", "opaque"):
            for impl in self.program.inherent.get(head(type), ()):
                item = impl.members.get((VALUES, name))
                if item is not None and (item.visibility is None or self.module.within(item.visibility)) and (
                        may_match(impl_type(impl), type)):
                    found.append(Candidate("impl", item))
        if kind == "dyn" and type.item is not None:
            for predicate in elaborate([("trait", type.item, (type, *type.args))]):
                if predicate[0] == "trait" and (VALUES, name) in predicate[1].members:
                    found.append(Candidate("object", predicate[1].members[VALUES, name], predicate[2]))
        elif kind in ("param", "projection", "opaque"):
            found += self.bounded(type, name)
        return found

    def bounded(self, type, name):
        """The methods that the bounds in scope give a type."""
        found, seen = [], set()
        for predicate in self.engine.environment.predicates:
            if predicate[0] == "trait" and predicate[2][0] is type and (VALUES, name) in predicate[1].members:
                key = predicate[1], predicate[2]
                if key not in seen:
                    seen.add(key)
                    found.append(Candidate("bound", predicate[1].members[VALUES, name], predicate[2]))
        if type.kind in ("projection", "opaque"):
            from .items import item_bounds
            for predicate in elaborate(item_bounds(type)):
                if predicate[0] == "trait" and predicate[2][0] is type and (VALUES, name) in predicate[1].members:
                    key = predicate[1], predicate[2]
                    if key not in seen:
                        seen.add(key)
                        found.append(Candidate("bound", predicate[1].members[VALUES, name], predicate[2]))
        return found

    def extensions(self, name, type):
        """The methods of the traits in scope."""
        found, edition = [], self.module.crate.edition
        scope = traits_in_scope(self.module).get(name, ())
        current = self.item.parent if self.item is not None else None
        if current is not None:  # The trait that is being implemented is in scope too.
            current = current if current.kind == "trait" else (impl_trait(current) or (None,))[0]
            if current is not None and (VALUES, name) in current.members and current not in scope:
                scope = [*scope, current]
        for trait in scope:
            if edition < 2024 and trait.attributes.words("rustc_skip_during_method_dispatch"):
                known = self.engine.shallow(type)
                if known.kind == "array" and edition < 2021 or self.is_box(known) and self.engine.shallow(
                        known.args[0]).kind == "slice":
                    continue
            found.append(Candidate("trait", trait.members[VALUES, name]))
        return found

    def applies(self, candidate, own, method):
        """The arguments of the parent if the candidate fits. `own` is the type of the receiver or of a path."""
        engine, item = self.engine, candidate.item
        if method:
            if item.kind != "fn" or item.node.receiver is None:
                return None
            form = signature(item).inputs[0]
        else:
            form = impl_type(item.parent) if candidate.kind == "impl" else None
        if form is not None and candidate.kind in ("impl", "trait") and not may_match(form, engine.shallow(own)):
            return None
        nested = []
        if candidate.kind == "impl":
            args = engine.fresh(item.parent)
        elif candidate.kind == "trait":
            args = engine.fresh(item.parent)
        else:
            args = candidate.args
        if form is not None:
            count = generics(item).count - generics(item.parent).count if method else 0
            full = args + tuple(engine.fresh(item)[len(args):]) if count else args
            try:
                form = engine.normalize(substitute(form, full), nested)
            except Unproved:
                return None
            if not engine.unify(form, own):
                return None
        elif candidate.kind == "trait" and not engine.unify(args[0], own):
            return None
        if candidate.kind == "impl":
            nested += [substitute_predicate(p, args) for p in predicates(item.parent)]
        elif candidate.kind == "trait":
            nested.append(("trait", item.parent, args))
        for predicate in nested:
            if engine.evaluate(predicate, 0, ()) == NO:
                return None
        return args

    def fitting(self, candidates, own, method):
        """The candidates that apply to a type, each trait once."""
        found, seen = [], set()
        for candidate in candidates:
            mark = self.engine.mark()
            args = self.applies(candidate, own, method)
            self.engine.undo(mark)
            if args is not None:
                key = candidate.item, candidate.args
                if key not in seen:
                    seen.add(key)
                    found.append(candidate)
        return found

    def one(self, found, name, own, pos):
        """The candidate that is meant among those that fit."""
        if len(found) > 1:
            parents = {c.item.parent for c in found}
            if len(parents) == 1 and found[0].kind in ("bound", "object"):
                # The same trait with different arguments: inference decides them.
                exact = [c for c in found if not c.args[1:]]
                return exact[0] if exact else Candidate("trait", found[0].item)
            # A method that a subtrait overrides is meant before that of its supertrait.
            for candidate in found:
                if candidate.item.parent.kind == "trait" and all(
                        o is candidate or o.item.parent.kind == "trait" and _is_above(
                            o.item.parent, candidate.item.parent) for o in found):
                    return candidate
            unstable = [c for c in found if "unstable" not in c.item.attributes and "unstable" not in (
                c.item.parent.attributes)]
            if len(unstable) == 1:
                return unstable[0]
            self.error("multiple applicable items in scope: `" + "`, `".join(
                c.item.path() for c in found) + "`", pos)
        return found[0]

    # Method calls

    def find_method(self, receiver, type, segment):
        """The method that `receiver.name` means: the item and the arguments of its parent.

        The receiver gets its adjustments.
        """
        name, pos = segment.name, segment.pos
        steps = list(self.dereferences(type))
        last, path = steps[-1]
        if last.kind == "infer" and last.item.kind == "type":
            self.error("type annotations needed: a method is called on a value whose type is not known yet", pos)
        plain = [(t, s, False) for t, s in steps]
        if last.kind == "array":
            plain.append((slice_of(last.args[0]), path, True))
        inherent = []
        for step, _, _ in plain:
            inherent += self.inherent(step, name)
        others = self.extensions(name, type)
        if not inherent and not others:
            self.error("no method named `" + name + "` found for `" + repr(self.engine.resolve(type)) + "`", pos)
        for step, path, unsized in plain:
            forms = [(step, None)] if not unsized else []
            forms += [(reference(step), "ref"), (reference(step, True), "ref mut")]
            if step.kind == "pointer" and step.extra:
                forms.append((pointer(step.args[0]), "constant"))
            for own, how in forms:
                for candidates in (inherent, others):
                    found = self.fitting(candidates, own, True) if candidates else None
                    if found:
                        return self.confirm(receiver, self.one(found, name, own, pos), step, path, unsized, own, how,
                                            steps, segment)
        self.error("no method named `" + name + "` found for `" + repr(self.engine.resolve(type)) + "`", pos)

    def confirm(self, receiver, candidate, step, path, unsized, own, how, steps, segment):
        args = self.applies(candidate, own, True)
        if args is None:
            args = self.engine.fresh(candidate.item.parent) if candidate.args is None else candidate.args
        path = list(path)
        if how is None and step.kind == "ref":
            path += [Adjustment("deref", step.args[0]), Adjustment("borrow", step, step.extra)]
            if step.extra:
                self.mutated_steps(receiver, path)
        elif how == "constant":
            path.append(Adjustment("constant", own))
        elif how is not None:
            mutable = how == "ref mut"
            if unsized:
                array = steps[-1][0]
                path += [Adjustment("borrow", reference(array, mutable), mutable), Adjustment("unsize", own)]
            else:
                path.append(Adjustment("borrow", own, mutable))
            if mutable:
                self.mutated_steps(receiver, path)
                self.adjust(receiver, path)
                self.mutate(receiver, True)
                return self.instantiated_method(candidate.item, args, segment, own)
        self.adjust(receiver, path)
        return self.instantiated_method(candidate.item, args, segment, own)

    def mutated_steps(self, receiver, path):
        for step in path:
            if step.kind == "overloaded":
                step.mutable = True

    def instantiated_method(self, item, parent, segment, own):
        """The arguments of a method and its signature, with its bounds as obligations."""
        args = self.lowering.arguments(item, segment, None, parent)
        args = tuple([self.normalize(a, segment.pos) for a in args])
        return item, args, self.method_signature(item, args, segment.pos, own)

    def method_signature(self, item, args, pos, own=None):
        found = signature(item).substituted(args)
        found.inputs = tuple([self.normalize(t, pos) for t in found.inputs])
        found.output = self.normalize(found.output, pos)
        if own is not None:
            self.equal(found.inputs[0], own, pos)
        self.require_all([substitute_predicate(p, args) for p in predicates(item)], pos)
        return found

    # Paths

    def find_associated(self, own, segment):
        """The function or constant that `own::name` means, with the arguments of its parent."""
        name, pos = segment.name, segment.pos
        own = self.known(own)
        for candidates in (self.inherent(own, name), self.extensions(name, own)):
            found = self.fitting(candidates, own, False) if candidates else None
            if found:
                candidate = self.one(found, name, own, pos)
                args = self.applies(candidate, own, False)
                return candidate.item, args if args is not None else self.engine.fresh(candidate.item.parent)
        if own.kind == "infer" and own.item.kind == "type":
            self.error("type annotations needed", pos)
        self.error("no function or associated item named `" + name + "` found for `" + repr(
            self.engine.resolve(own)) + "`", pos)


def _is_above(trait, below):
    """Whether `trait` is a supertrait of `below`."""
    if trait is below:
        return False
    from .items import identity
    return any(p[0] == "trait" and p[1] is trait for p in elaborate([("trait", below, identity(below))]))
