"""Constant expressions (Reference: constant evaluation).

The interpreter runs the same control flow that becomes code. Memory is a row of bytes, and the pointers in it lie
beside them: a pointer is an object with an offset, since its address is not known before the program runs.
"""
from __future__ import annotations

from . import numbers, vectors
from .items import AnonymousConstant, identity, representation, type_of, variants
from .layout import Layouts, Scalar
from .machine import Frame, Machine, Place, Value
from .names import VALUES
from .syntax import *
from .tokens import SOURCES, RustError, Unsupported
from .types import BITS, CHAR, INTEGERS, UNIT, make, substitute, value

_PANICS = frozenset(("panic_fmt", "const_panic_fmt", "panic_impl", "panic_nounwind", "begin_panic", "panic_display",
                     "panic_bounds_check", "panic"))
_LIMIT = 40_000_000  # Statements and calls in one constant.


def limits(type):
    """The least and the greatest value of an integer type or `char`."""
    if type is CHAR:
        return 0, 0x10FFFF
    bits = BITS[type.item]
    if type.item.startswith("i"):
        return -(1 << bits - 1), (1 << bits - 1) - 1
    return 0, (1 << bits) - 1


def pattern_ranges(lowering, pattern, base):
    """The values that `pattern_type!(base is pattern)` allows, as ranges with both ends. A pointer has ("not null",)."""
    if base.kind not in ("int", "char"):  # `*const T is !null`
        return ("not null",)
    low, high = limits(base)
    if isinstance(pattern, OrPattern):
        return tuple(sorted(r for one in pattern.alternatives for r in pattern_ranges(lowering, one, base)))
    if isinstance(pattern, LiteralPattern):
        number = lowering.constant(Lazy(pattern.pos, [], None, pattern.value), base).item
        return ((number, number),)
    if not isinstance(pattern, RangePattern):
        raise Unsupported("this pattern in a type", pattern.pos)
    first, last = low, high
    if pattern.low is not None:
        first = lowering.constant(Lazy(pattern.pos, [], None, pattern.low), base).item
    if pattern.high is not None:
        last = lowering.constant(Lazy(pattern.pos, [], None, pattern.high), base).item - (not pattern.inclusive)
    return ((first, last),)


class Memory:
    """`kind` is "data", "function" with an instance, "table" or "static" with its item.

    `pointers` are the pointers that lie in the bytes, by offset.
    """
    __slots__ = ("data", "pointers", "align", "kind", "item", "type")

    def __init__(self, size, align, kind="data", item=None):
        self.data, self.pointers, self.align, self.kind, self.item = bytearray(size), {}, align, kind, item
        self.type = None


class Pointer:
    __slots__ = ("memory", "offset")

    def __init__(self, memory, offset=0):
        self.memory, self.offset = memory, offset

    def __eq__(self, other):
        return other.__class__ is Pointer and other.memory is self.memory and other.offset == self.offset

    def __hash__(self):
        return hash((id(self.memory), self.offset))


def _signed(number, scalar):
    return number - (1 << scalar.bits) if scalar.signed and number >> scalar.bits - 1 else number


