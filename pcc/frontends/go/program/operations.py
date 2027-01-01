"""Code for expressions.

A place is where a value is: `("slots", parts)` for the slots of a variable in registers, `("value", parts)` for a value
that never changes, or `("memory", address)`.
"""
from __future__ import annotations

from . import constants as c
from . import objects
from . import types as t
from .checker import Checker, E, has_calls
from .emission import Image, Writer, at_offset, instance_shape
from .ordering import early
from .tokens import GoError
from .values import direct, mangled, plain_memory, scalars, shape, zeros

_ORDER = {"<": "lt", "<=": "le", ">": "gt", ">=": "ge"}
_INTEGER = {"+": "add", "-": "sub", "*": "mul", "&": "and", "|": "or", "^": "xor"}
_FLOATING = {"+": "fadd", "-": "fsub", "*": "fmul", "/": "fdiv"}
_BY_NAME = ("Method", "MethodByName")
_REFLECT = ("reflect.Value.Method", "reflect.Value.MethodByName", "reflect.(*rtype).Method",
            "reflect.(*rtype).MethodByName")
_ROW = 40  # Bytes of a constant array from which on a copy is cheaper than single stores.

# What went wrong with an index or a slice (internal/abi/bounds.go).
INDEX, SLICE_LENGTH, SLICE_CAPACITY, SLICE_LOW, FULL_LENGTH, FULL_CAPACITY, FULL_HIGH, FULL_LOW, CONVERT = range(9)


class At:
    """Stands for a node where only its position matters."""
    def __init__(self, pos):
        self.pos = pos


