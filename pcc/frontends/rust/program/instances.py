"""What a call runs once all types are known (Reference: trait implementations, object safety, closures).

An `Instance` is one function of the finished program. Some are not written anywhere: the destruction of a value, a
call through `FnOnce` of something else than a closure, the `clone` of a tuple. Their bodies are made here as `Mir`,
so that whatever runs functions runs these too.
"""
from __future__ import annotations

from .items import generics, impl_trait, predicates, signature, variants
from .items import elaborate as elaborate_predicates
from .lowering import lowered, lowered_closure, nothing
from .mir import Block, Mir, Paths, Variable
from .names import VALUES
from .tokens import RustError
from .traits import MAYBE, NO, YES, Engine, Unproved, substitute_predicate
from .types import (BOOL, UNIT, USIZE, describe, make, pointer, reference, substitute)


class Instance:
    """`kind` is "fn", "closure", "intrinsic", "foreign", "shim" or "virtual".

    `args` replace the generic parameters in `mir`. A shim has none left. `slot` is the place of a virtual method.
    """
    __slots__ = ("kind", "item", "args", "mir", "name", "slot", "inputs", "output", "tracked", "data", "outside")

    def __init__(self, kind, item, args, name):
        self.kind, self.item, self.args, self.name = kind, item, args, name
        self.mir, self.slot, self.inputs, self.output, self.tracked, self.data = None, None, None, None, False, None
        self.outside = None  # The function of a header that a call goes to: see `interfaces`.

    def __repr__(self):
        return self.name + ("<" + ", ".join(map(describe, self.args)) + ">" if self.args else "")


class Shim:
    """A body that nobody wrote."""

    def __init__(self, name, inputs, output):
        self.mir = Mir(self, 0)
        self.name = name
        self.mir.locals = [Variable(output), *[Variable(t) for t in inputs]]
        self.mir.parameters = len(inputs)
        self.ways = Paths(self.mir)
        self.block = self.fresh()

    def path(self):
        return self.name

    def fresh(self):
        self.mir.blocks.append(Block())
        return len(self.mir.blocks) - 1

    def local(self, type):
        self.mir.locals.append(Variable(type))
        return len(self.mir.locals) - 1, ()

    def set(self, place, value):
        self.mir.blocks[self.block].statements.append(("set", place, value, 0))

    def end(self, end):
        self.mir.blocks[self.block].end = end

    def follow(self, kind, *rest):
        following = self.fresh()
        self.end((kind, *rest, following) if kind != "call" else (kind, *rest, following, 0))
        self.block = following

    def call(self, place, function, *operands):
        self.follow("call", function, operands, place)

    def drop(self, place):
        self.follow("drop", place)

    def finish(self):
        self.end(("return",))
        return self.mir


class Table:
    """The functions of a trait object: `entries` are "drop", "size", "align", instances and the tables of supertraits."""
    __slots__ = ("type", "entries")

    def __init__(self, type, entries):
        self.type, self.entries = type, entries


def own_count(item):
    """The number of parameters that an item adds to those of its trait."""
    return len(generics(item).own)


