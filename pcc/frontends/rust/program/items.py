"""What items declare: generic parameters, signatures, fields and bounds, as types (Reference: items, trait bounds).

Everything is computed on demand and kept in the definition. A predicate is `("trait", trait, args)`, where `Self` is
the first argument, or `("type", associated type, args, type)`.
"""
from __future__ import annotations

from .names import TYPES, VALUES, Def, Primitive, resolve
from .parser import parsed
from .syntax import *
from .tokens import RustError, Unsupported
from .types import (NEVER, PRIMITIVES, UNIT, USIZE, array_of, function, make, pointer,
                    reference, slice_of, substitute, substitute_all, tuple_of, value)


class Param:
    """A generic parameter. `kind` is "type" or "const"."""
    __slots__ = ("index", "name", "kind", "node", "bounds")

    def __init__(self, index, name, kind, node, bounds=()):
        self.index, self.name, self.kind, self.node, self.bounds = index, name, kind, node, bounds


class GenericsOf:
    """The generic parameters of an item: `own` are its own, `names` those that it can use."""

    def __init__(self, item, parent):
        self.item, self.parent = item, parent
        self.start = parent.count if parent else 0
        self.own, self.names = [], dict(parent.names) if parent else {}

    @property
    def count(self):
        return self.start + len(self.own)

    def add(self, name, kind, node, bounds=()):
        found = Param(self.count, name, kind, node, bounds)
        self.own.append(found)
        self.names[name] = found
        return found

    def params(self):
        return (self.parent.params() if self.parent else []) + self.own


class Opaque:
    """`impl Bounds` in the result of a function: the function decides the type."""
    __slots__ = ("item", "index", "node", "hidden", "active", "bounds")

    def __init__(self, item, index, node):
        self.item, self.index, self.node = item, index, node
        self.hidden = self.bounds = None
        self.active = False

    def __repr__(self):
        return " + ".join(str(b.path) for b in self.node.bounds if b.path is not None)


class AnonymousConstant:
    """An expression in a type: the length of an array, or a generic argument."""
    __slots__ = ("lazy", "module", "item", "type", "name", "value", "active")

    def __init__(self, lazy, module, item, type):
        self.lazy, self.module, self.item, self.type = lazy, module, item, type
        self.name, self.value, self.active = "{constant}", None, False

    def path(self):
        return self.item.path() + "::{constant}" if self.item else self.name


def kept(function):
    """Compute once for each definition. A definition that needs itself is an error."""
    name = "_" + function.__name__

    def get(item):
        data = item.__dict__
        found = data.get(name, get)
        if found is get:
            data[name] = None
            try:
                found = data[name] = function(item)
            except BaseException:
                del data[name]
                raise
        return found
    get.__name__, get.__doc__ = function.__name__, function.__doc__
    return get


@kept
def generics(item):
    """The generic parameters of a definition."""
    if item.kind == "variant":
        return generics(item.parent)
    found = GenericsOf(item, generics(item.parent) if item.parent is not None else None)
    if item.kind == "trait":
        found.add("Self", "type", None)
    declared = getattr(item.node, "generics", None)
    if declared is not None:
        for parameter in declared.parameters:
            if parameter.kind != "lifetime":
                found.add(parameter.name, parameter.kind, parameter)
    if item.kind == "fn":
        for parameter in item.node.parameters:
            _anonymous_parameters(parameter.type, found)
    return found


def _anonymous_parameters(tree, found):
    """`impl Trait` in the type of a parameter is a generic parameter without a name."""
    if isinstance(tree, (list, tuple)):
        for one in tree:
            _anonymous_parameters(one, found)
    elif isinstance(tree, ImplType):
        for bound in tree.bounds:  # `impl Fn(impl Trait)` is not allowed, but `impl Iterator<Item = impl T>` is.
            _anonymous_parameters(bound.path, found)
        found.add(tree, "type", None, tree.bounds)
    elif isinstance(tree, (PathType, RefType, PointerType, SliceType, ArrayType, TupleType, Path, Segment, Arguments,
                           Constraint, DynType, Bound)):
        for name in tree.__slots__:
            _anonymous_parameters(getattr(tree, name), found)


def parameter_type(param):
    if param.kind == "const":
        return make("constant", param.index, (), (param.name, None))
    return make("param", param.index, (), param.name if isinstance(param.name, str) else "impl")