class Interpreter(Machine):
    def __init__(self, program, layouts, instances):
        super().__init__(program, layouts, instances)
        self.evaluator = self
        self.known, self.functions, self.statics, self.texts, self.locations = {}, {}, {}, {}, {}
        self.steps = 0
        self.pos = 0

    def fail(self, message):
        raise RustError("evaluation of a constant failed: " + message, self.pos)

    # Storage

    def new_slot(self, scalar):
        return [None]

    def read_slot(self, slot, scalar):
        return slot[0]

    def write_slot(self, slot, scalar, part):
        slot[0] = part

    def new_memory(self, size, align):
        return Pointer(Memory(size, align))

    def dangling(self, align):
        return align

    def bytes_at(self, address, size):
        if address.__class__ is not Pointer:
            self.fail("a pointer that points to nothing")
        memory = address.memory
        if memory.kind == "static" and memory.item is not None:
            self.fill_static(memory)
        if memory.kind == "function":
            self.fail("the code of a function is no data")
        if address.offset < 0 or address.offset + size > len(memory.data):
            self.fail("%d bytes at offset %d of an object of %d bytes" % (size, address.offset, len(memory.data)))
        return memory

    def read(self, address, scalar, align):
        size = scalar.size
        memory = self.bytes_at(address, size)
        at = address.offset
        if memory.pointers:
            found = memory.pointers.get(at)
            if found is not None:
                if size == 8:
                    return found
                self.fail("a part of a pointer")
        return int.from_bytes(memory.data[at:at + size], "little")

    def write(self, address, scalar, part, align):
        if part is None:
            return
        size = scalar.size
        memory = self.bytes_at(address, size)
        at = address.offset
        if memory.pointers:
            for other in [o for o in memory.pointers if at - 8 < o < at + size]:
                del memory.pointers[other]
        if part.__class__ is Pointer:
            memory.pointers[at] = part
            part = 0
        memory.data[at:at + size] = part.to_bytes(size, "little")

    def move_memory(self, target, source, size, align):
        if not size:
            return
        a, b = self.bytes_at(target, size), self.bytes_at(source, size)
        to, start = target.offset, source.offset
        moved = {o - start + to: p for o, p in b.pointers.items() if start <= o < start + size}
        data = b.data[start:start + size]
        if a.pointers:
            for other in [o for o in a.pointers if to - 8 < o < to + size]:
                del a.pointers[other]
        a.data[to:to + size] = data
        a.pointers.update(moved)

    def move_many(self, target, source, size, align, overlapping, volatile):
        self.move_memory(target, source, size, align)

    def set_many(self, target, byte, size, align, volatile):
        if size:
            memory = self.bytes_at(target, size)
            at = target.offset
            for other in [o for o in memory.pointers if at - 8 < o < at + size]:
                del memory.pointers[other]
            memory.data[at:at + size] = bytes((byte or 0,)) * size

    def fill(self, out, value, count):
        for number in range(count):
            self.store(self.fixed_element(out, number), value)

    def add(self, address, offset):
        if address.__class__ is Pointer:
            return Pointer(address.memory, address.offset + offset)
        return address + offset & (1 << 64) - 1

    def scaled(self, address, index, stride):
        if index.__class__ is Pointer:
            self.fail("the address of an object as a number")
        return self.add(address, (index - (1 << 64) if index >> 63 else index) * stride)

    # Numbers

    def integer(self, number, scalar):
        return number

    def arithmetic(self, operator, a, b, scalar):
        if scalar.kind == "float":
            return numbers.compute(operator, a, b, scalar.bits)
        if a.__class__ is not int or b.__class__ is not int:
            if a is None or b is None:
                self.fail("a value that is not initialized")
            if operator == "+" and scalar.bits == 64:
                return self.add(a, _signed(b, _SIGNED)) if a.__class__ is Pointer else self.add(b, _signed(a, _SIGNED))
            if operator == "-" and a.__class__ is Pointer:
                if b.__class__ is not Pointer:
                    return self.add(a, -_signed(b, _SIGNED))
                if a.memory is b.memory:
                    return a.offset - b.offset & (1 << 64) - 1
            if operator == "&" and a.__class__ is Pointer and b.__class__ is int and b < a.memory.align:
                return a.offset & b
            self.fail("the address of an object as a number")
        mask = (1 << scalar.bits) - 1
        if operator == "+":
            return a + b & mask
        if operator == "-":
            return a - b & mask
        if operator == "*":
            return a * b & mask
        if operator == "&":
            return a & b
        if operator == "|":
            return a | b
        if operator == "^":
            return a ^ b
        if operator == "<<":
            return a << b & mask
        a, b = _signed(a, scalar), b if operator == ">>" else _signed(b, scalar)
        if operator == ">>":
            return a >> b & mask
        if not b:
            self.fail("a division by zero")
        quotient = abs(a) // abs(b)
        if (a < 0) != (b < 0):
            quotient = -quotient
        return (quotient if operator == "/" else a - quotient * b) & mask

    def negate(self, part, scalar):
        return part ^ 1 << scalar.bits - 1

    def compare(self, operator, a, b, scalar):
        if scalar.kind == "float":
            order = numbers.compare(a, b, scalar.bits)
            if order is None:
                return int(operator == "!=")
            a, b = order, 0
        elif a.__class__ is not int or b.__class__ is not int:
            if a is None or b is None:
                self.fail("a value that is not initialized")
            if operator in ("==", "!="):
                return int((a == b) == (operator == "=="))
            if a.__class__ is b.__class__ and a.memory is b.memory:
                a, b = a.offset, b.offset
            else:
                self.fail("the order of two objects in memory")
        else:
            a, b = _signed(a, scalar), _signed(b, scalar)
        return int({"==": a == b, "!=": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[operator])

    def select(self, condition, a, b, scalar):
        return a if condition else b

    def resize(self, part, a, b):
        if part.__class__ is not int:
            if a.bits == b.bits:
                return part
            self.fail("a part of a pointer")
        return _signed(part, a) & (1 << b.bits) - 1

    def same_bits(self, part, a, b):
        return part

    def to_float(self, part, a, b):
        return numbers.from_integer(_signed(part, a), b.bits)

    def to_integer(self, part, a, b):
        low, high = (-(1 << b.bits - 1), (1 << b.bits - 1) - 1) if b.signed else (0, (1 << b.bits) - 1)
        return numbers.to_integer(part, a.bits, low, high) & (1 << b.bits) - 1

    def resize_float(self, part, a, b):
        return numbers.converted(part, a.bits, b.bits)

    def bits(self, name, part, scalar):
        """`ctpop`, `ctlz`, `cttz`, `bswap` and `bitreverse`."""
        width = scalar.bits
        if name == "ctpop":
            return part.bit_count()
        if name == "ctlz":
            return width - part.bit_length()
        if name == "cttz":
            return (part & -part).bit_length() - 1 if part else width
        if name == "bswap":
            return int.from_bytes(part.to_bytes(width // 8, "little"), "big")
        return int(format(part, "0%db" % width)[::-1], 2)

    def overflowing(self, operator, a, b, scalar):
        x, y = _signed(a, scalar), _signed(b, scalar)
        exact = x + y if operator == "+" else x - y if operator == "-" else x * y
        found = exact & (1 << scalar.bits) - 1
        return found, int(_signed(found, scalar) != exact)

    def float_call(self, name, parts, scalar):
        width = scalar.bits
        if name in ("floor", "ceil", "trunc", "round", "round_ties_even"):
            return numbers.rounded(parts[0], width, name)
        if name == "sqrt":
            return numbers.square_root(parts[0], width)
        if name == "fabs":
            return parts[0] & (1 << width - 1) - 1
        if name == "copysign":
            return parts[0] & (1 << width - 1) - 1 | parts[1] >> width - 1 << width - 1
        if name in ("fma", "fmuladd"):
            return numbers.multiply_add(*parts, width)
        if name in ("minnum", "maxnum"):
            order = numbers.compare(parts[0], parts[1], width)
            if order is None:
                return parts[1] if numbers.compare(parts[0], parts[0], width) is None else parts[0]
            return parts[0] if (order <= 0) == (name == "minnum") else parts[1]
        self.fail("`" + name + "` of a floating-point number")

    def compare_bytes(self, left, right, count):
        if not count:
            return 0
        a, b = self.bytes_at(left, count), self.bytes_at(right, count)
        x, y = a.data[left.offset:left.offset + count], b.data[right.offset:right.offset + count]
        return (x > y) - (x < y) & 0xFFFFFFFF

    # What a constant refers to

    def static_bytes(self, data):
        found = self.texts.get(data)
        if found is None:
            found = self.texts[data] = Memory(len(data), 1)
            found.data[:] = data
        return Pointer(found)

    def static_address(self, item):
        found = self.statics.get(item)
        if found is None:
            layout = self.layout(self.layouts.normal(type_of(item)))
            found = self.statics[item] = Memory(layout.size, layout.align, "static", item)
            found.type = layout.type
        return Pointer(found)

    def fill_static(self, memory):
        """The value of a static as it is when the program starts."""
        item, memory.item = memory.item, None
        try:
            if item.node.value is None:
                self.fail("the value of the foreign static `" + item.name + "`")
            made = self.constant(item, ())
            memory.data[:], memory.pointers = made.data, dict(made.pointers)
        finally:
            memory.item = item
            memory.kind = "filled"

    def function_address(self, instance):
        found = self.functions.get(instance)
        if found is None:
            found = self.functions[instance] = Memory(0, 1, "function", instance)
        return Pointer(found)

    def table_address(self, table):
        found = self.functions.get(table)
        if found is None:
            found = self.functions[table] = Memory(8 * len(table.entries), 8, "table", table)
            layout = self.layout(table.type)
            for number, entry in enumerate(table.entries):
                if entry in ("size", "align"):
                    number_ = layout.size if entry == "size" else layout.align
                    found.data[8 * number:8 * number + 8] = number_.to_bytes(8, "little")
                elif entry == "drop":
                    if self.instances.needs_drop(table.type):
                        found.pointers[8 * number] = self.function_address(self.instances.glue(table.type))
                elif entry is not None:
                    found.pointers[8 * number] = self.table_address(entry) if entry.__class__.__name__ == "Table" else (
                        self.function_address(entry))
        return Pointer(found)

    def location(self, pos):
        """A `core::panic::Location`."""
        where = SOURCES.find(pos)
        found = self.locations.get(where)
        if found is None:
            type = make("adt", self.lang["panic_location"], ())
            layout = self.layout(type)
            place = Place(type, self.new_memory(layout.size, layout.align), None, layout.align)
            name, line, column = where
            data = name.encode() + b"\0"
            texts = self.layouts.field_types(type)
            self.store(self.field(place, 0), Value(texts[0], (self.static_bytes(data), len(data) - 1)))
            self.store(self.field(place, 1), Value(texts[1], (line,)))
            self.store(self.field(place, 2), Value(texts[2], (column,)))
            found = self.locations[where] = place.address
        return found

    def constant_value(self, memory, type):
        return self.load(Place(type, Pointer(memory), None, memory.align))

    def constant_address(self, memory):
        return Pointer(memory)

    # Constants

    def resolve_constant(self, item, args):
        """The constant itself for one of a trait."""
        parent = item.parent
        args = self.instances.normal_args(args)
        if parent is None or parent.kind != "trait":
            return item, args
        from .items import generics
        engine = self.instances.engine
        count = generics(parent).count
        mark = engine.mark()
        try:
            candidate = engine.select(parent, args[:count], 0, ())
            if candidate.__class__ is tuple and candidate[0] == "impl":
                impl = candidate[1]
                while impl is not None:
                    member = impl.members.get((VALUES, item.name))
                    if member is not None:
                        fresh, nested = engine.commit_impl(impl, args[:count])
                        engine.fulfil(nested)
                        return member, self.instances.normal_args([engine.resolve(a) for a in fresh])
                    impl = engine.wider_impl(impl, parent, args[:count])
        finally:
            engine.undo(mark)
        return item, args

    def constant(self, item, args):
        """The memory with the value of a constant or a static."""
        from .lowering import lowered
        item, args = self.resolve_constant(item, args)
        if item.node.value is None:
            raise RustError("the constant `" + item.path() + "` has no value", item.pos)
        return self.once((item, args), item, args, lambda: lowered(item))

    def inline(self, constant, args):
        from .lowering import lowered_inline
        return self.once((constant, args), constant, args, lambda: lowered_inline(constant))

    def anonymous(self, constant, args):
        """An expression in a type."""
        def body():
            from .bodies import check_anonymous
            from .lowering import Builder
            tables = check_anonymous(constant)
            builder = Builder(tables, constant.item, constant.module, constant, None, constant.lazy.pos)
            return builder.body([], tables.result, tables.value, [])
        return self.once((constant, args), constant, args, body)

    def once(self, key, owner, args, body):
        found = self.known.get(key, self)
        if found is None:
            raise RustError("the constant `" + owner.path() + "` depends on itself")
        if found is not self:
            return found
        self.known[key] = None
        try:
            mir = body()
            outside, pos = self.frame, self.pos
            if outside is None:
                self.steps = 0
            instance = self.instances.make("constant", owner, args)
            frame = self.enter(instance, mir, args)
            type = frame.types[0]
            layout = self.layout(type)
            result = Place(type, self.new_memory(layout.size, layout.align), None, layout.align)
            try:
                self.execute()
                self.store(result, self.load(frame.places[0]))
            finally:
                self.frame, self.pos = outside, pos
            found = self.known[key] = result.address.memory if result.address.__class__ is Pointer else Memory(0, 1)
            found.type = type
            return found
        except BaseException:
            del self.known[key]
            raise

    def variant_of(self, place):
        layout = self.layout(place.type)
        if layout.tag is not None and layout.tag[0] == "niche" and self.tag_of(place)[0].__class__ is Pointer:
            return layout.tag[3]  # No object lies where the marks are.
        return super().variant_of(place)

    # Running

    def enter(self, instance, mir, args):
        frame = self.frame = Frame(instance, mir, args)
        normal = self.layouts.normal
        frame.types = [normal(substitute(v.type, args)) for v in mir.locals]
        frame.places = [self.local_place(n, t) for n, t in enumerate(frame.types)]
        return frame

    def run_instance(self, instance, values, out):
        if instance.kind == "foreign":
            name = instance.item.attributes.text("link_name") or ""
            if name.startswith("llvm."):
                vectors.foreign(self, name, values, out)
                return
            self.fail("a call of the foreign function `" + instance.name + "`")
        if instance.item is not None:
            name = self.program.lang_name(instance.item)
            if name in _PANICS:
                self.panic(name, values)
        mir = self.instances.body(instance)
        outside, pos = self.frame, self.pos
        location = None
        if instance.tracked:
            location = self.caller()
        frame = self.enter(instance, mir, instance.args)
        frame.location = location
        if len(values) != mir.parameters:
            raise RustError("internal error: %d arguments for `%r`" % (len(values), instance), pos)
        for number, one in enumerate(values):
            self.store(frame.places[number + 1], one)
        try:
            self.execute()
            self.pos = pos
            result = self.load(frame.places[0])
        finally:
            self.frame = outside
        self.store(out, result)

    def panic(self, name, values):
        text = ""
        if name in ("panic", "panic_nounwind") and values and values[0].parts:
            address, count = values[0].parts[:2]
            if count.__class__ is int and address.__class__ is Pointer:
                text = ": " + bytes(address.memory.data[address.offset:address.offset + count]).decode("utf-8", "replace")
        self.fail("it panics" + text)

    def catch(self, values, nowhere, out):
        """A panic ends the evaluation, so there is none to catch."""
        self.call_address(values[0].parts[0], values[0].type, [values[1]], nowhere)
        self.store(out, Value(out.type, (self.integer(0, self.scalar_of(out.type)),)))

    def call_address(self, code, type, values, out):
        if code.__class__ is not Pointer or code.memory.kind != "function":
            self.fail("a call of something that is no function")
        self.call_instance(code.memory.item, values, out)

    def drop_object(self, place):
        code = self.table_entry(place.meta, 0)
        if code:
            instance = code.memory.item
            self.run_instance(instance, [Value(instance.inputs[0], (place.address,))], Place(UNIT, 1, None, 1))

    def execute(self):
        frame = self.frame
        blocks, number = frame.mir.blocks, 0
        while True:
            block = blocks[number]
            self.steps += len(block.statements) + 1
            if self.steps > _LIMIT:
                self.fail("it takes too long")
            for statement in block.statements:
                self.statement(statement)
            end = block.end
            kind = end[0]
            if kind == "goto":
                number = end[1]
            elif kind == "switch":
                operand = self.operand(end[1])
                part = operand.parts[0]
                if part is None:
                    self.fail("a value that is not initialized")
                mask = (1 << self.scalar_of(operand.type).bits) - 1
                number = end[3]
                for case, target in end[2]:
                    if case & mask == part:
                        number = target
                        break
            elif kind == "call":
                self.call(end[1], end[2], end[3], end[5])
                if end[4] is None:
                    self.fail("a function that does not return came back")
                number = end[4]
            elif kind == "drop":
                self.drop(end[1])
                number = end[2]
            elif kind == "return":
                return
            else:
                self.fail("it reaches code that cannot be reached")


_SIGNED = Scalar("int", 64, True)


def evaluator(program):
    """The interpreter of a program."""
    found = program.__dict__.get("evaluator")
    if found is None:
        from .instances import Instances
        layouts = Layouts(program)
        found = program.evaluator = Interpreter(program, layouts, Instances(program, layouts))
    return found


def _number(memory, type):
    """The value of a constant for use in a type."""
    size = len(memory.data)
    number = int.from_bytes(memory.data, "little")
    if memory.pointers:
        return memory
    if type.kind == "int" and type.item.startswith("i") and number >> 8 * size - 1:
        number -= 1 << 8 * size
    return number


def evaluated(constant, program):
    """The value of an `unevaluated` constant whose arguments are known."""
    machine = evaluator(program)
    owner = constant.item
    memory = machine.anonymous(owner, machine.instances.normal_args(constant.args))
    return value(_number(memory, memory.type), memory.type)


def discriminants(item):
    """The numbers of the variants of an enum."""
    found = item.__dict__.get("discriminants")
    if found is None:
        type, found, following = INTEGERS[representation(item).integer or "isize"], [], 0
        for variant in item.node.variants:
            if variant.discriminant is not None:
                machine = evaluator(item.crate.program)
                constant = AnonymousConstant(variant.discriminant, item.module, item, type)
                following = _number(machine.anonymous(constant, identity(item)), type)
            found.append(following)
            following += 1
        item.__dict__["discriminants"] = found = tuple(found)
    return found


def pattern_value(operand, builder):
    """The pattern that a constant stands for. A scalar of an unknown value is compared, and the rest gives None."""
    what, type = operand[1], operand[2]
    unknown = ("between", operand, operand, True) if type.kind in ("int", "bool", "char", "float") else None
    machine = evaluator(builder.program)
    if what[0] == "const":
        if type.flags & 1 or any(a.flags & 1 for a in what[2]):
            return unknown
        memory = machine.constant(what[1], what[2])
    elif what[0] == "inline":
        if builder.item is not None and identity(builder.item):
            return unknown
        memory = machine.inline(what[1], ())
    else:
        return unknown
    return _pattern(machine, Place(memory.type, Pointer(memory), None, memory.align), operand)


def _pattern(machine, place, operand):
    type = place.type
    kind = type.kind
    if kind in ("int", "bool", "char"):
        number = machine.load(place).parts[0]
        return "is", _signed(number, machine.scalar_of(type))
    if kind == "float":
        return ("between", operand, operand, True) if operand is not None else None
    if kind == "ref" and type.args[0].kind != "str":
        inner = _pattern(machine, machine.deref(place), None)
        return inner and ("deref", type, inner)
    if kind == "tuple" or kind == "adt" and type.item.kind == "struct":
        parts = []
        for number in range(len(machine.layouts.field_types(type))):
            inner = _pattern(machine, machine.field(place, number), None)
            if inner is None:
                return None
            parts.append((number, inner))
        return "parts", tuple(parts)
    if kind == "adt" and type.item.kind == "enum":
        number = machine.variant_of(place)
        variant = variants(type.item)[number]
        inside, parts = machine.step(place, ("variant", number)), []
        for index in range(len(machine.layouts.field_types(type, variant))):
            inner = _pattern(machine, machine.field(inside, index), None)
            if inner is None:
                return None
            parts.append((index, inner))
        return "variant", variant, tuple(parts)
    if kind in ("array", "slice"):
        inner = [_pattern(machine, machine.fixed_element(place, n), None) for n in range(machine.length(place))]
        return None if None in inner else ("slice", inner, None, [], type.args[1].item if kind == "array" else None)
    return None
