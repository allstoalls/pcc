"""What a body means, for whatever runs it.

`Machine` walks places, moves values and takes calls apart. What it cannot do itself, a load, an addition or a jump, is
left to the class below it: the interpreter of constants does it at once, the code generator writes instructions for
it. A `handle` is what such a class uses for one number or address.

Integers, `bool`, `char` and floating-point numbers travel as handles of the scalar in their layout.
"""
from __future__ import annotations

from .interfaces import missing
from .items import fields, variants
from .layout import Scalar
from .tokens import RustError, Unsupported
from .types import (PRIMITIVES, UNIT, array_of, describe, make, pointer, substitute)


class Place:
    """Memory at `address`, or some of the slots of a local that needs no memory.

    `meta` is the length or the table of an unsized value. `slots` are (offset, scalar, slot).
    """
    __slots__ = ("type", "address", "meta", "align", "slots", "offset", "variant")

    def __init__(self, type, address, meta, align, slots=None, offset=0, variant=None):
        self.type, self.address, self.meta, self.align = type, address, meta, align
        self.slots, self.offset, self.variant = slots, offset, variant


class Value:
    """A value of a type: its `parts` as handles, or `address` if it lies in memory."""
    __slots__ = ("type", "parts", "address", "meta", "align", "constant")

    def __init__(self, type, parts, address=None, meta=None, align=1):
        self.type, self.parts, self.address, self.meta, self.align = type, parts, address, meta, align
        self.constant = None  # The bytes of a constant that lies in memory.


class Frame:
    __slots__ = ("instance", "mir", "args", "types", "places", "location", "result", "data")

    def __init__(self, instance, mir, args):
        self.instance, self.mir, self.args = instance, mir, args
        self.types, self.places, self.location, self.result, self.data = None, None, None, None, {}


def needs_memory(mir):
    """The locals whose address something asks for."""
    found = mir.facts.get("memory")
    if found is None:
        found = mir.facts["memory"] = set()

        def look(place):
            for step in place[1]:
                if step[0] == "deref":
                    return
                if step[0] in ("index", "at", "slice"):
                    found.add(place[0])
                    return

        def taken(place):
            if all(s[0] != "deref" for s in place[1]):
                found.add(place[0])
        for block in mir.blocks:
            for _, place, value, _ in block.statements:
                look(place)
                if value[0] in ("ref", "raw"):
                    taken(value[1])
    return found