@kept
def identity(item):
    """The parameters of a definition as arguments for itself."""
    return tuple([parameter_type(p) for p in generics(item).params()])


class Lowering:
    """Turns the trees of types into types: `module` resolves names, `item` has the generic parameters.

    `unknown(kind, pos)` gives a new variable for `_` and for what is left out. Without it that is an error.
    """

    def __init__(self, item, module=None, unknown=None):
        self.item, self.module, self.unknown = item, module or item.module, unknown
        self.program = self.module.crate.program

    def error(self, message, pos):
        raise RustError(message, pos)

    # Types

    def type(self, tree):
        return _LOWER[type(tree)](self, tree)

    def path_type(self, tree):
        return self.path(tree.path)

    def reference(self, tree):
        return reference(self.type(tree.target), tree.mutable)

    def pointer(self, tree):
        return pointer(self.type(tree.target), tree.mutable)

    def slice(self, tree):
        return slice_of(self.type(tree.element))

    def array(self, tree):
        return array_of(self.type(tree.element), self.constant(tree.length, USIZE))

    def tuple(self, tree):
        return tuple_of([self.type(e) for e in tree.elements])

    def never(self, tree):
        return NEVER

    def infer(self, tree):
        if self.unknown is None:
            self.error("the placeholder `_` is not allowed in the signature of an item", tree.pos)
        return self.unknown("type", tree.pos)

    def function(self, tree):
        result = self.type(tree.result) if tree.result is not None else UNIT
        return function([self.type(p) for p in tree.parameters], result, tree.unsafe, tree.abi or "Rust", tree.variadic)

    def dyn(self, tree):
        """A trait object. Its associated types belong to its type."""
        principal, args, projections, autos = None, (), {}, []
        marker = make("dyn", None, (), ((), ()))  # Stands for `Self` in the bounds.
        for bound in self.expanded(tree.bounds):
            if bound.path is None:
                continue
            for predicate in self.bound(bound, marker):
                if predicate[0] == "trait":
                    trait = predicate[1]
                    if trait.node.automatic:
                        if trait not in autos:
                            autos.append(trait)
                    elif predicate[2][0] is marker and principal is None:
                        principal, args = trait, predicate[2][1:]
                    elif trait is not principal and predicate[2][0] is marker:
                        self.error("only auto traits can be used as additional traits in a trait object", bound.pos)
                else:
                    projections[predicate[1], predicate[2][1:]] = predicate[3]
        if principal is not None:  # The supertraits can fix associated types too.
            for predicate in elaborate([("trait", principal, (marker, *args))]):
                if predicate[0] == "type" and predicate[2][0] is marker:
                    projections.setdefault((predicate[1], predicate[2][1:]), predicate[3])
        autos.sort(key=lambda t: t.path())
        ordered = sorted(projections.items(), key=lambda p: p[0][0].path())
        return make("dyn", principal, tuple(args), (tuple(ordered), tuple(autos)))

    def expanded(self, bounds):
        """The bounds with trait aliases replaced by theirs."""
        for bound in bounds:
            if bound.path is not None:
                trait = self.trait(bound.path)
                if trait.node.alias:
                    yield from Lowering(trait).expanded(trait.node.bounds)
                    continue
            yield bound

    def implementation(self, tree):
        """`impl Bounds`: a generic parameter in an argument, an opaque type in a result."""
        param = generics(self.item).names.get(tree) if self.item else None
        if param is not None:
            return parameter_type(param)
        if self.item is None or self.item.kind not in ("fn", "type"):
            self.error("`impl Trait` is not allowed here", tree.pos)
        found = self.item.__dict__.setdefault("opaques", {})
        opaque = found.get(tree)
        if opaque is None:
            opaque = found[tree] = Opaque(self.item, len(found), tree)
        return make("opaque", opaque, identity(self.item))

    def macro(self, tree):
        return self.type(tree.call.context.expand(tree.call, "type"))

    def pattern(self, tree):
        from .evaluation import pattern_ranges
        base = self.type(tree.base)
        return make("pattern", None, (base,), pattern_ranges(self, tree.pattern, base))

    # Paths

    def self_type(self, pos):
        """What `Self` means."""
        item = self.item
        while item is not None:
            if item.kind == "trait":
                return make("param", 0, (), "Self")
            if item.kind == "impl":
                return impl_type(item)
            if item.kind in ("struct", "enum", "union"):
                return make("adt", item, identity(item))
            item = item.parent
        self.error("`Self` is only available in traits, implementations and type definitions", pos)

    def path(self, path):
        """The type that a path names."""
        segments = path.segments
        if path.qself is not None:
            own = self.type(path.qself)
            if path.through:
                trait_path = Path(path.pos, segments[:path.through], path.absolute, None, 0, path.crate)
                trait = self.trait(trait_path)
                args = self.arguments(trait, segments[path.through - 1], own)
                found = self.associated(trait, args, segments[path.through])
                return self.members(found, segments[path.through + 1:])
            return self.members(own, segments)
        first = segments[0]
        if path.crate is None and not path.absolute:
            if first.name == "Self":
                own = self.self_type(first.pos)
                item = self.item
                while item.parent is not None:
                    item = item.parent
                if len(segments) == 2 and item.kind == "impl" and item.node.trait is not None:
                    trait, args = impl_trait(item)
                    if any(p[0] == "trait" and p[2][0] is own and (TYPES, segments[1].name) in p[1].members
                           for p in elaborate([("trait", trait, args)])):
                        return self.associated(trait, args, segments[1])
                return self.members(own, segments[1:])
            param = generics(self.item).names.get(first.name) if self.item is not None else None
            if param is not None and param.kind == "type":
                return self.members(parameter_type(param), segments[1:])
        entity, used = resolve(path, TYPES, self.module)
        found = self.entity(entity, segments[used - 1] if used else None, path)
        return self.members(found, segments[used:])

    def entity(self, entity, segment, path):
        """The type of what a path resolves to, with the arguments of its last segment."""
        if isinstance(entity, Primitive):
            return PRIMITIVES[entity.name]
        if isinstance(entity, Def):
            kind = entity.kind
            if kind in ("struct", "enum", "union"):
                return make("adt", entity, self.arguments(entity, segment))
            if kind == "type":
                args = self.arguments(entity, segment)
                return substitute(type_of(entity), args)
            if kind == "foreign type":
                return make("foreign", entity)
            if kind == "trait":
                return self.dyn(DynType(path.pos, [Bound(path.pos, path)]))
        self.error("expected a type, found `" + str(path) + "`", path.pos)

    def members(self, own, segments):
        """`own::Name::...`: associated types that are found through the bounds."""
        for segment in segments:
            own = self.member(own, segment)
        return own

    def member(self, own, segment):
        name = segment.name
        candidates = {}
        for trait, args in self.traits_of(own):
            for predicate in elaborate([("trait", trait, args)]):
                if predicate[0] == "trait" and predicate[2][0] is own and (TYPES, name) in predicate[1].members:
                    candidates[predicate[1], predicate[2]] = True
        if len(candidates) > 1:  # The same trait with other arguments, or two traits.
            self.error("ambiguous associated type `" + name + "` of `" + repr(own) + "`", segment.pos)
        for trait, args in candidates:
            return self.associated(trait, args, segment)
        if self.unknown is not None and own.kind != "param":
            found = self.unknown("member", segment.pos, own, segment)
            if found is not None:
                return found
        self.error("cannot find the associated type `" + name + "` of `" + repr(own) + "`", segment.pos)

    def traits_of(self, own):
        """The traits that the bounds in scope say `own` has, without asking for more than their paths."""
        item = self.item
        while item is not None:
            if item.kind == "trait":
                if own.kind == "param" and own.item == 0:
                    yield item, identity(item)
            elif item.kind == "impl" and item.node.trait is not None and own.kind != "param" and own is impl_type(item):
                yield impl_trait(item)[:2]
            item = item.parent
        if own.kind == "param":
            item = self.item
            while item is not None:
                yield from bounds_on_parameter(item, own.item)
                item = item.parent
        elif own.kind in ("projection", "opaque"):
            for predicate in item_bounds(own):
                if predicate[0] == "trait" and predicate[2][0] is own:
                    yield predicate[1], predicate[2]
            for predicate in self.predicates_in_scope():
                if predicate[0] == "trait" and predicate[2][0] is own:
                    yield predicate[1], predicate[2]

    def predicates_in_scope(self):
        """Bounds on other types than parameters. While they are being computed there are none."""
        item = self.item
        if item is not None and item.__dict__.get("_predicates", item) is not None:
            return predicates(item)
        return ()

    def associated(self, trait, args, segment):
        """`<args[0] as trait>::segment`."""
        for predicate in elaborate([("trait", trait, args)]):
            if predicate[0] == "trait" and predicate[2][0] is args[0]:
                member = predicate[1].members.get((TYPES, segment.name))
                if member is not None:
                    own = self.arguments(member, segment, None, predicate[2])
                    return make("projection", member, own)
        self.error("cannot find the associated type `" + segment.name + "` in the trait `" + trait.name + "`",
                   segment.pos)

    def trait(self, path):
        entity, used = resolve(path, TYPES, self.module)
        if not isinstance(entity, Def) or entity.kind != "trait" or used != len(path.segments):
            self.error("expected a trait, found `" + str(path) + "`", path.pos)
        return entity

    def arguments(self, item, segment, own=None, outer=()):
        """The generic arguments of `item`: `outer` for its parent, `own` for `Self`, then those that are written."""
        needed = generics(item)
        written = segment.arguments if segment is not None else None
        given = list(written.types) if written is not None else []
        if not needed.own:
            if given:
                self.error("`" + item.name + "` takes no generic arguments", written.pos)
            return tuple(outer)
        found = list(outer)
        params = needed.own
        if own is not None:
            found.append(own)
            params = params[1:]
        anonymous = [p for p in params if not isinstance(p.name, str)]
        if len(given) > len(params) - len(anonymous):
            self.error("`" + item.name + "` takes %d generic arguments, but %d were given" % (
                len(params), len(given)), written.pos)
        for position, param in enumerate(params):
            if position < len(given):
                if param.kind == "const":
                    found.append(self.constant(given[position], const_parameter_type(item, param)))
                else:
                    if isinstance(given[position], Lazy):
                        self.error("expected a type, found a constant", given[position].pos)
                    found.append(self.type(given[position]))
                continue
            default = param.node.default if param.node is not None else None
            if default is not None and (self.unknown is None or written is not None and given or self.defaults):
                found.append(substitute(default_of(item, param), tuple(found)))
            elif self.unknown is not None:
                found.append(self.unknown("constant" if param.kind == "const" else "type", segment.pos,
                                          const_parameter_type(item, param) if param.kind == "const" else None))
            else:
                self.error("missing generic argument `" + str(param.name) + "` of `" + item.name + "`",
                           segment.pos if segment is not None else item.pos)
        return tuple(found)

    defaults = False  # Whether what is left out in a body gets its default: in types, but not in expressions.

    # Constants

    def constant(self, tree, type):
        """A constant in a type: a literal, a parameter, or something to evaluate."""
        if isinstance(tree, InferType) or isinstance(tree, Lazy) and len(tree.tokens) == 1 and (
                tree.tokens[0].text == "_" and tree.tokens[0].kind == "identifier"):
            return self.unknown("constant", tree.pos, type) if self.unknown is not None else self.infer(tree)
        if isinstance(tree, PathType):
            path = tree.path
            expression = PathExpression(tree.pos, path)
        elif isinstance(tree, Lazy):
            expression = parsed(tree)
        else:
            self.error("expected a constant", tree.pos)
        while isinstance(expression, (Parenthesized, Block)) and (
                not isinstance(expression, Block) or not expression.statements and expression.value is not None
                and not expression.kind):
            expression = expression.value
        if isinstance(expression, Literal) and expression.kind in ("integer", "bool", "char", "byte"):
            return value(int(expression.value), type)
        if isinstance(expression, Unary) and expression.operator == "-" and isinstance(expression.operand, Literal):
            return value(-expression.operand.value, type)
        if isinstance(expression, PathExpression) and self.item is not None:
            path = expression.path
            if len(path.segments) == 1 and path.qself is None and path.crate is None:
                param = generics(self.item).names.get(path.segments[0].name)
                if param is not None and param.kind == "const":
                    return parameter_type(param)
        lazy = tree if isinstance(tree, Lazy) else Lazy(tree.pos, [], None, expression)
        if lazy.owner is None:
            lazy.owner = AnonymousConstant(lazy, self.module, self.item, type)
        # Such an expression cannot use the generic parameters around it.
        return make("unevaluated", lazy.owner, ())

    # Bounds

    def bound(self, bound, own):
        """The predicates that `own: bound` means."""
        path = bound.path
        if path is None or bound.modifier == "?":
            return []
        trait = self.trait(path)
        if trait.node.alias:
            args = self.arguments(trait, path.segments[-1], own)
            return [p for inner in trait.node.bounds for p in substitute_predicates(
                Lowering(trait).bound(inner, make("param", 0, (), "Self")), args)]
        segment = path.segments[-1]
        args = self.arguments(trait, segment, own)
        found = [("trait", trait, args)]
        if segment.arguments is not None:
            for constraint in segment.arguments.constraints:
                found += self.constraint(constraint, trait, args)
        return found

    def constraint(self, constraint, trait, args):
        named = Segment(constraint.pos, constraint.name, 0, constraint.arguments)
        for predicate in elaborate([("trait", trait, args)]):
            if predicate[0] == "trait" and (VALUES, constraint.name) in predicate[1].members:
                raise Unsupported("a bound on an associated constant", constraint.pos)
        projection = self.associated(trait, args, named)
        if constraint.value is not None:
            return [("type", projection.item, projection.args, self.type(constraint.value))]
        found = []
        for bound in constraint.bounds:
            found += self.bound(bound, projection)
        return found