class Instances:
    def __init__(self, program, layouts):
        self.program, self.layouts = program, layouts
        self.engine = Engine(program, program.concrete)
        self.found, self.tables, self.methods = {}, {}, {}

    def normal_args(self, args):
        normal = self.layouts.normal
        return tuple([normal(a) for a in args])

    def make(self, kind, item, args):
        key = kind, item, args
        found = self.found.get(key)
        if found is None:
            found = self.found[key] = Instance(kind, item, args, item.path())
            node = getattr(item, "node", None)
            if kind in ("fn", "foreign", "intrinsic"):
                interface = item.crate.interface
                if interface is not None:
                    found.outside = interface.function(item)
                found.tracked = "track_caller" in item.attributes
                if kind == "fn" and not found.tracked and item.parent is not None and item.parent.kind == "impl":
                    trait = impl_trait(item.parent)
                    declared = trait and trait[0].members.get((VALUES, item.name))
                    found.tracked = bool(declared) and "track_caller" in declared.attributes
            elif kind == "closure":
                found.tracked = "track_caller" in getattr(node, "attributes", ()) if node is not None else False
        return found

    def shim(self, key, name, inputs, output, build):
        """A made function. `build` fills in the body, given the `Shim`."""
        found = self.found.get(key)
        if found is None:
            found = self.found[key] = Instance("shim", None, (), name)
            shim = Shim(name, inputs, output)
            found.inputs, found.output = tuple(inputs), output
            build(shim)
            found.mir = shim.finish()
        return found

    def body(self, instance):
        """The control flow of an instance."""
        if instance.mir is None:
            instance.mir = lowered(instance.item) if instance.kind == "fn" else lowered_closure(instance.item)
        return instance.mir

    def types(self, instance):
        """The types of the parameters and of the result."""
        if instance.inputs is None:
            normal, args = self.layouts.normal, instance.args
            if instance.kind == "closure":
                own = make("closure", instance.item, args)
                kind = instance.item.kind
                inputs = [own if kind == 2 else reference(own, kind == 1), *instance.item.inputs]
                output = instance.item.output
            else:
                known = signature(instance.item)
                inputs, output = known.inputs, known.output
            instance.inputs = tuple([normal(substitute(t, args)) for t in inputs])
            instance.output = normal(substitute(output, args))
        return instance.inputs, instance.output

    # Which function a name means

    def resolve(self, item, args):
        """The instance for a function with all its generic arguments."""
        args = self.normal_args(args)
        parent = item.parent
        if item.kind != "fn":
            return self.constructor(make("item", item, args))
        if item is self.program.lang.get("drop_in_place"):
            return self.glue(args[0])
        if parent is None or parent.kind != "trait":
            return self.function(item, args)
        key = item, args
        found = self.methods.get(key)
        if found is None:
            found = self.methods[key] = self.method(item, parent, args)
        return found

    def function(self, item, args):
        if "rustc_intrinsic" in item.attributes:
            return self.make("intrinsic", item, args)
        if item.node.body is None:
            return self.make("foreign", item, args)
        return self.make("fn", item, args)

    def method(self, item, trait, args):
        count = generics(trait).count
        given, own = args[:count], args[0]
        name = self.program.lang_name(trait)
        if name in ("fn", "fn_mut", "fn_once") and own.kind in ("item", "function", "closure"):
            return self.callable(name, own, args[1])
        if name == "clone" and own.kind in ("tuple", "closure", "item", "function") and item.name == "clone":
            return self.clone(own)
        if name == "fn_ptr_trait":
            return self.address(own)
        engine = self.engine
        mark = engine.mark()
        try:
            candidate = engine.select(trait, given, 0, ())
            if candidate is NO or candidate is MAYBE:
                raise RustError("internal error: no " + ("single " if candidate is MAYBE else "") + "implementation of `" + (
                    trait.path()) + "` for `" + "`, `".join(map(describe, given)) + "`")
            if candidate[0] == "object":
                return self.virtual(item, own, args)
            if candidate[0] == "impl":
                impl = candidate[1]
                while impl is not None:
                    member = impl.members.get((VALUES, item.name))
                    if member is not None:
                        fresh, nested = engine.commit_impl(impl, given)
                        engine.fulfil(nested)
                        found = tuple([engine.resolve(a) for a in fresh]) + args[count:]
                        return self.function(member, self.normal_args(found))
                    impl = engine.wider_impl(impl, trait, given)
        finally:
            engine.undo(mark)
        if item.node.body is None:
            raise RustError("internal error: `" + item.path() + "` has no body for `" + describe(own) + "`")
        return self.function(item, args)

    # Functions as values of the traits `Fn`, `FnMut` and `FnOnce`

    def callable(self, name, own, packed):
        """`Fn::call` and its relatives: the arguments come as one tuple."""
        output = self.layouts.normal(self.engine.call_signature(own)[1])
        by = {"fn": reference(own), "fn_mut": reference(own, True), "fn_once": own}[name]

        def build(shim):
            parts = [("move", (2, (("field", n),))) for n in range(len(packed.args))]
            whole = (1, ()) if name == "fn_once" else (1, (("deref",),))
            if own.kind != "closure":
                function = nothing(own) if own.kind == "item" else ("copy", whole)
                shim.call((0, ()), function, *parts)
                return
            kind = own.item.kind
            if kind == 2:
                shim.call((0, ()), ("closure", own), ("move", (1, ())), *parts)
                return
            if name == "fn_once":
                borrowed = shim.local(reference(own, kind == 1))
                shim.set(borrowed, ("ref", (1, ()), kind == 1))
            else:
                borrowed = 1, ()
            if name != "fn_once":
                shim.call((0, ()), ("closure", own), ("move", borrowed), *parts)
                return
            call, cleanup = shim.block, shim.ways.drop((1, ()), (None, shim.ways.resume()))[1]
            shim.call((0, ()), ("closure", own), ("move", borrowed), *parts)
            shim.mir.blocks[call].unwind = cleanup
            shim.drop((1, ()))
        return self.shim(("callable", name, own, packed), describe(own) + "::" + name, [by, packed], output, build)

    def pointer_shim(self, own):
        """A closure without captures as a plain function."""
        inputs = [self.layouts.normal(substitute(t, own.args)) for t in own.item.inputs]
        output = self.layouts.normal(substitute(own.item.output, own.args))

        def build(shim):
            borrowed = shim.local(own)
            if own.item.kind < 2:
                one = shim.local(reference(own, own.item.kind == 1))
                shim.set(one, ("ref", borrowed, own.item.kind == 1))
                borrowed = one
            shim.call((0, ()), ("closure", own), ("move", borrowed), *[("move", (n + 1, ())) for n in range(len(inputs))])
        return self.shim(("pointer", own), describe(own) + "::{pointer}", inputs, output, build)

    def constructor(self, own):
        """`Some` as a function."""
        found, output = self.engine.call_signature(own)
        inputs, output = [self.layouts.normal(t) for t in found.args], self.layouts.normal(output)

        def build(shim):
            shim.set((0, ()), ("adt", own.item, output, [("move", (n + 1, ())) for n in range(len(inputs))]))
        return self.shim(("constructor", own), describe(own), inputs, output, build)

    def untracked(self, instance):
        """A function that takes the place of its caller, for a caller that does not know it."""
        if not instance.tracked:
            return instance
        inputs, output = self.types(instance)

        def build(shim):
            shim.call((0, ()), ("instance", instance), *[("move", (n + 1, ())) for n in range(len(inputs))])
        return self.shim(("untracked", instance), instance.name + "::{untracked}", inputs, output, build)

    def clone(self, own):
        def build(shim):
            place = 1, (("deref",),)
            if own.kind in ("item", "function") or self.engine.holds(self.program.lang["copy"], own):
                shim.set((0, ()), ("use", ("copy", place)))
                return
            function = self.program.lang["clone"].members[VALUES, "clone"]
            operands = []
            for number, type in enumerate(self.layouts.field_types(own)):
                one, made = shim.local(reference(type)), shim.local(type)
                shim.set(one, ("ref", (1, (("deref",), ("field", number))), False))
                shim.call(made, nothing(make("item", function, (type,))), ("move", one))
                operands.append(("move", made))
            shim.set((0, ()), ("tuple", tuple(operands)) if own.kind == "tuple" else ("closure", own, tuple(operands)))
        return self.shim(("clone", own), describe(own) + "::clone", [reference(own)], own, build)

    def address(self, own):
        """`FnPtr::addr`."""
        output = pointer(UNIT)

        def build(shim):
            shim.set((0, ()), ("cast", "pointer", ("copy", (1, ())), output))
        return self.shim(("address", own), describe(own) + "::addr", [own], output, build)

    # Destruction

    def needs_drop(self, type):
        """Whether the destruction of a value does anything."""
        table = self.tables.setdefault("drop", {})
        found = table.get(type)
        if found is None:
            table[type] = False
            found = table[type] = self.find_needs_drop(type)
        return found

    def find_needs_drop(self, type):
        kind = type.kind
        if kind == "adt":
            item = type.item
            if item is self.program.lang.get("manually_drop") or item.kind == "union":
                return False
            if self.program.impls_of(self.program.lang["drop"], type):
                return True
            types = self.layouts.field_types
            if item.kind == "enum":
                return any(self.needs_drop(t) for v in variants(item) for t in types(type, v))
            return any(map(self.needs_drop, types(type)))
        if kind in ("tuple", "closure"):
            return any(map(self.needs_drop, self.layouts.field_types(type)))
        if kind == "array":
            return type.args[1].item != 0 and self.needs_drop(type.args[0])
        return kind == "slice" and self.needs_drop(type.args[0]) or kind == "dyn"

    def glue(self, type):
        """The function that destroys what a pointer refers to."""
        def build(shim):
            if self.needs_drop(type):
                after = shim.fresh()
                shim.end(("goto", self.destroy(shim, type, (after, shim.ways.resume()))[0]))
                shim.block = after
        return self.shim(("drop", type), "drop<" + describe(type) + ">", [pointer(type, True)], UNIT, build)

    def destroy(self, shim, type, following):
        """The blocks that destroy the value behind the parameter, before the pair of blocks that follow."""
        whole = 1, (("deref",),)
        if type.kind == "dyn":
            return shim.ways.drop(whole, following)
        if type.kind in ("array", "slice"):
            return self.drop_elements(shim, type, whole, following)
        item, lang = type.item, self.program.lang
        own = type.kind == "adt" and self.program.impls_of(lang["drop"], type)
        is_box = own and item is lang.get("owned_box")
        if type.kind == "adt" and item.kind == "enum":
            following = self.drop_enum(shim, type, whole, following)
        else:
            following = self.drop_fields(shim, type, whole, None, following, 1 if is_box else 0)
        if own:
            one = shim.local(reference(type, True))
            method = lang["drop"].members[VALUES, "drop"]
            following = shim.ways.call(nothing(make("item", method, (type,))), (("move", one),), shim.local(UNIT),
                                       following, [("set", one, ("ref", whole, True), 0)])
        if is_box:
            following = shim.ways.drop((1, (("deref",), ("deref",))), following)
        return following

    def drop_fields(self, shim, type, whole, variant, following, first=0):
        steps = whole[1] if variant is None else (*whole[1], ("variant", variant))
        types = self.layouts.field_types(type, variants(type.item)[variant] if variant is not None else None)
        for number in range(len(types) - 1, first - 1, -1):
            if self.needs_drop(types[number]):
                following = shim.ways.drop((whole[0], (*steps, ("field", number))), following)
        return following

    def drop_enum(self, shim, type, whole, following):
        cases = []
        for number, variant in enumerate(variants(type.item)):
            entry = self.drop_fields(shim, type, whole, number, following)
            if entry != following:
                cases.append((number, entry))
        which = shim.local(USIZE)
        return shim.ways.choose(("copy", which), cases, following, [("set", which, ("variant", whole), 0)])

    def drop_elements(self, shim, type, whole, following):
        """A loop for each way. After a panic the second one goes on with the next element."""
        number, this, length, more = shim.local(USIZE), shim.local(USIZE), shim.local(USIZE), shim.local(BOOL)
        ways, one = shim.ways, ("constant", ("scalar", 1), USIZE)
        loops = ways.new(None), ways.new(None)
        inside = ways.drop((whole[0], (*whole[1], ("index", this[0]))), loops)
        blocks = shim.mir.blocks
        blocks[inside[0]].unwind = loops[1]
        for way in (0, 1):
            entry = ways.new(("goto", inside[way]), [
                ("set", this, ("use", ("copy", number)), 0),
                ("set", number, ("binary", "+", ("copy", number), one), 0)])
            block = blocks[loops[way]]
            block.statements = [("set", more, ("binary", "<", ("copy", number), ("copy", length)), 0)]
            block.end = "switch", ("copy", more), ((0, following[way]),), entry
        start = [("set", number, ("use", ("constant", ("scalar", 0), USIZE)), 0), ("set", length, ("length", whole), 0)]
        return tuple([ways.new(("goto", loop), start) for loop in loops])

    # Trait objects

    def supertraits(self, type):
        """The traits behind an object type, the principal one first, with their arguments."""
        if type.item is None:
            return []
        found = elaborate_predicates([("trait", type.item, (type, *type.args))])
        return [(p[1], self.normal_args(p[2])) for p in found if p[0] == "trait"]

    def slots(self, type):
        """The methods and the tables of an object type, in order. The first three entries are for every table."""
        found = self.tables.get(type)
        if found is None:
            found, traits = ["drop", "size", "align"], self.supertraits(type)
            for trait, args in traits:
                found += [(member, args) for member in self.object_methods(trait)]
            found += [("table", trait, args) for trait, args in traits[1:]]
            self.tables[type] = found
        return found

    def object_methods(self, trait):
        """The methods that can be called on an object."""
        found = self.tables.get(trait)
        if found is None:
            sized = self.program.lang["sized"]
            found = []
            for (space, _), member in trait.members.items():
                if space != VALUES or member.kind != "fn" or member.node.receiver is None:
                    continue
                own = [p for p in generics(member).own if p.kind != "lifetime"]
                if own or any(p[0] == "trait" and p[1] is sized and p[2][0].kind == "param" and p[2][0].item == 0
                              for p in predicates(member)):
                    continue
                found.append(member)
            self.tables[trait] = found
        return found

    def virtual(self, item, own, args):
        found = self.make("virtual", item, args)
        if found.slot is None:
            count = generics(item.parent).count
            for number, entry in enumerate(self.slots(own)):
                if entry[0] is item and entry[1] == args[:count]:
                    found.slot = number
                    break
            else:
                if item.node.body is not None:  # A method that needs `Self: Sized` elsewhere, or a generic one.
                    return self.function(item, args)
                raise RustError("internal error: `" + item.path() + "` is not in the table of `" + describe(own) + "`")
        return found

    def table_slot(self, own, trait, args):
        """Where the table of `own` has the table of a supertrait."""
        for number, entry in enumerate(self.slots(own)):
            if entry[0] == "table" and entry[1] is trait and entry[2][1:] == args:
                return number
        raise RustError("internal error: no table for a supertrait of `" + describe(own) + "`")

    def table(self, type, object):
        """The table of the type `type` seen as the trait object `object`."""
        key = "table", type, object.item, object.args
        found = self.found.get(key)
        if found is None:
            found = self.found[key] = Table(type, [])
            for entry in self.slots(object):
                if isinstance(entry, str):
                    found.entries.append(entry)
                elif entry[0] == "table":
                    wider = make("dyn", entry[1], entry[2][1:], ((), ()))
                    found.entries.append(self.table(type, wider))
                else:
                    member, args = entry
                    found.entries.append(self.entry(member, (type, *args[1:])))
        return found

    def entry(self, member, args):
        """The function for a slot. It takes the object as a thin pointer."""
        try:
            instance = self.untracked(self.resolve(member, args))
        except (Unproved, RustError):
            if any(not self.engine.evaluate(substitute_predicate(p, args), 0, ()) == YES for p in predicates(member)):
                return None  # Its bounds do not hold for this type, so nobody can call it.
            raise
        inputs, output = self.types(instance)
        if member.node.receiver is None or inputs[0] is not args[0]:
            return instance

        def build(shim):
            shim.call((0, ()), ("instance", instance), ("move", (1, (("deref",),))), *[
                ("move", (n + 1, ())) for n in range(1, len(inputs))])
        return self.shim(("by value", instance), instance.name + "::{object}", [
            pointer(args[0], True), *inputs[1:]], output, build)