class Machine:
    def __init__(self, program, layouts, instances):
        self.program, self.layouts, self.instances, self.lang = program, layouts, instances, program.lang
        self.frame = None

    # Types

    def type(self, type):
        """A type of the body, with the arguments of the instance."""
        return self.layouts.normal(substitute(type, self.frame.args))

    def layout(self, type):
        return self.layouts.of(type)

    # Places

    def lies_in_memory(self, number, layout):
        return layout.form[0] not in ("scalar", "pair") or number in needs_memory(self.frame.mir)

    def local_place(self, number, type):
        """The storage of a local."""
        layout = self.layout(type)
        form = layout.form
        if not layout.size and layout.sized:
            return Place(type, self.dangling(layout.align), None, layout.align)
        if not self.lies_in_memory(number, layout):
            slots, offset = [], 0
            for scalar in form[1:]:
                offset = -(-offset // scalar.size) * scalar.size
                slots.append((offset, scalar, self.new_slot(scalar)))
                offset += scalar.size
            return Place(type, None, None, layout.align, slots)
        return Place(type, self.new_memory(layout.size, layout.align), None, layout.align)

    def place(self, place):
        local, steps = place
        found = self.frame.places[local]
        for step in steps:
            found = self.step(found, step)
        return found

    def place_type(self, place):
        """The type of a place, without a look at the value in it."""
        type, variant = self.frame.types[place[0]], None
        for step in place[1]:
            kind = step[0]
            if kind == "variant":
                variant = variants(type.item)[step[1]]
                continue
            if kind == "field":
                type = self.layouts.field_types(type, variant)[step[1]]
            elif kind == "deref" and type.kind == "adt":
                type = type.args[0]  # What a `Box` holds.
            elif kind == "deref" and type.kind == "pattern":
                type = type.args[0].args[0]
            elif kind != "slice":
                type = type.args[0]
            variant = None
        return type

    def step(self, place, step):
        kind = step[0]
        if kind == "deref":
            return self.deref(place)
        if kind == "field":
            return self.field(place, step[1])
        if kind == "variant":
            return Place(place.type, place.address, place.meta, place.align, place.slots, place.offset, step[1])
        if kind == "index":
            index = self.load(self.frame.places[step[1]]).parts[0]
            return self.element(place, index)
        length = self.length(place)
        if kind == "at":
            if step[2]:
                return self.element(place, self.arithmetic("-", length, self.size(step[1]), self.size_scalar))
            return self.fixed_element(place, step[1])
        _, first, last = step
        inside = self.fixed_element(place, first)
        if place.type.kind == "array":
            return Place(array_of(place.type.args[0], place.type.args[1].item - first - last), inside.address, None,
                         inside.align)
        rest = self.arithmetic("-", length, self.size(first + last), self.size_scalar)
        return Place(place.type, inside.address, rest, inside.align)

    size_scalar = Scalar("int", 64, False, 0, (1 << 64) - 1)

    def size(self, number):
        return self.integer(number, self.size_scalar)

    def deref(self, place):
        while place.type.kind == "adt":  # A `Box` starts with its pointer.
            place = self.field(place, 0)
        type = place.type
        if type.kind == "pattern":
            type = type.args[0]
        parts = self.load(place).parts
        target = type.args[0]
        return Place(target, parts[0], parts[1] if len(parts) > 1 else None, self.layout(target).align)

    def field(self, place, number):
        type, variant = place.type, place.variant
        layout = self.layout(type)
        if variant is not None:
            of = self.layouts.field_types(type, variants(type.item)[variant])[number]
            if layout.variants is not None:
                layout = layout.variants[variant]
        else:
            of = self.layouts.field_types(type)[number]
        offset = layout.offsets[number]
        if offset is None:
            missing(type, number, self.pos)
        inner = self.layout(of)
        if place.slots is not None:
            return Place(of, None, None, inner.align, place.slots, place.offset + offset)
        align = place.align
        if offset:
            align = min(align, offset & -offset)
        if inner.sized:
            return Place(of, self.add(place.address, offset) if offset else place.address, None, align)
        if self.layouts.metadata(of) == "table" and offset:
            if self.layouts.tail(of) is of:  # The object decides where the field starts.
                needed = self.table_entry(place.meta, 2)
                moved = self.round_up(self.size(offset), needed)
                return Place(of, self.scaled(place.address, moved, 1), place.meta, 1)
            inner_align = self.dynamic_layout(of, place.meta)[1]
            moved = self.round_up(self.size(offset), inner_align)
            return Place(of, self.scaled(place.address, moved, 1), place.meta, 1)
        return Place(of, self.add(place.address, offset) if offset else place.address, place.meta, align)

    def round_up(self, number, align):
        """`number` rounded up to a multiple of a power of two."""
        scalar = self.size_scalar
        less = self.arithmetic("-", align, self.size(1), scalar)
        mask = self.arithmetic("^", less, self.size((1 << 64) - 1), scalar)
        return self.arithmetic("&", self.arithmetic("+", number, less, scalar), mask, scalar)

    def element(self, place, index):
        of = place.type.args[0]
        inner = self.layout(of)
        return Place(of, self.scaled(place.address, index, inner.size), None, min(place.align, inner.align))

    def fixed_element(self, place, number):
        of = place.type.args[0]
        inner = self.layout(of)
        offset = number * inner.size
        return Place(of, self.add(place.address, offset) if offset else place.address, None, min(place.align, inner.align))

    def length(self, place):
        type = place.type
        return self.size(type.args[1].item) if type.kind == "array" else place.meta

    # Loads and stores

    def slot_at(self, place, offset, scalar):
        for at, own, slot in place.slots:
            if at == offset:
                return own, slot
        raise RustError("internal error: no part of `" + describe(place.type) + "` at " + str(offset))

    def load(self, place):
        type = place.type
        layout = self.layout(type)
        form = layout.form
        kind = form[0]
        if not layout.sized:
            return Value(type, None, place.address, place.meta, place.align)
        if kind == "none":
            return Value(type, ())
        if kind not in ("scalar", "pair"):
            return Value(type, None, place.address, None, place.align)
        parts, offset = [], 0
        for scalar in form[1:]:
            offset = -(-offset // scalar.size) * scalar.size
            if place.slots is not None:
                own, slot = self.slot_at(place, place.offset + offset, scalar)
                found = self.read_slot(slot, own)
                parts.append(found if own.same(scalar) else self.same_bits(found, own, scalar))
            else:
                address = self.add(place.address, offset) if offset else place.address
                parts.append(self.read(address, scalar, min(place.align, offset & -offset) if offset else place.align))
            offset += scalar.size
        return Value(type, tuple(parts))

    def store(self, place, value):
        layout = self.layout(place.type)
        if value.parts is None:
            if layout.size:
                self.move_memory(place.address, value.address, layout.size, min(place.align, value.align))
            return
        form = layout.form
        offset = 0
        for scalar, part in zip(form[1:], value.parts):
            offset = -(-offset // scalar.size) * scalar.size
            self.store_scalar(place, offset, scalar, part)
            offset += scalar.size

    def store_scalar(self, place, offset, scalar, part):
        if place.slots is not None:
            own, slot = self.slot_at(place, place.offset + offset, scalar)
            self.write_slot(slot, own, part if own.same(scalar) else self.same_bits(part, scalar, own))
        else:
            address = self.add(place.address, offset) if offset else place.address
            self.write(address, scalar, part, min(place.align, offset & -offset) if offset else place.align)

    def load_scalar(self, place, offset, scalar):
        if place.slots is not None:
            own, slot = self.slot_at(place, place.offset + offset, scalar)
            found = self.read_slot(slot, own)
            return found if own.same(scalar) else self.same_bits(found, own, scalar)
        address = self.add(place.address, offset) if offset else place.address
        return self.read(address, scalar, min(place.align, offset & -offset) if offset else place.align)

    def scalar_of(self, type):
        return self.layout(type).form[1]

    def in_memory(self, value):
        """The address of a value, for something that only reads it."""
        if value.parts is None:
            return Place(value.type, value.address, value.meta, value.align)
        layout = self.layout(value.type)
        if not layout.size:
            return Place(value.type, self.dangling(layout.align), None, layout.align)
        place = Place(value.type, self.new_memory(layout.size, layout.align), None, layout.align)
        self.store(place, value)
        return place

    def as_place(self, value):
        """A place that has the value, in slots if it can be."""
        if value.parts is None:
            return Place(value.type, value.address, value.meta, value.align)
        layout = self.layout(value.type)
        if not layout.size:
            return Place(value.type, self.dangling(layout.align), None, layout.align)
        slots, offset = [], 0
        for scalar, part in zip(layout.form[1:], value.parts):
            offset = -(-offset // scalar.size) * scalar.size
            slot = self.new_slot(scalar)
            self.write_slot(slot, scalar, part)
            slots.append((offset, scalar, slot))
            offset += scalar.size
        return Place(value.type, None, None, layout.align, slots)

    # Operands

    def operand(self, operand):
        kind = operand[0]
        if kind != "constant":
            return self.load(self.place(operand[1]))
        what, type = operand[1], self.type(operand[2])
        kind = what[0]
        if kind == "scalar":
            return self.number(what[1], type)
        if kind == "nothing":
            return Value(type, ())
        if kind == "bytes":
            address = self.static_bytes(what[1])
            parts = address, self.size(len(what[1]))
            return Value(type, parts[:len(self.layout(type).form) - 1])
        if kind == "const":
            args = tuple([self.type(a) for a in what[2]])
            return self.constant_value(self.evaluator.constant(what[1], args), type)
        if kind == "static":
            return Value(type, (self.static_address(what[1]),))
        if kind == "parameter":
            return self.parameter(self.type(what[1]), type)
        found = self.evaluator.inline(what[1], self.frame.args)
        if kind == "inline":
            value = self.constant_value(found, type)
            if value.parts is None:
                value.constant = found
            return value
        return Value(type, (self.constant_address(found),))

    def parameter(self, constant, type):
        if constant.kind != "value":
            raise RustError("internal error: the constant `" + describe(constant) + "`")
        if constant.item.__class__ is int:
            return self.number(constant.item, type)
        return self.constant_value(constant.item, type)

    def number(self, number, type):
        """A literal. For a floating-point type it is a text."""
        scalar = self.layout(type).form
        if scalar[0] != "scalar":
            raise RustError("internal error: a number of type `" + describe(type) + "`")
        scalar = scalar[1]
        if scalar.kind == "float":
            from .numbers import float_bits
            number = float_bits(number, scalar.bits)
        return Value(type, (self.integer(number & (1 << scalar.bits) - 1, scalar),))

    # Statements

    def statement(self, statement):
        _, place, value, self.pos = statement
        _VALUES[value[0]](self, self.place(place), value)

    def do_use(self, out, value):
        self.store(out, self.operand(value[1]))

    def do_ref(self, out, value):
        self.store(out, self.address_of(self.place(value[1]), out.type))

    def address_of(self, place, type):
        if place.address is None:
            raise RustError("internal error: the address of a local without memory", self.pos)
        parts = (place.address,) if place.meta is None else (place.address, place.meta)
        return Value(type, parts)

    def do_binary(self, out, value):
        _, operator, a, b = value
        a, b = self.operand(a), self.operand(b)
        self.store(out, self.binary(operator, a, b, out.type))

    def binary(self, operator, a, b, type):
        """A built-in operator on two values."""
        if operator in ("==", "!=", "<", ">", "<=", ">="):
            if len(a.parts) == 2:
                return Value(type, (self.compare_wide(operator, a, b),))
            return Value(type, (self.compare(operator, a.parts[0], b.parts[0], self.scalar_of(a.type)),))
        scalar = self.scalar_of(a.type)
        left, right = a.parts[0], b.parts[0]
        if operator in ("<<", ">>"):
            right = self.shift_count(right, self.scalar_of(b.type), scalar)
        return Value(type, (self.arithmetic(operator, left, right, scalar),))

    def shift_count(self, count, own, scalar):
        """A shift uses only as many bits of the count as the number has room for."""
        if own.bits != scalar.bits:
            count = self.resize(count, own, scalar)
        return self.arithmetic("&", count, self.integer(scalar.bits - 1, scalar), scalar)

    def compare_wide(self, operator, a, b):
        """Pointers with a length or a table."""
        scalars = self.layout(a.type).form[1:]
        same = self.compare("==", a.parts[0], b.parts[0], scalars[0])
        rest = self.compare(operator, a.parts[1], b.parts[1], scalars[1])
        if operator == "==":
            return self.arithmetic("&", same, rest, _BOOL)
        if operator == "!=":
            return self.arithmetic("|", self.compare("!=", a.parts[0], b.parts[0], scalars[0]), rest, _BOOL)
        return self.select(same, rest, self.compare(operator[0], a.parts[0], b.parts[0], scalars[0]), _BOOL)

    def do_unary(self, out, value):
        _, operator, a = value
        a = self.operand(a)
        self.store(out, Value(out.type, (self.unary(operator, a.parts[0], a.type),)))

    def unary(self, operator, part, type):
        scalar = self.scalar_of(type)
        if operator == "!":
            most = 1 if type.kind == "bool" else (1 << scalar.bits) - 1
            return self.arithmetic("^", part, self.integer(most, scalar), scalar)
        if scalar.kind == "float":
            return self.negate(part, scalar)
        return self.arithmetic("-", self.integer(0, scalar), part, scalar)

    def do_cast(self, out, value):
        _, kind, operand, target = value
        operand = self.operand(operand)
        target = out.type
        if kind == "unsize":
            self.unsize(out, self.as_place(operand))
        elif kind == "function":
            self.store(out, Value(target, (self.function_pointer(operand),)))
        elif kind == "number":
            self.store(out, Value(target, (self.convert(operand.parts[0], operand.type, target),)))
        else:
            self.store(out, self.cast_pointer(operand, target))

    def convert(self, part, source, target):
        """`as` between numbers."""
        a, b = self.scalar_of(source), self.scalar_of(target)
        if a.kind == b.kind == "int":
            return self.resize(part, a, b)
        if a.kind == "int":
            return self.to_float(part, a, b)
        if b.kind == "int":
            return self.to_integer(part, a, b)
        return part if a.bits == b.bits else self.resize_float(part, a, b)

    def cast_pointer(self, value, target):
        """`as` from or to a pointer or an address."""
        source = self.layout(value.type).form
        goal = self.layout(target).form
        if value.type.kind == "item":
            return Value(target, (self.same_bits(self.function_pointer(value), _POINTER, goal[1]),))
        parts = []
        for scalar, wanted, part in zip(source[1:], goal[1:], value.parts):
            if scalar.kind != wanted.kind:
                if scalar.kind == "int" and scalar.bits != wanted.bits:
                    part, scalar = self.resize(part, scalar, self.size_scalar), self.size_scalar
                if wanted.bits != 64:
                    part = self.resize(self.same_bits(part, scalar, self.size_scalar), self.size_scalar, wanted)
                else:
                    part = self.same_bits(part, scalar, wanted)
            parts.append(part)
        if len(parts) != len(goal) - 1:
            raise Unsupported("a cast to `" + describe(target) + "`", self.pos)
        return Value(target, tuple(parts))

    def function_pointer(self, value):
        """A function or a closure as the address of code."""
        type = value.type
        if type.kind == "item":
            return self.function_address(self.instances.untracked(self.instances.resolve(type.item, type.args)))
        if type.kind == "closure":
            return self.function_address(self.instances.pointer_shim(type))
        return value.parts[0]

    # Unsized values

    def unsize(self, out, source):
        """Store a pointer, or something that holds one, as a pointer to an unsized type."""
        a, b = source.type, out.type
        if a is b:
            self.store(out, self.load(source))
            return
        if b.kind in ("ref", "pointer", "pattern"):
            while a.kind == "pattern":
                a = a.args[0]
            while b.kind == "pattern":
                b = b.args[0]
            parts = self.load(source).parts
            meta = self.new_metadata(a.args[0], b.args[0], parts)
            self.store(out, Value(out.type, (parts[0], meta)))
            return
        for number, (x, y) in enumerate(zip(self.layouts.field_types(a), self.layouts.field_types(b))):
            if x is y:
                if self.layout(x).size:
                    self.store(self.field(out, number), self.load(self.field(source, number)))
            elif self.layout(x).size or self.layout(y).size:
                self.unsize(self.field(out, number), self.field(source, number))

    def new_metadata(self, source, target, parts):
        """The length or the table for a pointer to `target` that comes from one to `source`."""
        a, b = source, target
        while a.kind == b.kind and a.kind in ("adt", "tuple") and a.kind != "dyn":
            if a.kind == "tuple":
                a, b = a.args[-1], b.args[-1]
            else:
                a, b = (self.layouts.normal(substitute(fields(t.item)[-1].type, t.args)) for t in (a, b))
        if b.kind == "slice":
            return self.size(a.args[1].item) if a.kind == "array" else parts[1]
        if a.kind != "dyn":
            return self.table_address(self.instances.table(a, b))
        if a.item is b.item or b.item is None:
            return parts[1]
        return self.table_entry(parts[1], self.instances.table_slot(a, b.item, b.args), _POINTER)

    def table_entry(self, table, number, scalar=None):
        scalar = scalar or self.size_scalar
        return self.read(self.add(table, 8 * number), scalar, 8)

    def dynamic_layout(self, type, meta):
        """The size and the alignment of a value as handles."""
        layout = self.layout(type)
        if layout.sized:
            return self.size(layout.size), self.size(layout.align)
        kind = type.kind
        if kind in ("slice", "str"):
            element = self.layout(type.args[0]).size if kind == "slice" else 1
            return self.arithmetic("*", meta, self.size(element), self.size_scalar), self.size(layout.align)
        if kind == "dyn":
            return self.table_entry(meta, 1), self.table_entry(meta, 2)
        if kind == "foreign":
            raise Unsupported("the size of `" + describe(type) + "`", self.pos)
        last = self.layouts.field_types(type)[-1]
        size, align = self.dynamic_layout(last, meta)
        scalar = self.size_scalar
        most = self.size(layout.align)
        whole = self.select(self.compare(">", align, most, scalar), align, most, scalar)
        start = self.round_up(self.size(layout.offsets[-1]), align)
        return self.round_up(self.arithmetic("+", start, size, scalar), whole), whole

    # Values with parts

    def do_tuple(self, out, value):
        for number, operand in enumerate(value[-1]):
            if operand is not None:
                self.store(self.field(out, number), self.operand(operand))

    def do_assembly(self, out, value):
        self.assembly(out, value[1], [self.operand(o) for o in value[2]])

    def assembly(self, out, spec, values):
        raise RustError("inline assembly is not supported in constants", self.pos)

    def do_array(self, out, value):
        for number, operand in enumerate(value[1]):
            self.store(self.fixed_element(out, number), self.operand(operand))

    def do_adt(self, out, value):
        self.build(out, value[1], [None if o is None else self.operand(o) for o in value[3]])

    def build(self, out, item, values):
        """A struct or a variant from its fields."""
        inside = out
        if item.kind == "variant":
            number = variants(item.parent).index(item)
            inside = self.step(out, ("variant", number))
        offsets = None
        layout = self.layout(out.type)
        if layout.rest is not None:
            self.clear(out, layout)
            offsets = layout.offsets
        for index, one in enumerate(values):
            if one is None or one.parts is not None and not one.parts:
                continue
            if offsets is not None and offsets[index] is None:
                if not layout.rest:  # Otherwise `rest` says what stands there.
                    missing(out.type, index, self.pos)
                continue
            self.store(self.field(inside, index), one)
        if item.kind == "variant":
            self.set_variant(out, number)

    def clear(self, out, layout):
        """Everything in a struct of an interface that is no field."""
        for offset in range(0, layout.size, layout.align):
            type = _WORDS[layout.align]
            self.store(Place(type, self.add(out.address, offset) if offset else out.address, None, layout.align),
                       Value(type, (self.integer(0, self.scalar_of(type)),)))
        for offset, size, number in layout.rest:
            type = _WORDS[size]
            self.store(Place(type, self.add(out.address, offset) if offset else out.address, None, size),
                       Value(type, (self.integer(number, self.scalar_of(type)),)))

    def do_repeat(self, out, value):
        count = self.layout(out.type).size and out.type.args[1].item
        if count:
            self.fill(out, self.operand(value[1]), count)

    def do_length(self, out, value):
        self.store(out, Value(out.type, (self.length(self.place(value[1])),)))

    def do_offset(self, out, value):
        type, offset, variant = self.type(value[1]), 0, None
        for name in value[2]:
            layout = self.layout(type)
            if type.kind == "tuple":
                number, types = int(name), type.args
            elif type.item.kind == "enum" and variant is None:
                variant = next(n for n, v in enumerate(variants(type.item)) if v.name == name)
                continue
            else:
                owner = type.item if variant is None else variants(type.item)[variant]
                number = next(n for n, f in enumerate(fields(owner)) if f.name == name)
                types = self.layouts.field_types(type, None if variant is None else owner)
                if variant is not None and layout.variants is not None:
                    layout = layout.variants[variant]
                variant = None
            offset, type = offset + layout.offsets[number], types[number]
        self.store(out, Value(out.type, (self.size(offset),)))

    # Variants

    def do_variant(self, out, value):
        self.store(out, Value(out.type, (self.variant_of(self.place(value[1])),)))

    def tag_of(self, place):
        _, offset, scalar = self.layout(place.type).tag[:3]
        return self.load_scalar(place, offset, scalar), scalar

    def variant_of(self, place):
        """The number of the variant that a value is, as a `usize`."""
        layout = self.layout(place.type)
        if layout.tag is None:
            return self.size(layout.single)
        tag, scalar = self.tag_of(place)
        if layout.tag[0] == "tag":
            return self.numbered(tag, scalar, layout.tag[3])
        _, _, _, main, first, last, start = layout.tag
        if scalar.kind == "pointer":
            tag, scalar = self.same_bits(tag, scalar, self.size_scalar), self.size_scalar
        away = self.arithmetic("-", tag, self.integer(start, scalar), scalar)
        marked = self.compare("<=", away, self.integer(last - first, scalar), Scalar("int", scalar.bits))
        number = self.arithmetic("+", self.resize(away, Scalar("int", scalar.bits), self.size_scalar), self.size(first), self.size_scalar)
        return self.select(marked, number, self.size(main), self.size_scalar)

    def numbered(self, tag, scalar, values):
        """Which of the values a tag has."""
        if list(values) == list(range(len(values))):
            return self.resize(tag, Scalar("int", scalar.bits), self.size_scalar)
        found, mask = self.size(len(values) - 1), (1 << scalar.bits) - 1
        for number in range(len(values) - 1):
            same = self.compare("==", tag, self.integer(values[number] & mask, scalar), scalar)
            found = self.select(same, self.size(number), found, self.size_scalar)
        return found

    def set_variant(self, place, number):
        tag = self.layout(place.type).tag
        if tag is None:
            return
        _, offset, scalar = tag[:3]
        if tag[0] == "tag":
            mark = tag[3][number]
        elif number == tag[3]:
            return
        else:
            mark = tag[6] + number - tag[4]
        mark &= (1 << scalar.bits) - 1
        if scalar.kind == "pointer":
            part = self.same_bits(self.size(mark), self.size_scalar, scalar)
        else:
            part = self.integer(mark, scalar)
        self.store_scalar(place, offset, scalar, part)

    def do_discriminant(self, out, value):
        self.store(out, Value(out.type, (self.discriminant(self.place(value[1]), out.type),)))

    def discriminant(self, place, type):
        """The number that the enum gives to its variant, as `type`."""
        layout, wanted = self.layout(place.type), self.scalar_of(type)
        if place.type.kind != "adt" or place.type.item.kind != "enum":
            return self.integer(0, wanted)
        from .evaluation import discriminants
        values = discriminants(place.type.item)
        mask = (1 << wanted.bits) - 1
        if layout.tag is None:
            return self.integer(values[layout.single] & mask if values else 0, wanted)
        if layout.tag[0] == "tag":
            tag, scalar = self.tag_of(place)
            return self.resize(tag, scalar, wanted)
        number = self.variant_of(place)
        if list(values) == list(range(len(values))):
            return self.resize(number, self.size_scalar, wanted)
        found = self.integer(values[-1] & mask, wanted)
        for index in range(len(values) - 1):
            same = self.compare("==", number, self.size(index), self.size_scalar)
            found = self.select(same, self.integer(values[index] & mask, wanted), found, wanted)
        return found

    # Calls

    def call(self, function, operands, place, pos):
        """Run a function and store its result."""
        self.pos = pos
        out = self.place(place)
        kind = function[0]
        if kind == "instance":
            instance = function[1]
        elif kind == "closure":
            type = self.type(function[1])
            instance = self.instances.make("closure", type.item, type.args)
        else:
            type = self.type(function[2]) if kind == "constant" else None
            if type is not None and type.kind == "item":
                if type.item.kind != "fn":
                    self.build(out, type.item, [self.operand(o) for o in operands])
                    return
                instance = self.instances.resolve(type.item, type.args)
            else:
                callee = self.operand(function)
                self.call_address(callee.parts[0], callee.type, [self.operand(o) for o in operands], out)
                return
        self.call_instance(instance, [self.operand(o) for o in operands], out)

    def call_instance(self, instance, values, out):
        kind = instance.kind
        if kind == "intrinsic":
            from .intrinsics import run
            if not run(self, instance, values, out):
                self.run_instance(self.instances.make("fn", instance.item, instance.args), values, out)
        elif kind == "virtual":
            self.call_virtual(instance, values, out)
        else:
            self.run_instance(instance, values, out)

    def call_virtual(self, instance, values, out):
        """Take the function from the table of the object."""
        first = values[0]
        data, table = (first.address, first.meta) if first.parts is None else first.parts
        code = self.table_entry(table, instance.slot, _POINTER)
        inputs, output = self.instances.types(instance)
        thin = pointer(UNIT, True)
        type = make("function", None, (thin, *inputs[1:], output), (False, "Rust", False))
        self.call_address(code, type, [Value(thin, (data,)), *values[1:]], out)

    def drop(self, place):
        """Destroy the value in a place."""
        place = self.place(place)
        type = place.type
        if type.kind == "dyn":
            self.drop_object(place)
        elif self.instances.needs_drop(type):
            if place.slots is not None:
                place = self.in_memory(self.load(place))
            glue = self.instances.glue(type)
            parts = (place.address,) if place.meta is None else (place.address, place.meta)
            self.run_instance(glue, [Value(glue.inputs[0], parts)], Place(UNIT, self.dangling(1), None, 1))

    # Locations

    def caller(self):
        """The `Location` of the caller for a function that has it, and of `self.pos` otherwise."""
        if self.frame.instance.tracked:
            return self.frame.location
        return self.location(self.pos)


_POINTER = Scalar("pointer", 64, False, 0, (1 << 64) - 1)
_BOOL = Scalar("int", 8, False, 0, 1)
# The unsigned integer of a number of bytes.
_WORDS = {n: PRIMITIVES["u%d" % (8 * n)] for n in (1, 2, 4, 8)}
_VALUES = {
    "use": Machine.do_use, "ref": Machine.do_ref, "raw": Machine.do_ref, "binary": Machine.do_binary,
    "unary": Machine.do_unary, "cast": Machine.do_cast, "tuple": Machine.do_tuple, "closure": Machine.do_tuple,
    "array": Machine.do_array, "adt": Machine.do_adt, "repeat": Machine.do_repeat, "variant": Machine.do_variant,
    "discriminant": Machine.do_discriminant, "length": Machine.do_length, "offset": Machine.do_offset,
    "assembly": Machine.do_assembly,
}