_LOWER = {PathType: Lowering.path_type, RefType: Lowering.reference, PointerType: Lowering.pointer,
          SliceType: Lowering.slice, ArrayType: Lowering.array, TupleType: Lowering.tuple, NeverType: Lowering.never,
          InferType: Lowering.infer, FunctionType: Lowering.function, DynType: Lowering.dyn,
          ImplType: Lowering.implementation, MacroType: Lowering.macro, PatternType: Lowering.pattern}


def const_parameter_type(item, param):
    data = item.__dict__.setdefault("const_types", {})
    if param.index not in data:
        owner = item
        while not any(p is param for p in generics(owner).own):
            owner = owner.parent
        data[param.index] = Lowering(owner).type(param.node.type)
    return data[param.index]


def default_of(item, param):
    data = item.__dict__.setdefault("defaults", {})
    if param.index not in data:
        lowering = Lowering(item)
        if param.kind == "const":
            data[param.index] = lowering.constant(param.node.default, const_parameter_type(item, param))
        else:
            data[param.index] = lowering.type(param.node.default)
    return data[param.index]


def substitute_predicate(predicate, args):
    if predicate[0] == "trait":
        return "trait", predicate[1], substitute_all(predicate[2], args)
    return "type", predicate[1], substitute_all(predicate[2], args), substitute(predicate[3], args)


