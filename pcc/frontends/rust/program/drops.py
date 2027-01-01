"""Which destructions happen, and to what (Reference: destructors, partially initialized values).

`lowering` writes down the destruction of every variable on every way out of its scope. Here a dataflow analysis finds
out which of them have a value there. What is known when the program is compiled needs no test. Otherwise a flag, a
`bool` in the function, follows the value. A struct whose fields were moved in part is destroyed field by field.

A panic in a call destroys all that has a value there, the last first. `lowering` does not write that down: it follows
from the analysis, for every call on its own, and calls with the same values share the blocks.

The analysis works on paths: the variables that are destroyed, and those parts of them that are moved on their own.
"""
from __future__ import annotations

from .items import fields, variants
from .mir import Block, Paths, place_text, retargeted, simplify, successors
from .names import VALUES
from .tokens import RustError
from .types import BOOL, USIZE, reference, substitute


class Path:
    """`bit` is its place in the states, `tree` has the bits of all its parts too. A `loose` one is a value on its way
    from one expression to the next, which only a panic destroys. If a part of it is moved, it counts as moved."""
    __slots__ = ("place", "type", "parts", "bit", "tree", "loose")

    def __init__(self, place, type, bit):
        self.place, self.type, self.bit, self.tree, self.parts, self.loose = place, type, bit, bit, {}, False


def _operands(value):
    kind = value[0]
    if kind in ("use", "repeat"):
        return value[1],
    if kind in ("ref", "raw", "variant", "discriminant", "length", "offset"):
        return ()
    if kind in ("binary", "unary", "cast"):
        return value[2:4] if kind == "binary" else (value[2],)
    return value[-1]