class Operations(Writer):
    def __init__(self, module):
        super().__init__(module)
        self.places = {}
        self.context = None
        self.old = self.parts = self.passed = None
        self.wants_context, self.package = False, None
        self.ready, self.quiet = {}, False

    def order(self, expressions, more=False):
        """Find what comes first in expressions that are needed together; `value` gives it later. With `more`, a call
        follows that is none of them."""
        found = []
        early(expressions, found)
        if not more:
            while found and not found[-1][1]:
                found.pop()
            if len(found) == 1 and len(expressions) == 1 and found[0][0] is expressions[0]:
                return
        for e, _ in found:
            if e not in self.ready:
                value = self.value(e)
                self.ready[e] = value if e.op == "call" else self.held(e.type, value)

    def value(self, e):
        if self.ready:
            found = self.ready.pop(e, None)
            if found is not None:
                return found
        self.pos = e.pos
        return _VALUES[e.op](self, e)

    def part(self, e):
        return self.value(e)[0]

    def values(self, e):
        """What an expression with several values gives: one value for each."""
        self.pos = e.pos
        return _SEVERAL[e.op](self, e)

    # Places

    def place(self, e):
        """Where the value of an expression is. For one that is no variable, that is the value itself."""
        op = e.op
        if op == "local":
            found = self.places.get(e.x)
            if found is None:
                raise GoError("internal error: no place for the variable " + e.x.name, None, e.pos)
            return found
        if op == "global":
            return "memory", self.module.variable(e.x)
        if op == "deref":
            return "memory", self.part(e.x)
        if op == "field":
            kind, where = self.place(e.x)
            fields = e.x.type.underlying.fields
            if kind == "memory":
                return kind, self.add(where, t.layout(e.x.type)[2][e.y])
            at = sum(len(scalars(f.type)) for f in fields[:e.y])
            return kind, where[at:at + len(scalars(fields[e.y].type))]
        if op == "index" and e.x.type.underlying is not t.STRING:
            under = e.x.type.underlying
            if isinstance(under, t.SliceType):
                address, length = self.first(e.x, 2)
            else:
                address, length = None, ("i64", str(under.length))
            index = self.extended(e.y)
            self.bound(index, length, e.y.type)
            if address is None:
                kind, address = self.place(e.x)
                if kind != "memory":
                    return "value", []  # An array without elements: the check above has failed.
            return "memory", self.element(address, index, t.size(under.element))
        found = self.value(e)
        return ("memory", found[0]) if scalars(e.type) is None else ("value", found)

    def first(self, e, count):
        """The first parts of a value in registers."""
        if e.op in ("local", "global", "deref", "field", "index"):
            kind, where = self.place(e)
            parts = scalars(e.type)[:count]
            if kind == "memory":
                return [self.read_part(self.add(where, offset), part) for part, offset in parts]
            return self.load((kind, where[:count]), None)
        return self.value(e)[:count]

    def load(self, place, type):
        kind, where = place
        if kind == "memory":
            return self.read(where, type)
        if kind == "value":
            return where
        return [self.give(part, "load " + part + ", ptr " + name) for part, name in where]

    def store(self, place, type, value):
        kind, where = place
        if kind == "memory":
            self.write(where, type, value)
        elif kind == "slots":
            for (part, name), one in zip(where, value, strict=True):
                self.emit("store " + part + " " + one[1] + ", ptr " + name)
        else:
            raise GoError("internal error: a store to a value", None, self.pos)

    def slots(self, type):
        return [(part, self.room(part)[1]) for part, _ in scalars(type)]

    def variable(self, e):
        return self.load(self.place(e), e.type)

    def into(self, e, address, fresh=False):
        """Put the value of an expression into memory. `fresh` memory has nothing that the expression could read."""
        if scalars(e.type) is None and e not in self.ready:
            if fresh and e.op == "composite":
                self.fill(e, address, address[1] not in self.own)
                return
            if fresh and e.op == "call":
                self.call_into(e, address)
                return
        self.write(address, e.type, self.value(e), fresh and address[1] not in self.own)

    # Constants

    def constant(self, e):
        return self.literal(e.type, e.x)

    def literal(self, type, value):
        under = type.underlying
        group = under.group
        if group == "bool":
            return [("i1", "true" if value else "false")]
        if group == "string":
            return [self.module.string(value), ("i64", str(len(value)))]
        if group == "float":
            return [self.float(value, under.size)]
        if group == "complex":
            value = value if isinstance(value, c.Complex) else c.Complex(value, 0)
            return [self.float(value.real, under.size // 2), self.float(value.imaginary, under.size // 2)]
        value = c.plain(c.real(value))
        if group == "pointer":
            return [("ptr", "inttoptr (i64 %d to ptr)" % value if value else "null")]
        bits = under.size * 8
        if value >> bits - 1 and value > 0:
            value -= 1 << bits
        return [("i" + str(bits), str(value))]

    @staticmethod
    def float(value, size):
        number = c.rounded(value, size)
        bits = c.double_bits(c.Fraction(number)) if number else 0
        return ("float" if size == 4 else "double"), "0x%016X" % bits if bits else "0.0"

    def made_variable(self, e):
        return self.value(e.x)

    def nil(self, e):
        return zeros(scalars(e.type))

    # Functions as values

    def function(self, e):
        return [self.module.function_object(self.code_of(e.x))]

    def code_of(self, instance):
        """The text for the address of the code of a function."""
        found = self.resolved(instance)
        if found is not None:
            self.module.uses.setdefault(found, self.module.user)
            return self.module.code(mangled(found.symbol()), instance_shape(found))
        from .intrinsics import INTRINSICS
        symbol = instance.symbol()
        if symbol.endswith("_trampoline"):
            outside = self.program.dynamic.get(symbol.rpartition(".")[2][:-len("_trampoline")])
            if outside is not None:
                if outside not in self.module.declared:
                    self.module.declared[outside] = "declare i64 @" + outside + "()"
                return "@" + outside
        name = "own." + mangled(symbol)
        if name not in self.module.defined:
            writer, wanted = type(self)(self.module), instance_shape(instance)
            values, out, _ = writer.receive(wanted)
            self.module.defined.add(name)
            if symbol in INTRINSICS:
                found = INTRINSICS[symbol](writer, values, instance.type, None)
                writer.give_back(wanted, found, out)
            else:
                self.module.missing[symbol] = True
                writer.runtime("missingbody", writer.literal(t.STRING, symbol.encode()))
                writer.stop()
            writer.finish(name, wanted, internal=True)
        return "@" + name

    def closure(self, code, captured):
        """A value of type `func`: the address of the code, then what the code finds after it. `captured` has (type,
        value) of each, and the answer also says where they are."""
        types = [t.UINTPTR] + [type for type, _ in captured]
        from .values import tuple_layout
        size, _, offsets = tuple_layout(types)
        if not captured:
            return [self.module.function_object(code)], offsets[1:]
        found = self.allocate(*self.module.traced_tuple(types, size, offsets))
        self.emit("store ptr " + code + ", ptr " + found[1])
        for (type, value), offset in zip(captured, offsets[1:]):
            self.write(self.add(found, offset), type, value, True)
        return [found], offsets[1:]

    def allocate(self, traced, count):
        """New memory with zeros for some elements of what `Module.traced` describes."""
        if self.quiet:
            raise GoError("internal error: this function can run while another thread has the program, and allocates",
                          None, self.pos)
        return self.runtime("allocate", [traced], [("i64", str(count))])[0][0]

    def new_memory(self, type):
        return self.allocate(*self.module.traced(type))

    def bound_method(self, e):
        """`x.Method` as a value."""
        if e.op == "method":
            receiver = e.y.receiver
        else:
            receiver = e.x.type
        value = self.held(receiver, self.value(e.x))
        if e.op == "interface method":
            self.nil_check(value[0])
        local = objects.Local("x", receiver, None, e.pos)
        inner = E(e.op, e.type, e.pos, E("local", receiver, e.pos, local), e.y)
        return self.thunk(e.type, inner, [(local, value)])

    def thunk(self, type, function, captured):
        """A closure that calls `function` with its own arguments. `captured` has (variable, value)."""
        writer, wanted = self.__class__(self.module), shape(type.parameters, type.results)
        name = self.module.unique("thunk")
        made, offsets = self.closure("@" + name, [(local.type, value) for local, value in captured])
        values, out, _ = writer.receive(wanted)
        writer.take(captured, offsets)
        found = writer.call_values(function, values)
        writer.give_back(wanted, found, out)
        writer.finish(name, wanted, context=True, internal=True)
        return made

    def take(self, captured, offsets):
        """The places of captured variables, in the function that gets them."""
        for (local, _), offset in zip(captured, offsets):
            self.places[local] = "memory", self.add(("ptr", "%context"), offset)

    def method_expression(self, e):
        name, package, arguments = e.y
        full = e.type
        wanted = shape(full.parameters, full.results)
        code = "expression." + mangled(t.symbol(e.x) + "." + name + "".join("$" + t.symbol(a) for a in arguments))
        if code not in self.module.defined:
            self.module.defined.add(code)
            writer = type(self)(self.module)
            values, out, _ = writer.receive(wanted)
            writer.give_back(wanted, writer.call_method(
                e.x, name, package, values[0], values[1:], arguments), out)
            writer.finish(code, wanted, internal=True)
        return [self.module.function_object("@" + code)]

    def call_method(self, type, name, package, receiver, arguments, type_arguments=()):
        """Call a method that the type has, or one of an embedded field."""
        local = objects.Local("x", type, None, self.pos)
        self.places[local] = ("memory", receiver[0]) if scalars(type) is None else ("value", receiver)
        checker = Checker(package, None) if package is not None else Checker(next(iter(self.program.order)), None)
        found = checker.select(E("local", type, self.pos, local), name, At(self.pos))
        if type_arguments:
            found = checker.instantiated(found, type_arguments, At(self.pos))
        return self.call_values(found, arguments)

    def nil_check(self, pointer):
        """Fail as a use of the pointer would, if it is nil."""
        if pointer[1].startswith("@") or not self.live:
            return
        good, bad = self.label(), self.label()
        self.choose(self.give("i1", "icmp eq ptr " + pointer[1] + ", null"), bad, good)
        self.start(bad)
        self.runtime("panicmem")
        self.stop()
        self.start(good)

    # Calls

    def called(self, e):
        found = self.call_expression(e)
        return found[0] if len(found) == 1 else []

    def call_expression(self, e):
        """The values of a call, one for each result."""
        function, arguments = e.x, e.y
        if isinstance(arguments, E):  # f(g())
            self.order(self.needed(function), True)
            before, self.parts = self.parts, [self.held(type, one) for type, one in zip(
                arguments.x.type.elements, self.values(arguments.x))]
            target = self.prepared(function)
            given = [self.value(one) for one in arguments.y]
            self.parts = before
        else:
            self.order([*self.needed(function), *arguments], True)
            target = self.prepared(function)
            given = self.evaluated(arguments)
            self.passed = arguments
        self.pos = e.pos
        found = self.call_target(target, function, given)
        self.passed = None
        return found

    def evaluated(self, arguments):
        """The values of arguments, which nothing changes until the end of the statement. `order` comes before."""
        return [value if one.op in _FRESH else self.held(one.type, value)
                for one, value in [(one, self.value(one)) for one in arguments]]

    @staticmethod
    def needed(function):
        """The expressions that have to be found for a function that is called."""
        op = function.op
        return [] if op in ("function", "literal") else [function.x if op in ("method", "interface method")
                                                          else function]

    def prepared(self, function):
        """What has to be known of the function: the receiver, or the value of type `func`."""
        op = function.op
        if op in ("function", "literal"):
            return None
        if op == "method":
            return self.held(function.y.receiver, self.value(function.x))
        return self.value(function.x if op == "interface method" else function)

    def call_values(self, function, given):
        return self.call_target(self.prepared(function), function, given)

    def call_target(self, target, function, given):
        op, type = function.op, function.type.underlying
        if op in ("function", "method"):
            instance = function.x if op == "function" else function.y
            values = given if op == "function" else [target, *given]
            found = self.resolved(instance)
            from .intrinsics import INTRINSICS
            inside = INTRINSICS.get(instance.symbol())
            if inside is not None:
                return inside(self, values, instance.type, function)
            if instance.function.name in _BY_NAME and instance.symbol() in _REFLECT:
                self.by_name(instance.function.name, 0)
            code = self.code_of(found or instance)
            return self.call(code, instance_shape(found or instance), values)
        if op == "interface method":
            interface = function.x.type.underlying
            name, package, signature = interface.methods[function.y]
            self.module.called[name, package, signature] = True
            if name in _BY_NAME and function.x.type.named and t.symbol(function.x.type) == "reflect.Type":
                self.by_name(name, 0)
            code = self.read_part(self.add(target[0], 24 + 8 * function.y), "ptr")
            wanted = shape((t.POINTER,) + signature.parameters, signature.results)
            return self.call(code[1], wanted, [[target[1]], *given])
        if op == "literal":
            pos = self.pos
            target = self.value(function)
            self.pos = pos
        code = self.read_part(target[0], "ptr")
        return self.call(code[1], shape(type.parameters, type.results), given, context=target[0])

    def by_name(self, name, at):
        """A call that finds a method by its name or number keeps those methods that it can find."""
        if self.package == "reflect":
            return
        wanted = None
        if name == "MethodByName" and self.passed and self.passed[at].op == "const":
            wanted = self.passed[at].x.decode("utf-8", "surrogateescape")
        self.module.reflected[wanted] = True

    def call_into(self, e, address):
        """A call with one result in memory, which goes to the address at once."""
        found = self.call_expression(e)
        self.move(address, found[0][0], e.type)

    def one_part(self, e):
        return self.parts[e.x]

    def old_value(self, e):
        return self.old if not callable(self.old) else self.old()

    # Conversions

    def same(self, e):
        return self.value(e.x)

    def number(self, e):
        return self.to_number(self.value(e.x), e.x.type.underlying, e.type.underlying)

    def to_number(self, value, own, wanted):
        if own is wanted:
            return value
        part = value[0]
        type, goal = part[0], scalars(wanted)[0][0]
        if own.group == "complex":
            return [self.resize(one, goal) for one in value]
        if own.group == "pointer" or goal == "ptr" or type == "ptr":
            if type == goal:
                return value
            return [self.give(goal, ("ptrtoint ptr " if type == "ptr" else "inttoptr i64 ") + part[1] + " to " + goal)]
        if own.group == "float" and wanted.group == "float":
            return [self.resize(part, goal)]
        if own.group == "float":
            if wanted.group == "uint" and wanted.size == 8:
                return [self.give(goal, "fptoui " + type + " " + part[1] + " to i64")]
            whole = self.give("i64", "fptosi " + type + " " + part[1] + " to i64")
            return [self.cut(whole, goal)]
        if wanted.group == "float":
            return [self.give(goal, ("sitofp " if own.group == "int" else "uitofp ") + type + " " + part[1] + " to " + goal)]
        return [self.integer(part, own.group == "int", goal)]

    def resize(self, part, goal):
        if part[0] == goal:
            return part
        return self.give(goal, ("fpext " if goal == "double" else "fptrunc ") + part[0] + " " + part[1] + " to " + goal)

    def cut(self, part, goal):
        return part if part[0] == goal else self.give(goal, "trunc " + part[0] + " " + part[1] + " to " + goal)

    def integer(self, part, signed, goal):
        own, size = int(part[0][1:]), int(goal[1:])
        if own == size:
            return part
        if part[1].lstrip("-").isdigit():
            number = int(part[1])
            if not signed:
                number &= (1 << own) - 1
            number &= (1 << size) - 1
            return goal, str(number - (1 << size) if number >> size - 1 else number)
        if own > size:
            return self.cut(part, goal)
        return self.give(goal, ("sext " if signed else "zext ") + part[0] + " " + part[1] + " to " + goal)

    def extended(self, e):
        """An index or a length as 64 bits."""
        return self.integer(self.part(e), t.group(e.type) == "int", "i64")

    def text(self, e):
        own, wanted = e.x.type.underlying, e.type.underlying
        value = self.value(e.x)
        if wanted is t.STRING:
            if t.is_integer(own):
                return self.runtime("intstring", [("ptr", "null")], [self.integer(value[0], own.group == "int", "i64")])[0]
            if own.element.underlying is t.UINT8:
                return self.runtime("slicebytetostring", [("ptr", "null")], value[:1], value[1:2])[0]
            return self.runtime("slicerunetostring", [("ptr", "null")], value)[0]
        name = "stringtoslicebyte" if wanted.element.underlying is t.UINT8 else "stringtoslicerune"
        return self.runtime(name, [("ptr", "null")], value)[0]

    def array_of(self, e):
        """A slice as a pointer to an array."""
        address, length = self.first(e.x, 2)
        wanted = e.type.underlying.element.underlying.length
        good, bad = self.label(), self.label()
        self.choose(self.give("i1", "icmp ult i64 " + length[1] + ", " + str(wanted)), bad, good)
        self.start(bad)
        self.fail(length, ("i64", str(wanted)), CONVERT, True)
        self.start(good)
        return [address]

    def interface(self, e):
        own, wanted = e.x.type, e.type.underlying
        under = own.underlying
        value = self.value(e.x)
        if isinstance(under, t.Interface):
            if not wanted.methods:
                return value if not under.methods else [self.type_word(value), value[1]]
            if under.methods == wanted.methods:
                return value
            word = self.type_word(value) if under.methods else value[0]
            table = self.runtime("convertinterface", [self.module.descriptor(wanted)], [word])[0][0]
            return [table, value[1]]
        return [self.first_word(own, wanted), self.boxed(own, value, e.x)]

    def first_word(self, type, interface):
        if interface.underlying.methods:
            return self.module.table(type, interface)
        self.module.converted[type] = True
        return self.module.descriptor(type)

    def type_word(self, value):
        """The type in an interface with methods."""
        slot, some, none = self.room("ptr")[1], self.label(), self.label()
        self.emit("store ptr null, ptr " + slot)
        self.choose(self.give("i1", "icmp eq ptr " + value[0][1] + ", null"), none, some)
        self.start(some)
        self.emit("store ptr " + self.read_part(self.add(value[0], 8), "ptr")[1] + ", ptr " + slot)
        self.start(none)
        return self.give("ptr", "load ptr, ptr " + slot)

    def boxed(self, type, value, e=None):
        """The word of data in an interface."""
        if direct(type):
            return value[0] if scalars(type) is not None else self.read_part(value[0], "ptr")
        size = t.size(type)
        if not size:
            return "ptr", self.module.external(mangled("runtime.zerobase")) if self.zero_base() else "null"
        if e is not None:
            image = Image(size)
            if self.static(image, 0, type, e):
                return self.module.constant(("image", image.text()), lambda: image.text() + ", align 8")
        if size == 1:
            part = self.as_memory(value[0]) if scalars(type) is not None else None
            if part is not None:
                return self.element(self.bytes_table(), self.give("i64", "zext i8 " + part[1] + " to i64"), 1)
        found = self.new_memory(type)
        self.write(found, type, value, True)
        return found

    def zero_base(self):
        self.module.variable(self.program.packages["runtime"].names["zerobase"])
        return True

    def bytes_table(self):
        return self.module.constant("bytes", lambda: '[256 x i8] c"' + "".join("\\%02X" % n for n in range(256))
                                    + '", align 8')

    def asserted(self, e):
        """`x.(T)` without a second value."""
        return self.assertion(e.x, e.y, False)[0]

    def dynamic_type(self, type, value):
        return self.type_word(value) if type.underlying.methods else value[0]

    def assertion(self, x, wanted, second):
        own, value = x.type, self.value(x)
        return self.assert_value(own, value, wanted, second)

    def assert_value(self, own, value, wanted, second):
        under = wanted.underlying
        word = self.dynamic_type(own, value)
        if isinstance(under, t.Interface):
            if not under.methods:
                good = self.give("i1", "icmp ne ptr " + word[1] + ", null")
                if second:
                    return [word, self.choice(good, value[1], ("ptr", "null"))], [good]
                done, bad = self.label(), self.label()
                self.choose(good, done, bad)
                self.start(bad)
                self.runtime("panicnildottype", [self.module.descriptor(wanted)])
                self.stop()
                self.start(done)
                return [word, value[1]], [good]
            target = self.module.descriptor(wanted)
            if not second:
                return [self.runtime("assertinterface", [target], [word])[0][0], value[1]], None
            table = self.runtime("tryinterface", [target], [word])[0][0]
            good = self.give("i1", "icmp ne ptr " + table[1] + ", null")
            return [table, self.choice(good, value[1], ("ptr", "null"))], [good]
        target = self.module.descriptor(wanted)
        good = self.give("i1", "icmp eq ptr " + word[1] + ", " + target[1])
        if not second:
            done, bad = self.label(), self.label()
            self.choose(good, done, bad)
            self.start(bad)
            self.runtime("panicdottype", [word], [target], [self.module.descriptor(own)])
            self.stop()
            self.start(done)
            return self.unboxed(wanted, value[1]), None
        if direct(wanted) and scalars(wanted) is not None:
            return [self.choice(good, value[1], ("ptr", "null"))], [good]
        yes, no, done = self.label(), self.label(), self.label()
        place = ("memory", self.scratch(t.size(wanted))) if scalars(wanted) is None else ("slots", self.slots(wanted))
        self.choose(good, yes, no)
        self.start(yes)
        self.store(place, wanted, self.unboxed(wanted, value[1]))
        self.jump(done)
        self.start(no)
        if place[0] == "memory":
            self.clear(place[1], t.size(wanted))
        else:
            self.store(place, wanted, self.nothing(wanted))
        self.jump(done)
        self.start(done)
        return self.load(place, wanted), [good]

    def unboxed(self, type, word):
        """The value of a type from the word of data in an interface."""
        if direct(type):
            if scalars(type) is not None:
                return [word]
            found = self.scratch(8)
            self.write_part(found, word)
            return [found]
        return self.read(word, type)

    def choice(self, condition, a, b):
        if a == b:
            return a
        if condition[1] in ("true", "false"):
            return a if condition[1] == "true" else b
        return self.give(a[0], "select i1 %s, %s %s, %s %s" % (condition[1], a[0], a[1], b[0], b[1]))

    # Operators

    def not_(self, e):
        part = self.part(e.x)
        return [self.give("i1", "xor i1 " + part[1] + ", true")]

    def unary(self, e):
        value, group = self.value(e.x), t.group(e.type)
        type = value[0][0]
        if e.z == "^":
            return [self.give(type, "xor " + type + " " + value[0][1] + ", -1")]
        if group in ("float", "complex"):
            return [self.give(type, "fneg " + type + " " + part[1]) for part in value]
        return [self.give(type, "sub " + type + " 0, " + value[0][1])]

    def binary(self, e):
        operator, under = e.z, e.type.underlying
        group = under.group
        if group == "string":
            return self.concatenation(e)
        a = self.value(e.x)
        b = self.value(e.y)
        if group == "complex":
            return self.complex(operator, a, b, under)
        type = a[0][0]
        a, b = a[0][1], b[0][1]
        if group == "float":
            return [self.give(type, _FLOATING[operator] + " " + type + " " + a + ", " + b)]
        if operator == "&^":
            b = str(~int(b)) if b.lstrip("-").isdigit() else self.give(type, "xor " + type + " " + b + ", -1")[1]
            return [self.give(type, "and " + type + " " + a + ", " + b)]
        name = _INTEGER.get(operator)
        if name is None:
            if not b.lstrip("-").isdigit():
                self.zero_check(type, b)
            name = ("s" if group == "int" else "u") + ("div" if operator == "/" else "rem")
        return [self.give(type, name + " " + type + " " + a + ", " + b)]

    def zero_check(self, type, divisor):
        good, bad = self.label(), self.label()
        self.choose(self.give("i1", "icmp eq " + type + " " + divisor + ", 0"), bad, good)
        self.start(bad)
        self.runtime("panicdivide")
        self.stop()
        self.start(good)

    def complex(self, operator, a, b, under):
        type = a[0][0]

        def one(name, x, y):
            return self.give(type, name + " " + type + " " + x[1] + ", " + y[1])

        if operator in "+-":
            return [one(_FLOATING[operator], x, y) for x, y in zip(a, b)]
        if operator == "*":
            return [one("fsub", one("fmul", a[0], b[0]), one("fmul", a[1], b[1])),
                    one("fadd", one("fmul", a[0], b[1]), one("fmul", a[1], b[0]))]
        wide = [[self.resize(part, "double") for part in value] for value in (a, b)]
        found = self.runtime("complex128div", *wide)[0]
        return [self.resize(part, type) for part in found]

    def concatenation(self, e):
        parts, work = [], [e]
        while work:
            one = work.pop()
            if one.op == "binary" and one.type.underlying is t.STRING:
                work += [one.y, one.x]
            else:
                parts.append(one)
        values = [self.value(one) for one in parts]
        nothing = [("ptr", "null")]
        if len(values) <= 5:
            return self.runtime("concatstring" + str(len(values)), nothing, *values)[0]
        room = self.scratch(16 * len(values))
        for number, value in enumerate(values):
            self.write(self.add(room, 16 * number), t.STRING, value)
        count = "i64", str(len(values))
        return self.runtime("concatstrings", nothing, [room, count, count])[0]

    def shift(self, e):
        part, group = self.part(e.x), t.group(e.type)
        type, bits = part[0], int(part[0][1:])
        left, signed = e.z == "<<", group == "int"
        name = "shl" if left else "ashr" if signed else "lshr"
        if e.y.op == "const":
            count = e.y.x
            if count >= bits:
                if left or not signed:
                    return [(type, "0")]
                count = bits - 1
            return [self.give(type, "%s %s %s, %d" % (name, type, part[1], count))] if count else [part]
        count, own = self.part(e.y), e.y.type
        if t.group(own) == "int":
            good, bad = self.label(), self.label()
            self.choose(self.give("i1", "icmp slt " + count[0] + " " + count[1] + ", 0"), bad, good)
            self.start(bad)
            self.runtime("panicshift")
            self.stop()
            self.start(good)
        small = self.give("i1", "icmp ult " + count[0] + " " + count[1] + ", " + str(bits))
        if int(count[0][1:]) < 8 or count[0] == "i8" and bits > 127:
            raise GoError("internal error: a narrow count")
        if not left and signed:
            count = self.choice(small, count, (count[0], str(bits - 1)))
            return [self.give(type, "ashr " + type + " " + part[1] + ", " + self.integer(count, False, type)[1])]
        # The count is in range for the instruction, whatever becomes of the result.
        low = self.give(count[0], "and " + count[0] + " " + count[1] + ", " + str(bits - 1))
        found = self.give(type, name + " " + type + " " + part[1] + ", " + self.integer(low, False, type)[1])
        return [self.choice(small, found, (type, "0"))]

    def logic(self, e):
        slot, more, done = self.room("i1")[1], self.label(), self.label()
        self.order([e.x])
        first = self.part(e.x)
        self.emit("store i1 " + first[1] + ", ptr " + slot)
        self.choose(first, *((more, done) if e.z == "&&" else (done, more)))
        self.start(more)
        self.order([e.y])
        self.emit("store i1 " + self.part(e.y)[1] + ", ptr " + slot)
        self.jump(done)
        self.start(done)
        return [self.give("i1", "load i1, ptr " + slot)]

    def branch(self, e, yes, no):
        """Go on at one of two labels."""
        if e.op == "logic":
            more = self.label()
            self.branch(e.x, *((more, no) if e.z == "&&" else (yes, more)))
            self.start(more)
            self.branch(e.y, yes, no)
        elif e.op == "not":
            self.branch(e.x, no, yes)
        elif e.op == "same" and e.type.underlying is t.BOOL:
            self.branch(e.x, yes, no)
        else:
            self.order([e])
            self.choose(self.part(e), yes, no)

    def comparison(self, e):
        operator, x, y = e.z, e.x, e.y
        if y.op == "nil" or x.op == "nil":
            part = self.first(x if y.op == "nil" else y, 1)[0]
            return [self.give("i1", "icmp " + ("eq" if operator == "==" else "ne") + " ptr " + part[1] + ", null")]
        type = x.type
        group = t.group(type)
        if operator not in ("==", "!="):
            a, b = self.value(x), self.value(y)
            if group == "string":
                found = self.runtime("cmpstring", a, b)[0][0]
                return [self.give("i1", "icmp s" + _ORDER[operator] + " i64 " + found[1] + ", 0")]
            name = "fcmp o" if group == "float" else "icmp s" if group == "int" else "icmp u"
            return [self.give("i1", name + _ORDER[operator] + " " + a[0][0] + " " + a[0][1] + ", " + b[0][1])]
        if group == "string" and "const" in (x.op, y.op) and b"" in (x.x if x.op == "const" else None,
                                                                     y.x if y.op == "const" else None):
            length = self.first(y if x.op == "const" else x, 2)[1]
            return [self.give("i1", "icmp " + ("eq" if operator == "==" else "ne") + " i64 " + length[1] + ", 0")]
        a = self.value(x)
        found = self.equal(type, a, self.value(y), operator == "!=")
        return [found]

    def equal(self, type, a, b, negated=False):
        under = type.underlying
        group = under.group if under.basic else None
        if group in ("bool", "int", "uint", "pointer") or isinstance(under, (t.Pointer, t.Chan, t.Map, t.Function)):
            return self.give("i1", "icmp " + ("ne " if negated else "eq ") + a[0][0] + " " + a[0][1] + ", " + b[0][1])
        if group == "float":
            return self.give("i1", "fcmp " + ("une " if negated else "oeq ") + a[0][0] + " " + a[0][1] + ", " + b[0][1])
        if group == "complex":
            found = self.both([self.give("i1", "fcmp oeq " + p[0] + " " + p[1] + ", " + q[1]) for p, q in zip(a, b)])
        elif group == "string":
            found = self.if_equal(a[1], b[1], lambda: self.runtime("memequal", a[:1], b[:1], a[1:])[0][0])
        elif isinstance(under, t.Interface):
            name = "ifaceeq" if under.methods else "efaceeq"
            found = self.if_equal(a[0], b[0], lambda: self.runtime(name, a[:1], a[1:], b[1:])[0][0])
        elif not t.size(under):
            found = "i1", "true"
        elif scalars(type) is None:
            if plain_memory(under):
                found = self.runtime("memequal", a, b, [("i64", str(t.size(under)))])[0][0]
            else:
                found = self.runtime("equalvalues", [self.module.descriptor(type)], a, b)[0][0]
        else:
            at, each = 0, []
            for field in under.fields:
                count = len(scalars(field.type))
                if field.name != "_" and count:
                    each.append(self.equal(field.type, a[at:at + count], b[at:at + count]))
                at += count
            found = self.both(each)
        return self.give("i1", "xor i1 " + found[1] + ", true") if negated else found

    def both(self, conditions):
        found = None
        for one in conditions:
            found = one if found is None else self.give("i1", "and i1 " + found[1] + ", " + one[1])
        return found or ("i1", "true")

    def if_equal(self, a, b, more):
        """False if two parts differ, and what `more` says otherwise."""
        slot, deep, done = self.room("i1")[1], self.label(), self.label()
        self.emit("store i1 false, ptr " + slot)
        self.choose(self.give("i1", "icmp eq " + a[0] + " " + a[1] + ", " + b[1]), deep, done)
        self.start(deep)
        self.emit("store i1 " + more()[1] + ", ptr " + slot)
        self.jump(done)
        self.start(done)
        return self.give("i1", "load i1, ptr " + slot)

    # Parts of values

    def indexed(self, e):
        if e.x.type.underlying is not t.STRING:
            return self.variable(e)
        address, length = self.first(e.x, 2)
        index = self.extended(e.y)
        self.bound(index, length, e.y.type)
        return [self.read_part(self.element(address, index, 1), "i8")]

    def bound(self, index, length, type):
        """Fail unless the index is below the length."""
        if index[1].isdigit() and length[1].isdigit() and int(index[1]) < int(length[1]):
            return
        good, bad = self.label(), self.label()
        self.choose(self.give("i1", "icmp ult i64 " + index[1] + ", " + length[1]), good, bad)
        self.start(bad)
        self.fail(index, length, INDEX, t.group(type) != "uint")
        self.start(good)

    def fail(self, x, y, code, signed):
        self.runtime("failbounds", [x], [y], [("i64", str(code))], [("i1", "true" if signed else "false")])
        self.stop()

    def at_most(self, x, y, code, type):
        """Fail if x is above y."""
        if x == y or x[1] == "0" or x[1].isdigit() and y[1].isdigit() and int(x[1]) <= int(y[1]):
            return
        good, bad = self.label(), self.label()
        self.choose(self.give("i1", "icmp ugt i64 " + x[1] + ", " + y[1]), bad, good)
        self.start(bad)
        self.fail(x, y, code, type is None or t.group(type) != "uint")
        self.start(good)

    def sliced(self, e):
        under = e.x.type.underlying
        if isinstance(under, t.Array):
            kind, address = self.place(e.x)
            if kind != "memory":
                address = "ptr", "null"
            elif e.x.op == "deref":
                self.nil_check(address)
            length = capacity = "i64", str(under.length)
            size = t.size(under.element)
        elif under is t.STRING:
            address, length = self.value(e.x)
            capacity, size = length, 1
        else:
            address, length, capacity = self.value(e.x)
            size = t.size(under.element)
        low, high, most = (None if one is None else self.extended(one) for one in e.y)
        types = [None if one is None else one.type for one in e.y]
        if most is not None:
            self.at_most(most, capacity, FULL_CAPACITY if isinstance(under, t.SliceType) else FULL_LENGTH, types[2])
            self.at_most(high, most, FULL_HIGH, types[1])
            self.at_most(low or ("i64", "0"), high, FULL_LOW, types[0])
        else:
            if high is not None:
                self.at_most(high, capacity, SLICE_LENGTH if under is t.STRING or isinstance(under, t.Array)
                             else SLICE_CAPACITY, types[1])
            self.at_most(low or ("i64", "0"), high or length, SLICE_LOW, types[0])
        high = high or length
        most = most or capacity
        if low is None or low[1] == "0":
            found = [address, high]
            return found if under is t.STRING else [*found, most]
        made = self.difference(high, low)
        if under is t.STRING:
            return [self.element(address, low, 1), made]
        room = self.difference(most, low)
        # The address after the last element belongs to somebody else's memory.
        none = self.give("i1", "icmp eq i64 " + room[1] + ", 0")
        return [self.element(address, self.choice(none, ("i64", "0"), low), size), made, room]

    def difference(self, a, b):
        if a[1].isdigit() and b[1].isdigit():
            return "i64", str(int(a[1]) - int(b[1]))
        return self.give("i64", "sub i64 " + a[1] + ", " + b[1])

    def address(self, e):
        x = e.x
        kind, where = self.place(x)
        if kind != "memory":
            if not t.size(x.type):
                return [("ptr", self.module.external(mangled("runtime.zerobase")))] if self.zero_base() else None
            raise GoError("internal error: the address of a variable in registers: %r" % x, None, e.pos)
        inner = x
        while inner.op == "field" or inner.op == "index" and isinstance(inner.x.type.underlying, t.Array):
            inner = inner.x
        if inner is not x and inner.op == "deref":
            self.nil_check(self.given_base(where, inner))
        return [where]

    def given_base(self, where, inner):
        """A nil pointer plus the offset of a field stays below the first page."""
        number = self.give("i64", "ptrtoint ptr " + where[1] + " to i64")
        high = self.give("i64", "lshr i64 " + number[1] + ", 24")
        return self.give("ptr", "inttoptr i64 " + high[1] + " to ptr")

    def new(self, e):
        type = e.type.underlying.element
        if e.x is not None:
            self.order([e.x])
        found = self.new_memory(type)
        if e.x is not None:
            self.into(e.x, found, True)
        return [found]

    # Composite literals

    def composite(self, e):
        type, under = e.type, e.type.underlying
        if isinstance(under, t.Map):
            return self.map_literal(e, under)
        if isinstance(under, t.SliceType):
            return self.slice_literal(e, under)
        parts = scalars(type)
        if parts is not None:
            value = zeros(parts)
            if isinstance(under, t.Struct):
                starts, at = [], 0
                for field in under.fields:
                    starts.append(at)
                    at += len(scalars(field.type))
                for index, one in e.x:
                    found = self.value(one)
                    value[starts[index]:starts[index] + len(found)] = found
            return value
        size = t.size(type)
        image = Image(size)
        if self.static(image, 0, type, e):
            return [self.module.constant(("image", image.text()), lambda: image.text() + ", align 8")]
        found = self.scratch(size)
        self.fill(e, found, False)
        return [found]

    def fill(self, e, address, cleared):
        """Put a struct or an array into memory."""
        type, under = e.type, e.type.underlying
        size = t.size(type)
        fields = under.fields if isinstance(under, t.Struct) else None
        if size >= _ROW:
            image = Image(size)
            if self.static(image, 0, type, e):
                if any(image.data) or image.pointers:
                    source = self.module.constant(("image", image.text()), lambda: image.text() + ", align 8")
                    self.move(address, source, type, cleared)
                elif not cleared:
                    self.clear(address, size, type)
                return
        whole = len(fields) if fields is not None else under.length
        if not cleared and (len(e.x) < whole or fields is not None and sum(
                t.size(f.type) for f in fields) < size):
            self.clear(address, size, type)
            cleared = True
        for index, one in e.x:
            if fields is not None:
                target = self.add(address, t.layout(type)[2][index])
            else:
                target = self.add(address, index * t.size(under.element))
            if one.op == "composite" and scalars(one.type) is None and one not in self.ready:
                self.fill(one, target, cleared)
            elif one.op == "nil" and cleared:
                continue
            else:
                self.write(target, one.type, self.value(one), cleared)

    def slice_literal(self, e, under):
        count, size = e.y, t.size(under.element)
        length = "i64", str(count)
        if not count or not size:
            self.zero_base()
            for _, one in e.x:
                self.value(one)
            return [("ptr", self.module.external(mangled("runtime.zerobase"))), length, length]
        inner = E("composite", t.array(count, under.element), e.pos, e.x, count)
        found = self.new_memory(inner.type)
        self.fill(inner, found, True)
        return [found, length, length]

    def map_literal(self, e, under):
        count = "i64", str(len(e.x))
        map_type = self.module.descriptor(e.type)
        found = self.runtime("makemap", [map_type], [count], [("ptr", "null")])[0][0]
        rows = e.x
        if len(rows) > 16 and not any(has_calls(one) for row in rows for one in row):
            pair = t.struct([t.Field("k", under.key, False, b"", None), t.Field("v", under.element, False, b"", None)])
            size, offset = t.size(pair), t.layout(pair)[2][1]
            image = Image(size * len(rows))
            if all(self.static(image, n * size, under.key, key) and self.static(
                    image, n * size + offset, under.element, value) for n, (key, value) in enumerate(rows)):
                source = self.module.constant(("image", image.text()), lambda: image.text() + ", align 8")
                self.runtime("fillmap", [map_type], [found], [source], [count], [("i64", str(size))],
                             [("i64", str(offset))])
                return [found]
        for key, value in rows:
            mark = len(self.used)
            self.order([key, value])
            inner = self.held(under.key, self.value(key))
            given = self.held(under.element, self.value(value))
            self.write(self.map_place(e.type, found, inner), under.element, given)
            self.release(mark)
        return [found]

    # Memory that is known before the program runs

    def static(self, image, offset, type, e, owned=None):
        """Put the value of an expression into an image, or answer False. Without `owned`, nobody writes to what the
        image points to. Otherwise, `owned(image)` gives the name of new memory with that image."""
        op = e.op
        if op == "nil":
            return True
        if op in ("same", "variable"):
            return self.static(image, offset, type, e.x, owned)
        if op == "const":
            under = e.type.underlying
            if under.group == "string":
                if e.x:
                    image.pointers[offset] = self.module.string(e.x)[1]
                    image.data[offset + 8:offset + 16] = len(e.x).to_bytes(8, "little")
                return True
            self.bytes_of(image, offset, under, e.x)
            return True
        if op == "function":
            image.pointers[offset] = self.module.function_object(self.code_of(e.x))[1]
            return True
        if op == "literal" and owned is not None and not e.x.captures:
            image.pointers[offset] = self.value(e)[0][1]
            return True
        if op == "interface":
            own = e.x.type
            if isinstance(own.underlying, t.Interface):
                return False
            if direct(own):
                inner = Image(8)
                if not self.static(inner, 0, own, e.x, owned):
                    return False
                if 0 in inner.pointers:
                    image.pointers[offset + 8] = inner.pointers[0]
            elif not t.size(own):
                self.zero_base()
                image.pointers[offset + 8] = self.module.external(mangled("runtime.zerobase"))
            else:
                inner = Image(t.size(own))
                if not self.static(inner, 0, own, e.x):
                    return False
                image.pointers[offset + 8] = self.module.constant(
                    ("image", inner.text()), lambda: inner.text() + ", align 8")[1]
            image.pointers[offset] = self.first_word(own, e.type)[1]
            return True
        if op == "composite":
            return self.static_composite(image, offset, e, owned)
        if op == "address" and owned is not None:
            inner, more = e.x, 0
            while True:
                if inner.op == "field":
                    more += t.layout(inner.x.type)[2][inner.y]
                elif inner.op == "index" and inner.y.op == "const" and isinstance(inner.x.type.underlying, t.Array):
                    more += inner.y.x * t.size(inner.type)
                else:
                    break
                inner = inner.x
            if inner.op != "global":
                return False
            image.pointers[offset] = at_offset(self.module.variable(inner.x)[1], more)
            return True
        if op == "new" and owned is not None and e.x is not None and t.size(e.x.type):
            inner = Image(t.size(e.x.type))
            if not self.static(inner, 0, e.x.type, e.x, owned):
                return False
            image.pointers[offset] = owned(inner, e.x.type)
            return True
        if op == "text" and owned is not None and e.x.op == "const" and isinstance(e.x.x, bytes) and (
                e.type.underlying.element.underlying is t.UINT8) and e.x.x:
            inner = Image(len(e.x.x))
            inner.data[:] = e.x.x
            image.pointers[offset] = owned(inner, t.array(len(e.x.x), t.UINT8))
            image.data[offset + 8:offset + 16] = image.data[offset + 16:offset + 24] = len(e.x.x).to_bytes(8, "little")
            return True
        return False

    def static_composite(self, image, offset, e, owned):
        under = e.type.underlying
        if isinstance(under, t.Struct):
            offsets = t.layout(under)[2]
            return all(self.static(image, offset + offsets[index], one.type, one, owned) for index, one in e.x)
        if isinstance(under, t.Array):
            size = t.size(under.element)
            return all(self.static(image, offset + index * size, one.type, one, owned) for index, one in e.x)
        if isinstance(under, t.SliceType) and owned is not None and e.y and t.size(under.element):
            kind = t.array(e.y, under.element)
            size, inner = t.size(under.element), Image(t.size(kind))
            if not all(self.static(inner, index * size, one.type, one, owned) for index, one in e.x):
                return False
            image.pointers[offset] = owned(inner, kind)
            image.data[offset + 8:offset + 16] = image.data[offset + 16:offset + 24] = e.y.to_bytes(8, "little")
            return True
        return False

    @staticmethod
    def bytes_of(image, offset, under, value):
        group, size = under.group, under.size
        if group == "bool":
            image.data[offset] = bool(value)
        elif group in ("float", "complex"):
            value = value if isinstance(value, c.Complex) else c.Complex(value, 0)
            if group == "complex":
                size //= 2
            bits = c.single_bits if size == 4 else c.double_bits
            image.data[offset:offset + size] = bits(c.Fraction(value.real)).to_bytes(size, "little")
            if group == "complex":
                image.data[offset + size:offset + 2 * size] = bits(c.Fraction(value.imaginary)).to_bytes(size, "little")
        else:
            value = c.plain(c.real(value)) & (1 << size * 8) - 1
            image.data[offset:offset + size] = value.to_bytes(size, "little")

    # Maps and channels

    def fast(self, under):
        """(the end of the names of the runtime's functions, the type of their key) for common types of keys."""
        if t.size(under.element) > 128:
            return None
        key, size = under.key.underlying, t.size(under.key)
        if key is t.STRING:
            return "faststr", "string"
        if size in (4, 8) and plain_memory(key) and scalars(key) is not None and len(scalars(key)) == 1:
            return "fast%d" % (8 * size), "ptr" if t.layout(key)[3] else "i%d" % (8 * size)
        return None

    def in_memory(self, type, value):
        if scalars(type) is None:
            return value[0]
        found = self.scratch(max(t.size(type), 1))
        self.write(found, type, value)
        return found

    def map_read(self, type, place, key, second):
        """The address of an element, or of zeros, and whether it is there."""
        under = type.underlying
        fast, name = self.fast(under), "mapaccess" + ("2" if second else "1")
        descriptor = [self.module.descriptor(type)]
        if fast is None:
            return self.runtime(name, descriptor, [place], [self.in_memory(under.key, key)])
        if fast[1] == "ptr":
            key = [self.give("i64", "ptrtoint ptr " + key[0][1] + " to i64")]
        return self.runtime(name + "_" + fast[0], descriptor, [place], key)

    def map_place(self, type, place, key):
        """The address of an element, which is made if it is not there."""
        under, descriptor = type.underlying, [self.module.descriptor(type)]
        fast = self.fast(under)
        if fast is None:
            return self.runtime("mapassign", descriptor, [place], [self.in_memory(under.key, key)])[0][0]
        name = "mapassign_" + fast[0] + ("ptr" if fast[1] == "ptr" else "")
        return self.runtime(name, descriptor, [place], key)[0][0]

    def map_index(self, e):
        return self.read(self.map_read(e.x.type, self.part(e.x), self.value(e.y), False)[0][0], e.type)

    def map_index_twice(self, e):
        found = self.map_read(e.x.type, self.part(e.x), self.value(e.y), True)
        return [self.read(found[0][0], e.x.type.underlying.element), found[1]]

    def received(self, e):
        return self.receive_from(e, False)[0]

    def received_twice(self, e):
        return self.receive_from(e, True)

    def receive_from(self, e, second):
        self.order([e.x])
        channel, type = self.part(e.x), e.x.type.underlying.element
        place = self.scratch(t.size(type))
        found = self.runtime("chanrecv2" if second else "chanrecv1", [channel], [place])
        return [self.read(place, type), found[0] if second else None]

    def made(self, e):
        under = e.type.underlying
        self.order(e.x)
        sizes = [self.extended(one) for one in e.x]
        if isinstance(under, t.SliceType):
            length, capacity = sizes[0], sizes[-1]
            traced, count = self.module.traced(under.element)
            found = self.runtime("allocateslice", [traced], [("i64", str(count))], [("i64", str(t.size(under.element)))],
                                 [length], [capacity])[0][0]
            return [found, length, capacity]
        size = sizes[0] if sizes else ("i64", "0")
        if isinstance(under, t.Map):
            return self.runtime("makemap", [self.module.descriptor(e.type)], [size], [("ptr", "null")])[0]
        return self.runtime("makechan", [self.module.descriptor(e.type)], [size])[0]

    # Built-in functions

    def builtin(self, e):
        if e.z is None:
            self.order(e.y)
            return _BUILTINS[e.x](self, e, e.y)
        before, self.parts = self.parts, [self.held(type, one) for type, one in zip(
            e.z.type.elements, self.values(e.z))]
        found = _BUILTINS[e.x](self, e, e.y)
        self.parts = before
        return found

    def count(self, e, arguments):
        x = arguments[0]
        under = x.type.underlying
        if under is t.STRING or isinstance(under, t.SliceType):
            return [self.first(x, 2)[1] if e.x == "len" else self.first(x, 3)[2]]
        part = self.part(x)
        slot, some, none = self.room("i64")[1], self.label(), self.label()
        self.emit("store i64 0, ptr " + slot)
        self.choose(self.give("i1", "icmp eq ptr " + part[1] + ", null"), none, some)
        self.start(some)
        self.emit("store i64 " + self.read_part(self.add(part, 0 if e.x == "len" else 8), "i64")[1] + ", ptr " + slot)
        self.start(none)
        return [self.give("i64", "load i64, ptr " + slot)]

    def after(self, e, arguments):
        self.value(arguments[0])
        return self.value(arguments[1])

    def append(self, e, arguments):
        element = e.type.underlying.element
        size, count = t.size(element), len(arguments) - 1
        start = self.value(arguments[0])
        values = self.evaluated(arguments[1:])
        if not count:
            return start
        address, length, capacity = self.grown(start, ("i64", str(count)), element)
        target = self.element(address, start[1], size)
        for number, value in enumerate(values):
            self.write(self.add(target, number * size), element, value)
        return [address, length, capacity]

    def grown(self, start, count, element):
        """The slice with room for more elements behind it."""
        length = self.give("i64", "add i64 " + start[1][1] + ", " + count[1])
        place = self.room("ptr")[1], self.room("i64")[1]
        self.emit("store ptr " + start[0][1] + ", ptr " + place[0])
        self.emit("store i64 " + start[2][1] + ", ptr " + place[1])
        more, done = self.label(), self.label()
        self.choose(self.give("i1", "icmp ugt i64 " + length[1] + ", " + start[2][1]), more, done)
        self.start(more)
        traced, each = self.module.traced(element)
        found = self.runtime("grow", start[:1], [length], start[2:], [count], [traced], [("i64", str(each))],
                             [("i64", str(t.size(element)))])[0]
        self.emit("store ptr " + found[0][1] + ", ptr " + place[0])
        self.emit("store i64 " + found[2][1] + ", ptr " + place[1])
        self.jump(done)
        self.start(done)
        return self.give("ptr", "load ptr, ptr " + place[0]), length, self.give("i64", "load i64, ptr " + place[1])

    def append_slice(self, e, arguments):
        element = e.type.underlying.element
        size = t.size(element)
        start = self.value(arguments[0])
        more = self.first(arguments[1], 2) if arguments[1].op != "nil" else [("ptr", "null"), ("i64", "0")]
        address, length, capacity = self.grown(start, more[1], element)
        self.copy_elements(self.element(address, start[1], size), more[0], more[1], element)
        return [address, length, capacity]

    def copy_elements(self, target, source, count, element):
        size = t.size(element)
        if not size:
            return
        if self.counts(target, element):
            traced, each = self.module.traced(element)
            if each != 1:
                count = self.give("i64", "mul i64 " + count[1] + ", " + str(each))
            self.library("void", "pcc_rt_deferred_move", traced, target, source, count)
            return
        length = count if size == 1 else self.give("i64", "mul i64 " + count[1] + ", " + str(size))
        self.library("void", "llvm.memmove.p0.p0.i64", target, source, length, ("i1", "false"))

    def copy(self, e, arguments):
        target, room = self.first(arguments[0], 2)
        source, length = self.first(arguments[1], 2)
        less = self.give("i1", "icmp slt i64 " + room[1] + ", " + length[1])
        count = self.choice(less, room, length)
        self.copy_elements(target, source, count, arguments[0].type.underlying.element)
        return [count]

    def clear_all(self, e, arguments):
        x = arguments[0]
        if isinstance(x.type.underlying, t.Map):
            self.runtime("mapclear", [self.module.descriptor(x.type)], self.value(x))
            return []
        address, length = self.first(x, 2)
        element = x.type.underlying.element
        size = t.size(element)
        if self.counts(address, element):
            traced, each = self.module.traced(element)
            if each != 1:
                length = self.give("i64", "mul i64 " + length[1] + ", " + str(each))
            self.library("void", "pcc_rt_deferred_clear", traced, address, length)
            return []
        length = self.give("i64", "mul i64 " + length[1] + ", " + str(size))
        self.library("void", "llvm.memset.p0.i64", address, ("i8", "0"), length, ("i1", "false"))
        return []

    def close(self, e, arguments):
        self.runtime("closechan", self.value(arguments[0]))
        return []

    def complex_of(self, e, arguments):
        return [self.part(arguments[0]), self.part(arguments[1])]

    def real(self, e, arguments):
        return [self.value(arguments[0])[0 if e.x == "real" else 1]]

    def delete(self, e, arguments):
        type = arguments[0].type
        under, place = type.underlying, self.part(arguments[0])
        fast, key = self.fast(under), self.value(arguments[1])
        if fast is None:
            self.runtime("mapdelete", [self.module.descriptor(type)], [place], [self.in_memory(under.key, key)])
            return []
        if fast[1] == "ptr":
            key = [self.give("i64", "ptrtoint ptr " + key[0][1] + " to i64")]
        self.runtime("mapdelete_" + fast[0], [self.module.descriptor(type)], [place], key)
        return []

    def extreme(self, e, arguments):
        group = t.group(e.type)
        found = self.value(arguments[0])
        for one in arguments[1:]:
            other = self.value(one)
            if group == "string":
                found = self.runtime("str" + e.x, found, other)[0]
            elif group == "float":
                found = self.runtime("f" + e.x + str(8 * e.type.underlying.size), found, other)[0]
            else:
                order = ("s" if group == "int" else "u") + ("lt" if e.x == "min" else "gt")
                less = self.give("i1", "icmp " + order + " " + found[0][0] + " " + found[0][1] + ", " + other[0][1])
                found = [self.choice(less, found[0], other[0])]
        return found

    def panic(self, e, arguments):
        self.runtime("gopanic", self.value(arguments[0]))
        self.stop()
        return []

    def print(self, e, arguments):
        line = e.x == "println"
        values = [self.value(one) if one.op != "nil" or one.type is not t.NIL else [("ptr", "null")]
                  for one in arguments]
        self.runtime("printlock")
        for number, (one, value) in enumerate(zip(arguments, values)):
            if line and number:
                self.runtime("printsp")
            under = one.type.underlying
            if under.basic:
                group = under.group
                if group in ("int", "uint"):
                    hexadecimal = one.type.named and one.type.declaration.name == "hex"
                    self.runtime("printhex" if hexadecimal else "print" + group,
                                 [self.integer(value[0], group == "int", "i64")])
                elif group in ("float", "complex"):
                    value = [self.resize(part, "double") for part in value]
                    self.runtime("print" + group + ("64" if group == "float" else "128"), value)
                else:
                    self.runtime({"nil": "printpointer"}.get(group, "print" + group), value)
            elif isinstance(under, t.SliceType):
                self.runtime("printslice", value)
            elif isinstance(under, t.Interface):
                self.runtime("printiface" if under.methods else "printeface", value)
            else:
                self.runtime("printpointer", value)
        if line:
            self.runtime("printnl")
        self.runtime("printunlock")
        return []

    def recover(self, e, arguments):
        frame = self.library("ptr", "llvm.frameaddress.p0", ("i32", "0"))
        return self.runtime("gorecover", [frame])[0]

    def unsafe_add(self, e, arguments):
        address, count = self.part(arguments[0]), self.extended(arguments[1])
        return [self.give("ptr", "getelementptr i8, ptr " + address[1] + ", i64 " + count[1])]

    def unsafe_slice(self, e, arguments):
        address, count = self.part(arguments[0]), self.extended(arguments[1])
        return [address, count] if e.x == "make string" else [address, count, count]

    def data(self, e, arguments):
        return self.first(arguments[0], 1)


# What gives a value in memory of its own.
_FRESH = frozenset(("call", "composite", "const", "receive", "assert"))
_VALUES = {
    "const": Operations.constant, "variable": Operations.made_variable, "nil": Operations.nil,
    "local": Operations.variable, "global": Operations.variable, "deref": Operations.variable,
    "field": Operations.variable, "index": Operations.indexed, "function": Operations.function,
    "method": Operations.bound_method, "interface method": Operations.bound_method,
    "method expression": Operations.method_expression, "call": Operations.called, "part": Operations.one_part,
    "old": Operations.old_value, "same": Operations.same, "number": Operations.number, "text": Operations.text,
    "array of": Operations.array_of, "interface": Operations.interface, "assert": Operations.asserted,
    "not": Operations.not_, "unary": Operations.unary, "binary": Operations.binary, "shift": Operations.shift,
    "logic": Operations.logic, "compare": Operations.comparison, "slice": Operations.sliced,
    "address": Operations.address, "new": Operations.new, "composite": Operations.composite,
    "map index": Operations.map_index, "receive": Operations.received, "make": Operations.made,
    "builtin": Operations.builtin, "literal": lambda self, e: self.literal_value(e),
}
_SEVERAL = {
    "call": Operations.call_expression, "map index": Operations.map_index_twice, "receive": Operations.received_twice,
    "assert": lambda self, e: self.assertion(e.x, e.y, True),
}
_BUILTINS = {
    "append": Operations.append, "append slice": Operations.append_slice, "append string": Operations.append_slice,
    "len": Operations.count, "cap": Operations.count, "after": Operations.after, "clear": Operations.clear_all,
    "close": Operations.close, "complex": Operations.complex_of, "real": Operations.real, "imag": Operations.real,
    "copy": Operations.copy, "delete": Operations.delete, "max": Operations.extreme, "min": Operations.extreme,
    "panic": Operations.panic, "print": Operations.print, "println": Operations.print, "recover": Operations.recover,
    "add": Operations.unsafe_add, "make slice": Operations.unsafe_slice, "make string": Operations.unsafe_slice,
    "data": Operations.data,
}