def substitute_predicates(found, args):
    return [substitute_predicate(p, args) for p in found]


# Implementations

@kept
def impl_type(item):
    """The type that an implementation is for."""
    return Lowering(item).type(item.node.type)


@kept
def impl_trait(item):
    """The trait of an implementation, and its arguments with the type first. None if it is inherent."""
    path = item.node.trait
    if path is None:
        return None
    lowering = Lowering(item)
    trait = lowering.trait(path)
    return trait, lowering.arguments(trait, path.segments[-1], impl_type(item))


# Bounds

@kept
def super_predicates(trait):
    """What `trait Name: ... where Self: ...` says about `Self`."""
    lowering, own, found = Lowering(trait), make("param", 0, (), "Self"), []
    for bound in trait.node.bounds:
        found += lowering.bound(bound, own)
    for predicate in trait.node.generics.where:
        if isinstance(predicate.type, PathType) and str(predicate.type.path) == "Self":
            for bound in predicate.bounds:
                found += lowering.bound(bound, own)
    return found


@kept
def super_traits(trait):
    """The traits after the colon, for finding associated types: nothing about them may be computed yet."""
    return [p for p in super_predicates(trait) if p[0] == "trait"]


def elaborate(found):
    """The predicates and all that they imply through supertraits."""
    order, seen, waiting = [], set(), list(reversed(found))
    while waiting:
        predicate = waiting.pop()
        if predicate in seen:
            continue
        seen.add(predicate)
        order.append(predicate)
        if predicate[0] == "trait":
            above = super_predicates(predicate[1])
            if above:
                waiting += reversed(substitute_predicates(above, predicate[2]))
    return order