class _Elaboration:
    def __init__(self, mir, builder):
        self.mir, self.builder = mir, builder
        self.roots, self.count = {}, 0
        self.flags, self.ways, self.known = {}, Paths(mir), {}

    # Paths

    def new_path(self, place, type):
        self.count += 1
        return Path(place, type, 1 << self.count - 1)

    def parts_of(self, place):
        """The steps to a place as far as they stay in the variable. A part of an array has several."""
        local, steps = place
        root = self.roots.get(local)
        if root is None:
            return None
        type, found = root.type, []
        builder = self.builder
        for number, step in enumerate(steps):
            kind = step[0]
            if kind == "deref" and type.kind != "adt" or kind == "index" or type.kind == "slice" or (
                    kind == "slice" and type.kind != "array"):
                return found, False
            if kind == "at" and step[2]:
                step = "at", type.args[1].item - step[1], False
            elif kind == "slice":
                return found + [step], number == len(steps) - 1
            found.append(step)
            if kind != "variant":
                type = builder.place_type((local, tuple(found)))
        return found, True

    def moved(self, place):
        """Make the paths for a place that is moved."""
        known = self.parts_of(place)
        if known is None or self.roots[place[0]].loose:
            return
        steps, whole = known
        if not whole:
            if self.builder.droppable(self.builder.place_type(place)):
                raise RustError("internal error: a move out of " + place_text(place), self.mir.pos)
            return
        path = self.roots[place[0]]
        if steps and steps[-1][0] == "slice":
            _, first, last = steps.pop()
            path = self.part(path, steps)
            for number in range(first, path.type.args[1].item - last):
                self.part(path, [("at", number, False)])
        else:
            self.part(path, steps)

    def part(self, path, steps):
        for step in steps:
            found = path.parts.get(step)
            if found is None:
                place = path.place[0], (*path.place[1], step)
                type = path.type if step[0] == "variant" else self.builder.place_type(place)
                found = path.parts[step] = self.new_path(place, type)
            path = found
        return path

    def find(self, place):
        """The deepest path for a place, and whether it is the place itself."""
        known = self.parts_of(place)
        if known is None:
            return None, False
        steps, whole = known
        path = self.roots[place[0]]
        for step in steps:
            found = path.parts.get(step)
            if found is None:
                return path, False
            path = found
        return path, whole

    def mask(self, place):
        """The bits of a place, or 0 if it has no path of its own."""
        steps = place[1]
        root = self.roots[place[0]]
        if root.loose:
            return root.bit if not steps or self.owned(place[0], steps) else 0
        if steps and steps[-1][0] == "slice":
            path, _ = self.find((place[0], steps[:-1]))
            if path is None:
                return 0
            found = 0
            for number in range(steps[-1][1], path.type.args[1].item - steps[-1][2]):
                part = path.parts.get(("at", number, False))
                found |= part.tree if part is not None else 0
            return found
        path, whole = self.find(place)
        return path.tree if path is not None and whole else 0

    def gained(self, place):
        """The bits that a place gets with a value."""
        return 0 if place[1] and self.roots[place[0]].loose else self.mask(place)

    def close(self, path):
        for part in path.parts.values():
            path.tree |= self.close(part)
        return path.tree

    # States: what may have a value, and what may have none

    def effects(self, number, block):
        """What the block does, as (statement, whether it gives a value, bits). -1 is before the end."""
        found = []
        for at, (_, place, value, _) in enumerate(block.statements):
            for operand in _operands(value):
                if operand is not None and operand[0] == "move" and operand[1][0] in self.roots:
                    found.append((at, False, self.mask(operand[1])))
            if place[0] in self.roots:
                found.append((at, True, self.gained(place)))
        if block.end[0] == "call":
            for operand in (block.end[1], *block.end[2]):
                if operand[0] == "move" and operand[1][0] in self.roots:
                    found.append((-1, False, self.mask(operand[1])))
        return [f for f in found if f[2]]

    def edges(self, block):
        """The blocks after this one, with the bits that get a value and those that lose it on the way."""
        end = block.end
        kind = end[0]
        if kind == "call":
            if end[4] is not None:
                yield end[4], self.gained(end[3]) if end[3][0] in self.roots else 0, 0
        elif kind == "drop":
            yield end[2], 0, self.mask(end[1]) if end[1][0] in self.roots else 0
        elif kind == "switch":
            other = self.variants_at(block)
            for value, target in end[2]:
                yield target, 0, sum(p.tree for v, p in other.items() if v != value)
            cases = {v for v, _ in end[2]}
            yield end[3], 0, sum(p.tree for v, p in other.items() if v in cases)
        else:
            for target in successors(end):
                yield target, 0, 0

    def variants_at(self, block):
        """The paths of the variants if the block asks for the variant of a value."""
        tested = block.end[1]
        if tested[0] == "copy" and block.statements and not tested[1][1]:
            _, place, value, _ = block.statements[-1]
            if value[0] == "variant" and place == tested[1] and value[1][0] in self.roots:
                path, whole = self.find(value[1])
                if whole:
                    return {step[1]: part for step, part in path.parts.items()}
        return {}

    def flow(self):
        """The states at the start of all blocks."""
        blocks = self.mir.blocks
        summary = []
        for number, block in enumerate(blocks):
            given = gone = 0
            for _, gives, bits in self.effects(number, block):
                if gives:
                    given, gone = given | bits, gone & ~bits
                else:
                    given, gone = given & ~bits, gone | bits
            summary.append((given, gone, list(self.edges(block))))
        start = 0
        for local, path in self.roots.items():
            if 0 < local <= self.mir.parameters:
                start |= path.tree
        every = (1 << self.count) - 1
        states = [None] * len(blocks)
        states[0] = start, every & ~start
        work = [0]
        while work:
            number = work.pop()
            some, none = states[number]
            given, gone, edges = summary[number]
            touched = given | gone
            some, none = some & ~touched | given, none & ~touched | gone
            for target, gives, takes in edges:
                state = (some | gives) & ~takes, none & ~gives | takes
                old = states[target]
                if old is not None:
                    state = state[0] | old[0], state[1] | old[1]
                if state != old:
                    states[target] = state
                    work.append(target)
        return states, summary

    # New blocks. What follows is always a pair, as `Paths` says.

    def flag(self, path):
        found = self.flags.get(path.bit)
        if found is None:
            found = self.flags[path.bit] = self.builder.local(BOOL)
        return "copy", found

    def full(self, place, following):
        return self.ways.drop(place, following)

    def guarded(self, path, state, action, following):
        """Do something if the path itself has a value. The parts that were moved out of it do not matter."""
        some, none = state
        if not some & path.bit:
            return following
        entry = action(following)
        if none & path.bit and entry != following:
            entry = self.ways.choose(self.flag(path), ((0, following),), entry)
        return entry

    def destroy(self, path, state, following):
        """The block that destroys what is left of a path."""
        some, none = state
        if not some & path.tree:
            return following
        if not none & path.tree:
            return self.full(path.place, following)
        if not path.parts:
            return self.guarded(path, state, lambda after: self.full(path.place, after), following)
        type = path.type
        if type.kind == "adt" and type.item.kind == "enum":
            return self.guarded(path, state, lambda after: self.enum(path, state, after), following)
        inner = path.parts.get(("deref",))
        if inner is not None:
            shell = self.guarded(path, state, lambda after: self.box(path, after), following)
            return self.destroy(inner, state, shell)
        return self.parts(path, state, self.fields_of(type), (), following)

    def fields_of(self, type):
        """The steps to all parts of a value, with their types, in the order in which they are destroyed."""
        normal = self.builder.normal
        if type.kind == "tuple":
            return [(("field", n), t) for n, t in enumerate(type.args)]
        if type.kind == "array":
            return [(("at", n, False), type.args[0]) for n in range(type.args[1].item)]
        if type.kind == "closure":
            return [(("field", n), normal(substitute(c.type, type.args))) for n, c in enumerate(type.item.captures)]
        return [(("field", n), normal(substitute(f.type, type.args))) for n, f in enumerate(fields(type.item))]

    def parts(self, path, state, steps, prefix, following):
        for step, type in reversed(steps):
            part = path.parts.get(step)
            if part is not None:
                following = self.destroy(part, state, following)
            elif self.builder.droppable(type):
                place = path.place[0], (*path.place[1], step)
                following = self.guarded(path, state, lambda after, p=place: self.full(p, after), following)
        return following

    def enum(self, path, state, following):
        """Every variant has its own parts. Those of which nothing was moved are destroyed as a whole."""
        builder, type = self.builder, path.type
        normal = builder.normal
        cases, rest = [], following
        for number, variant in enumerate(variants(type.item)):
            types = [normal(substitute(f.type, type.args)) for f in fields(variant)]
            part = path.parts.get(("variant", number))
            if part is not None:
                # The variant is this one, so its fields without a path are there if the enum is.
                known = state[0] | part.bit, state[1] & ~part.bit
                entry = self.parts(part, known, [(("field", n), t) for n, t in enumerate(types)], (), following)
                cases.append((number, entry))
            elif rest == following and any(map(builder.droppable, types)):
                rest = self.full(path.place, following)
        which = builder.local(USIZE)
        return self.ways.choose(("copy", which), cases, rest, [("set", which, ("variant", path.place), 0)])

    def box(self, path, following):
        """Free a box whose content is gone."""
        builder, type = self.builder, path.type
        if len(type.args) > 1 and builder.droppable(type.args[1]):
            following = self.full((path.place[0], (*path.place[1], ("field", 1))), following)
        item = builder.lang["drop"].members[VALUES, "drop"]
        argument, answer = builder.local(reference(type, True)), builder.nowhere()
        from .lowering import nothing
        from .types import make
        return self.ways.call(nothing(make("item", item, (type,))), (("move", argument),), answer, following, [
            ("set", argument, ("ref", path.place, True), 0)])

    # Panics

    def undo_drop(self, place, following, state):
        """The same after a panic in the destructor of a place. If the drop makes room for a new value, the place
        still gets it."""
        some, none = state
        first = self.mir.blocks[following].statements[:1]
        if not first or first[0][:2] != ("set", place) or first[0][2][0] != "use" or first[0][2][1][0] != "move":
            return self.undo(state)
        source = first[0][2][1][1]
        given = self.gained(place) if place[0] in self.roots else 0
        gone = self.mask(source) if source[0] in self.roots else 0
        after = self.undo((some & ~gone | given, none & ~given | gone))
        return self.ways.new(("goto", self.ways.resume() if after is None else after), first)

    def undo(self, state):
        """The block that destroys everything with a value and goes on with the panic, or None."""
        some, none = state
        following = None
        for path in self.order:
            if some & path.tree:
                if following is None:
                    following = self.ways.resume()
                key = following, path.bit, some & path.tree, none & path.tree
                found = self.known.get(key)
                if found is None:
                    found = self.known[key] = self.destroy(path, state, (None, following))[1]
                following = found
        return None if following == self.ways.last else following

    # Everything

    def run(self):
        mir, builder = self.mir, self.builder
        blocks = mir.blocks
        for block in blocks:
            if block.end[0] == "drop" and block.end[1][0] not in self.roots:
                local, steps = block.end[1]
                type = mir.locals[local].type
                if not steps or self.owned(local, steps):
                    self.roots[local] = self.new_path((local, ()), type)
        ends = [b.end[0] for b in blocks]
        if "call" in ends or "drop" in ends:
            for local, variable in enumerate(mir.locals):
                if local not in self.roots and builder.droppable(variable.type):
                    path = self.roots[local] = self.new_path((local, ()), variable.type)
                    path.loose = True
        if not self.roots:
            return mir
        last = len(mir.locals)
        self.order = sorted(self.roots.values(), key=lambda p: 0 if not p.place[0] else builder.order.get(
            p.place[0], last + p.place[0]))
        for block in blocks:
            for _, place, value, _ in block.statements:
                for operand in _operands(value):
                    if operand is not None and operand[0] == "move" and operand[1][0] in self.roots:
                        self.moved(operand[1])
            if block.end[0] == "call":
                for operand in (block.end[1], *block.end[2]):
                    if operand[0] == "move" and operand[1][0] in self.roots:
                        self.moved(operand[1])
        for path in self.roots.values():
            self.close(path)
        states, summary = self.flow()
        count = len(blocks)
        resets = []
        for number in range(count):
            block = blocks[number]
            if block.end[0] not in ("call", "drop") or states[number] is None:
                continue
            some, none = states[number]
            given, gone, _ = summary[number]
            touched = given | gone
            some, none = some & ~touched | given, none & ~touched | gone
            if block.end[0] == "call":
                block.unwind = self.undo((some, none))
                continue
            _, place, following = block.end
            path, whole = self.find(place) if place[0] in self.roots else (None, False)
            if not whole or path.loose:
                block.unwind = self.undo_drop(place, following, (some, none))
                continue
            cleanup = self.undo_drop(place, following, (some & ~path.tree, none | path.tree))
            after = self.ways.new(("goto", following))
            resets.append((after, path.tree))
            block.end = "goto", self.destroy(path, (some, none), (
                after, self.ways.resume() if cleanup is None else cleanup))[0]
        if self.flags:
            self.follow(count, resets)
        return simplify(mir)

    def owned(self, local, steps):
        """Whether an assigned place is a part of the variable itself."""
        type = self.mir.locals[local].type
        for number, step in enumerate(steps):
            if step[0] in ("index", "slice") or step[0] == "deref" and type.kind != "adt":
                return False
            if step[0] != "variant":
                type = self.builder.place_type((local, steps[:number + 1]))
        return True

    def sets(self, bits, value):
        from .lowering import FALSE, TRUE
        return [("set", local, ("use", TRUE if value else FALSE), 0) for bit, local in self.flags.items() if bit & bits]

    def follow(self, count, resets):
        """Keep the flags up to date."""
        blocks = self.mir.blocks
        for number in range(count):
            block = blocks[number]
            effects = [e for e in self.effects(number, block) if any(bit & e[2] for bit in self.flags)]
            if block.end[0] == "call" and block.end[4] is not None and block.end[3][0] in self.roots:
                made = self.sets(self.mask(block.end[3]), True)
                if made:
                    block.end = *block.end[:4], self.ways.new(("goto", block.end[4]), made), block.end[5]
            if not effects:
                continue
            table = {}
            for at, gives, bits in effects:
                table.setdefault(at, []).extend(self.sets(bits, gives))
            statements = []
            for at, statement in enumerate(block.statements):
                statements.append(statement)
                statements += table.get(at, ())
            block.statements = statements + table.get(-1, [])
        for after, bits in resets:
            blocks[after].statements = self.sets(bits, False)
        first, start = blocks[0], []
        for local, path in self.roots.items():
            start += self.sets(path.tree, 0 < local <= self.mir.parameters)
        moved = Block()
        moved.statements, moved.end, moved.unwind = first.statements, first.end, first.unwind
        first.unwind = None
        # Block 0 can be the start of a loop.
        blocks.append(moved)
        number = len(blocks) - 1
        for block in blocks:
            if 0 in successors(block.end):
                table = {t: t for t in successors(block.end)}
                table[0] = number
                block.end = retargeted(block.end, table)
        first.statements, first.end = start, ("goto", number)


def elaborate(mir, builder):
    """Leave only the destructions that happen."""
    return _Elaboration(mir, builder).run()