def bounds_on_parameter(item, index):
    """The traits that the bounds of one item give a parameter, found without computing its other bounds."""
    active = item.__dict__.setdefault("bounding", {})
    if index in active:
        return active[index] or ()
    active[index] = found = []
    declared = getattr(item.node, "generics", None)
    lowering = Lowering(item)
    own = None
    for param in generics(item).own:
        if param.index == index:
            own = parameter_type(param)
            for bound in (param.node.bounds if param.node is not None else param.bounds):
                found += [p[1:3] for p in lowering.bound_traits(bound, own)]
    if own is None:
        for param in generics(item).params():
            if param.index == index:
                own = parameter_type(param)
    if declared is not None and own is not None:
        for predicate in declared.where:
            tree = predicate.type
            if isinstance(tree, PathType) and tree.path.qself is None and len(tree.path.segments) == 1:
                param = generics(item).names.get(tree.path.segments[0].name)
                if param is not None and param.index == index or (
                        tree.path.segments[0].name == "Self" and index == 0 and own.extra == "Self"):
                    for bound in predicate.bounds:
                        found += [p[1:3] for p in lowering.bound_traits(bound, own)]
    return found


def _bound_traits(self, bound, own):
    """The trait of a bound without its constraints."""
    if bound.path is None or bound.modifier == "?":
        return []
    trait = self.trait(bound.path)
    if trait.node.alias:
        return [p for p in self.bound(bound, own) if p[0] == "trait"]
    return [("trait", trait, self.arguments(trait, bound.path.segments[-1], own))]


Lowering.bound_traits = _bound_traits


def _is_relaxed(bounds, program, lowering):
    """Whether bounds drop the implied `Sized`."""
    for bound in bounds:
        if bound.path is None:
            continue
        if bound.modifier == "?":
            return True
        if bound.path.segments[-1].name in ("MetaSized", "PointeeSized"):
            return True
    return False


@kept
def predicates(item):
    """What the generic parameters of an item must fulfil, with those of its parent."""
    if item.kind == "variant":
        return predicates(item.parent)
    found = list(predicates(item.parent)) if item.parent is not None else []
    lowering, program = Lowering(item), item.crate.program
    sized = program.lang.get("sized")
    if item.kind == "trait":
        found.append(("trait", item, identity(item)))
    declared = getattr(item.node, "generics", None)
    where = declared.where if declared is not None else []
    for param in generics(item).own:
        if param.kind == "const" or param.name == "Self":
            continue
        own = parameter_type(param)
        bounds = list(param.node.bounds if param.node is not None else param.bounds)
        for bound in bounds:
            found += lowering.bound(bound, own)
        for predicate in where:
            if isinstance(predicate.type, PathType) and str(predicate.type.path) == param.name and (
                    predicate.type.path.qself is None):
                bounds += predicate.bounds
        if sized is not None and not _is_relaxed(bounds, program, lowering):
            found.append(("trait", sized, (own,)))
    for predicate in where:
        if isinstance(predicate.type, str):
            continue
        own = lowering.type(predicate.type)
        for bound in predicate.bounds:
            found += lowering.bound(bound, own)
    return list(dict.fromkeys(found))


@kept
def declared_bounds(item):
    """The bounds of an associated type, about the projection of it."""
    lowering, own, found = Lowering(item), make("projection", item, identity(item)), []
    bounds = list(item.node.bounds)
    for bound in bounds:
        found += lowering.bound(bound, own)
    sized = item.crate.program.lang.get("sized")
    where = [p for p in item.parent.node.generics.where + item.node.generics.where if isinstance(p.type, PathType)
             and str(p.type.path) == "Self::" + item.name]
    for predicate in where:
        bounds += predicate.bounds
        for bound in predicate.bounds:
            found += lowering.bound(bound, own)
    if sized is not None and not _is_relaxed(bounds, None, lowering):
        found.append(("trait", sized, (own,)))
    return found


def item_bounds(type):
    """What is known about an associated type or an opaque type from its declaration."""
    item = type.item
    if type.kind == "projection":
        return substitute_predicates(declared_bounds(item), type.args)
    if item.bounds is None:
        lowering, own = Lowering(item.item), make("opaque", item, identity(item.item))
        item.bounds = found = []
        for bound in item.node.bounds:
            found += lowering.bound(bound, own)
        sized = item.item.crate.program.lang.get("sized")
        if sized is not None and not _is_relaxed(item.node.bounds, None, lowering):
            found.append(("trait", sized, (own,)))
    return substitute_predicates(item.bounds, type.args)


# Types of items

class FieldOf:
    __slots__ = ("name", "type", "visibility", "node", "index")

    def __init__(self, name, type, visibility, node, index):
        self.name, self.type, self.visibility, self.node, self.index = name, type, visibility, node, index


@kept
def fields(item):
    """The fields of a struct, a union or a variant."""
    owner = item.parent if item.kind == "variant" else item
    lowering, crate = Lowering(owner), item.crate
    return [FieldOf(f.name, lowering.type(f.type),
                    None if item.kind == "variant" else crate.visibility(f.visibility, item.module), f, n)
            for n, f in enumerate(item.node.fields)]


@kept
def type_of(item):
    """The type of a constant or a static, or what an alias stands for."""
    kind = item.kind
    if kind in ("const", "static"):
        return Lowering(item).type(item.node.type)
    if kind == "type":
        if item.node.type is None:
            raise RustError("the associated type `" + item.name + "` has no value here", item.pos)
        return Lowering(item).type(item.node.type)
    if kind in ("struct", "enum", "union"):
        return make("adt", item, identity(item))
    raise RustError("`" + item.name + "` is not a type", item.pos)


class Signature:
    """Of a function: the types of the parameters, with that of `self` first."""
    __slots__ = ("inputs", "output", "unsafe", "abi", "variadic", "receiver")

    def __init__(self, inputs, output, unsafe=False, abi="Rust", variadic=False, receiver=False):
        self.inputs, self.output, self.unsafe, self.abi = inputs, output, unsafe, abi
        self.variadic, self.receiver = variadic, receiver

    def substituted(self, args):
        return Signature(substitute_all(self.inputs, args), substitute(self.output, args), self.unsafe, self.abi,
                         self.variadic, self.receiver)

    def pointer(self):
        return function(self.inputs, self.output, self.unsafe, self.abi, self.variadic)


@kept
def signature(item):
    """The signature of a function. That of a struct or a variant is that of its constructor."""
    if item.kind in ("struct", "variant"):
        owner = item.parent if item.kind == "variant" else item
        return Signature(tuple([f.type for f in fields(item)]), make("adt", owner, identity(owner)))
    node, lowering = item.node, Lowering(item)
    if "async" in node.qualifiers:
        raise Unsupported("an async function", item.pos)
    inputs = []
    if node.receiver is not None:
        inputs.append(receiver_type(lowering, node.receiver))
    inputs += [lowering.type(p.type) for p in node.parameters if p.type is not None]
    output = lowering.type(node.result) if node.result is not None else UNIT
    foreign = getattr(item, "foreign", None)
    abi = node.abi or "Rust"
    unsafe = "unsafe" in node.qualifiers
    if foreign is not None:
        abi, unsafe = foreign.abi, "safe" not in node.qualifiers
    return Signature(tuple(inputs), output, unsafe, abi, node.variadic, node.receiver is not None)


def receiver_type(lowering, receiver):
    if receiver.type is not None:
        return lowering.type(receiver.type)
    own = lowering.self_type(receiver.pos)
    return reference(own, receiver.mutable) if receiver.reference else own


@kept
def variants(item):
    """The variants of an enum in order."""
    return [item.members[v.name] for v in item.node.variants]


def _number(token):
    while token.kind == "group":
        token = token.items[0]
    return token.value[1]


class Representation:
    """What `#[repr(...)]` says."""
    __slots__ = ("c", "transparent", "integer", "packed", "align", "simd")

    def __init__(self, item):
        self.c = self.transparent = self.simd = False
        self.integer = self.packed = self.align = None
        for word, rest in item.attributes.words("repr"):
            if word == "C":
                self.c = True
            elif word == "transparent":
                self.transparent = True
            elif word == "simd":
                self.simd = True
            elif word == "packed":
                self.packed = _number(rest[0].items[0]) if rest else 1
            elif word == "align":
                self.align = max(self.align or 1, _number(rest[0].items[0]))
            elif word in PRIMITIVES:
                self.integer = word
            elif word != "Rust":
                raise RustError("unrecognized representation hint `" + word + "`", item.pos)


@kept
def representation(item):
    return Representation(item)
