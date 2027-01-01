"""The text of a function in pcc's intermediate language, and the objects around it.

A part is `(type, text)`, for example `("i64", "%7")`. A value is a list of parts, or for a type that lives in memory a
list with one part, its address.
"""
from __future__ import annotations

from . import objects
from . import types as t
from .tokens import GoError
from .values import direct, in_memory, mangled, pointers, scalars, shape, zero, zeros

_SHARED = 1024  # Bytes of zeros that all reading from missing values shares.
MASK = 48  # Where the mask of pointers begins in what `traced` gives.
_COUNTED_WORDS = 4  # A value with more pointers goes to memory by a call of the runtime.


class Module:
    """Functions and objects that the back end compiles together. What they need from elsewhere is in `uses` and the
    dictionaries after it."""

    def __init__(self, program, prefix=""):
        self.program, self.prefix = program, prefix
        self.functions, self.data = [], []
        self.declared, self.defined, self.kept = {}, set(), {}
        self.uses = {}  # Instances of functions, each with the first function that uses it.
        self.user = None
        self.types, self.tabs, self.variables = {}, {}, {}
        self.converted = {}  # Types whose values went to an interface.
        self.called = {}  # (name, package, signature) of calls through interfaces.
        self.missing, self.literals = {}, {}
        self.reflected = {}  # Names of methods that go to `reflect`, or None for all.
        self.functions_of_go = []  # (name, symbol, path of the file, line)
        self.serial = 0

    def text(self):
        head = ['target triple = "' + self.program.triple + '"', 'target datalayout = ""']
        declared = [text for name, text in self.declared.items() if name not in self.defined]
        return "\n".join([*head, *self.data, *declared, *self.functions]) + "\n"

    def unique(self, name):
        self.serial += 1
        return name + "." + self.prefix + str(self.serial)

    def define(self, name, text):
        self.defined.add(name)
        self.data.append("@" + name + " = " + text)

    # Names from elsewhere

    def external(self, name):
        if name not in self.declared:
            self.declared[name] = "@" + name + " = external global i8"
        return "@" + name

    def code(self, name, shape):
        if name not in self.declared:
            self.declared[name] = "declare " + shape.output + " @" + name + "(" + ", ".join(shape.inputs) + ")"
        return "@" + name

    def descriptor(self, type):
        """The address of what the program knows about a type while it runs."""
        self.types[type] = True
        return "ptr", self.external("type." + mangled(t.symbol(type)))

    def table(self, type, interface):
        """The address of the methods of a type for an interface."""
        interface = interface.underlying
        self.tabs[type, interface] = True
        self.converted[type] = True
        return "ptr", self.external("itab." + mangled(t.symbol(type)) + "$" + mangled(t.symbol(interface)))

    def variable(self, variable):
        found = self.program.definition(variable.symbol()) if not variable.node.values and variable.linkname else None
        if isinstance(found, objects.Variable):
            variable = found
        self.variables[variable] = True
        return "ptr", self.external(mangled(variable.symbol()))

    # Objects that never change

    def constant(self, key, make):
        found = self.kept.get(key)
        if found is None:
            name = self.unique("c")
            found = self.kept[key] = "@" + name
            self.define(name, "internal constant " + make())
        return "ptr", found

    def string(self, data):
        if not data:
            return "ptr", "null"
        return self.constant(("string", data), lambda: byte_text(data) + ", align 1")

    def function_object(self, name):
        """The value of type `func` for a function that needs nothing from around it."""
        return self.constant(("function", name), lambda: "ptr " + name + ", align 8")

    def traced(self, type, stripped=True):
        """How the collector sees a type: (an address, a number). `py_deferred_counts.py` of the runtime says what is at
        the address. A value is that many elements of it: one, or for an array its own, and for a type without pointers
        its bytes."""
        count = 1
        while stripped and isinstance(type.underlying, t.Array) and type.underlying.length:
            count *= type.underlying.length
            type = type.underlying.element
        size, _, _, inside = t.layout(type)
        if not inside:
            return self._traced(1, 0, 0), count * size
        return self._traced(size, inside // 8, pointers(type), int(t.describes(type))), count

    def traced_tuple(self, types, size, offsets):
        mask = 0
        for type, offset in zip(types, offsets):
            mask |= pointers(type) << offset // 8
        if not mask:
            return self._traced(1, 0, 0), size
        return self._traced(size, mask.bit_length(), mask), 1

    def _traced(self, size, words, mask, lasts=0):
        rows = [3, 32, size, words, lasts, 0]
        while mask or len(rows) == 6:
            rows.append(mask & (1 << 64) - 1)
            mask >>= 64
        rows = [str(one - (1 << 64) if one >> 63 else one) for one in rows]
        return self.constant(("traced", *rows), lambda: "[%d x i64] [%s], align 8" % (
            len(rows), ", ".join("i64 " + one for one in rows)))

    def zeros(self, size):
        size = (size + 63) // 64 * 64
        return self.constant(("zeros", size), lambda: "[" + str(size) + " x i8] zeroinitializer, align 16")


def byte_text(data):
    if not any(data):
        return "[%d x i8] zeroinitializer" % len(data)
    return "[%d x i8] c\"\\%s\"" % (len(data), data.hex("\\").upper())


class Image:
    """Memory whose contents are known before the program runs. `pointers` has the text of each address in it."""

    def __init__(self, size):
        self.data, self.pointers = bytearray(size), {}

    def text(self):
        if not self.pointers:
            return byte_text(self.data) if self.data else "[1 x i8] zeroinitializer"
        parts, at = [], 0
        for offset in sorted(self.pointers):
            if offset > at:
                parts.append(byte_text(self.data[at:offset]))
            parts.append("ptr " + self.pointers[offset])
            at = offset + 8
        if at < len(self.data):
            parts.append(byte_text(self.data[at:]))
        kinds = [p.split(" x i8] ")[0] + " x i8]" if p[0] == "[" else "ptr" for p in parts]
        return "{ " + ", ".join(kinds) + " } { " + ", ".join(parts) + " }"


def at_offset(name, offset):
    return name if not offset else "getelementptr (i8, ptr " + name + ", i64 " + str(offset) + ")"


class Writer:
    """Writes the lines of one function. Code that nothing reaches is not written."""

    def __init__(self, module):
        self.module, self.program = module, module.program
        self.lines, self.entry, self.serial = [], [], 0
        self.live, self.reached = True, set()
        self.used, self.spare = [], []
        self.pos = 0
        self.own = set()  # Addresses in memory of this function. The collector finds what it refers to.
        self.quiet = False  # Whether this can run while another thread has the program.

    def emit(self, text):
        if self.live:
            self.lines.append("  " + text)

    def give(self, type, text):
        if not self.live:
            return type, zero(type)
        self.serial += 1
        name = "%." + str(self.serial)
        self.lines.append("  " + name + " = " + text)
        return type, name

    def label(self):
        self.serial += 1
        return "b" + str(self.serial)

    def start(self, label, always=False):
        """Go on with a block. It is written if something before it jumps there."""
        if self.live:
            self.jump(label)
        self.live = always or label in self.reached
        if self.live:
            self.lines.append(label + ":")

    def jump(self, label):
        if self.live:
            self.lines.append("  br label %" + label)
            self.reached.add(label)
            self.live = False

    def choose(self, condition, yes, no):
        if not self.live:
            return
        text = condition[1]
        if text in ("true", "false"):
            self.jump(yes if text == "true" else no)
            return
        self.lines.append("  br i1 " + text + ", label %" + yes + ", label %" + no)
        self.reached.add(yes)
        self.reached.add(no)
        self.live = False

    def stop(self):
        if self.live:
            self.lines.append("  unreachable")
            self.live = False

    # Memory

    def room(self, type, align=0):
        """Memory of the function, reserved at its start."""
        self.serial += 1
        name = "%." + str(self.serial)
        self.entry.append("  " + name + " = alloca " + type + (", align " + str(align) if align else ""))
        self.own.add(name)
        return "ptr", name

    def own_memory(self, size, align=8):
        if not size:
            return "ptr", "null"
        unit = {1: "i8", 2: "i16", 4: "i32"}.get(align, "i64")
        width = min(align, 8) or 1
        return self.room("[%d x %s]" % ((size + width - 1) // width, unit), width)

    def scratch(self, size):
        """Memory until the end of the statement."""
        if not size:
            return "ptr", "null"
        fit = None
        for one in self.spare:
            if size <= one[0] <= 2 * size + 64 and (fit is None or one[0] < fit[0]):
                fit = one
        if fit is None:
            fit = size, self.own_memory(size)
        else:
            self.spare.remove(fit)
        self.used.append(fit)
        return fit[1]

    def release(self, count):
        self.spare += self.used[count:]
        del self.used[count:]

    def add(self, address, offset):
        if not offset:
            return address
        return self.near(address, self.give("ptr", "getelementptr i8, ptr " + address[1] + ", i64 " + str(offset)))

    def near(self, address, found):
        """An address in the same memory as another one."""
        if address[1] in self.own:
            self.own.add(found[1])
        return found

    def element(self, address, index, size):
        if size in (1, 2, 4, 8):
            return self.near(address, self.give("ptr", "getelementptr i%d, ptr %s, i64 %s" % (
                8 * size, address[1], index[1])))
        if index[1].isdigit():
            return self.add(address, int(index[1]) * size)
        offset = self.give("i64", "mul i64 " + index[1] + ", " + str(size))
        return self.near(address, self.give("ptr", "getelementptr i8, ptr " + address[1] + ", i64 " + offset[1]))

    def read_part(self, address, type):
        found = self.give(in_memory(type), "load " + in_memory(type) + ", ptr " + address[1])
        return self.give("i1", "trunc i8 " + found[1] + " to i1") if type == "i1" else found

    def write_part(self, address, part):
        part = self.as_memory(part)
        self.emit("store " + part[0] + " " + part[1] + ", ptr " + address[1])

    def counts(self, address, type):
        """Whether pointers that are written to this address count: the mask of them for the type, or 0."""
        if self.quiet or address[1] in self.own or not t.layout(type)[3]:
            return 0
        return pointers(type)

    def write_pointer(self, address, part, fresh=False):
        """Write a pointer to memory that outlives the function. `fresh` memory is new and has zeros there."""
        if fresh and (part[1] == "null" or part[1][0] == "@"):
            if part[1] != "null":
                self.write_part(address, part)
            return
        self.library("void", "pcc_rt_deferred_store", address, part)

    def as_memory(self, part):
        if part[0] != "i1":
            return part
        if part[1] in ("true", "false"):
            return "i8", "1" if part[1] == "true" else "0"
        return self.give("i8", "zext i1 " + part[1] + " to i8")

    def read(self, address, type):
        """The value of a type at an address. What lives in memory stays there."""
        parts = scalars(type)
        if parts is None:
            return [address]
        return [self.read_part(self.add(address, offset), part) for part, offset in parts]

    def write(self, address, type, value, fresh=False):
        parts = scalars(type)
        if parts is None:
            self.move(address, value[0], type, fresh)
            return
        mask = self.counts(address, type)
        for (_, offset), part in zip(parts, value, strict=True):
            if mask >> offset // 8 & 1:
                self.write_pointer(self.add(address, offset), part, fresh)
            else:
                self.write_part(self.add(address, offset), part)

    def move(self, target, source, type, fresh=False):
        size, align = t.layout(type)[:2]
        if target[1] == source[1] or not size:
            return
        mask = 0 if fresh and source[1].startswith("@c.") else self.counts(target, type)
        if mask and (size > 64 or mask.bit_count() > _COUNTED_WORDS):
            traced, count = self.module.traced(type)
            self.library("void", "pcc_rt_deferred_move", traced, target, source, ("i64", str(count)))
            return
        if mask:
            found = []
            for at in range(0, size, 8):
                part = "ptr" if mask >> at // 8 & 1 else "i64"
                found.append((at, self.give(part, "load " + part + ", ptr " + self.add(source, at)[1])))
            for at, part in found:
                if part[0] == "ptr":
                    self.write_pointer(self.add(target, at), part, fresh)
                else:
                    self.write_part(self.add(target, at), part)
            return
        if size <= 64 and align >= 4:
            found, at = [], 0
            while at < size:
                step = 8 if size - at >= 8 and align == 8 else 4
                found.append((at, self.give("i%d" % (8 * step), "load i%d, ptr %s" % (
                    8 * step, self.add(source, at)[1]))))
                at += step
            for at, part in found:
                self.emit("store " + part[0] + " " + part[1] + ", ptr " + self.add(target, at)[1])
            return
        self.library("void", "llvm.memmove.p0.p0.i64", target, source, ("i64", str(size)), ("i1", "false"))

    def clear(self, address, size, type=None):
        """Write zeros. The type is needed where the address is not in memory of the function."""
        if not size:
            return
        if type is not None and self.counts(address, type):
            traced, count = self.module.traced(type)
            self.library("void", "pcc_rt_deferred_clear", traced, address, ("i64", str(count)))
            return
        if size <= 64 and not size % 8:
            for at in range(0, size, 8):
                self.emit("store i64 0, ptr " + self.add(address, at)[1])
            return
        self.library("void", "llvm.memset.p0.i64", address, ("i8", "0"), ("i64", str(size)), ("i1", "false"))

    def library(self, result, name, *parts):
        """A call of a function that is not written in Go."""
        if name not in self.module.declared:
            self.module.declared[name] = "declare " + result + " @" + name + "(" + ", ".join(p[0] for p in parts) + ")"
        text = "call " + result + " @" + name + "(" + ", ".join([p[0] + " " + p[1] for p in parts]) + ")"
        if result == "void":
            self.emit(text)
            return None
        return self.give(result, text)

    def nothing(self, type):
        """The zero value."""
        parts = scalars(type)
        if parts is not None:
            return zeros(parts)
        size = t.size(type)
        if size <= _SHARED:
            return [self.module.zeros(size)]
        found = self.own_memory(size)
        self.clear(found, size)
        return [found]

    def held(self, type, value):
        """The value, which nothing changes afterwards until the end of the statement."""
        if scalars(type) is not None or value[0][1].startswith("@c."):
            return value
        found = self.scratch(t.size(type))
        self.move(found, value[0], type)
        return [found]

    # Calls

    def line(self):
        """The line of the source that calls something now, or 0."""
        return 0

    def call(self, code, shape, values, context=None):
        """The results of a call, one value for each. `code` is a text."""
        parts, result = [], None
        line = self.line()
        if shape.memory:
            result = self.scratch(shape.size)
            parts.append(result)
        for type, value in zip(shape.types, values, strict=True):
            if scalars(type) is None:
                parts.append(value[0])
            else:
                parts += [self.as_memory(part) for part in value]
        if context is not None:
            parts.append(context)
        text = "call " + shape.output + " " + code + "(" + ", ".join([p[0] + " " + p[1] for p in parts]) + ")"
        if line:
            self.library("void", "llvm.pcc.unwind.line", ("i32", str(line)))
        if shape.output == "void":
            self.emit(text)
            if result is None:
                return [[] for _ in shape.results]
            return [self.read(self.add(result, offset), type) for type, offset in zip(shape.results, shape.offsets)]
        given = self.give(shape.output, text)
        found, at, single = [], 0, shape.output[0] != "{"
        for type in shape.results:
            value = []
            for part, _ in scalars(type):
                one = given
                if not single:
                    one = self.give(in_memory(part), "extractvalue " + shape.output + " " + given[1] + ", " + str(at))
                if part == "i1":
                    one = self.give("i1", "trunc i8 " + one[1] + " to i1")
                value.append(one)
                at += 1
            found.append(value)
        return found

    def give_back(self, shape, values, out):
        """The end of a function."""
        if shape.memory:
            for type, offset, value in zip(shape.results, shape.offsets, values):
                self.write(self.add(out, offset), type, value)
            self.emit("ret void")
        else:
            parts = [self.as_memory(part) for value in values for part in value]
            if not parts:
                self.emit("ret void")
            elif len(parts) == 1:
                self.emit("ret " + parts[0][0] + " " + parts[0][1])
            else:
                made = "undef"
                for at, part in enumerate(parts):
                    made = self.give(shape.output, "insertvalue " + shape.output + " " + made + ", " + part[0] + " "
                                     + part[1] + ", " + str(at))[1]
                self.emit("ret " + shape.output + " " + made)
        self.live = False

    def receive(self, shape, names=None):
        """The values of the parameters, and the address for the results or None."""
        at, out, values = 0, None, []
        if shape.memory:
            out, at = ("ptr", "%a0"), 1
            self.own.add("%a0")  # Of the function that calls.
        for type in shape.types:
            parts = scalars(type)
            if parts is None:
                values.append([("ptr", "%a" + str(at))])
                at += 1
                continue
            value = []
            for part, _ in parts:
                one = in_memory(part), "%a" + str(at)
                value.append(self.give("i1", "trunc i8 " + one[1] + " to i1") if part == "i1" else one)
                at += 1
            values.append(value)
        return values, out, at

    def finish(self, name, shape, context=False, internal=False, attributes=""):
        """Add the function to the module."""
        if self.live:
            raise GoError("internal error: a function without an end: " + name)
        inputs = [type + " %a" + str(at) for at, type in enumerate(shape.inputs)]
        if context:
            inputs.append("ptr %context")
        body = self.lines
        self.module.defined.add(name)
        self.module.functions.append("\n".join([
            "define " + ("internal " if internal else "") + shape.output + " @" + name + "(" + ", ".join(inputs) + ")"
            + attributes + " {", "entry:", *self.entry, "  br label %body", "body:", *body, "}"]))

    # Functions of Go's runtime

    def runtime(self, name, *values, package="runtime"):
        """Call a function of a package that the compiler knows. The result is the list of its values."""
        function = self.program.packages[package].names.get(name)
        if function is None:
            raise GoError("internal error: no function " + package + "." + name)
        instance = function.instance()
        wanted = instance_shape(instance)
        return self.call(self.module_code(instance), wanted, values)

    def module_code(self, instance):
        """The text for the code of a function, which is then part of the program."""
        target = self.resolved(instance)
        if target is None:
            raise GoError("no body for the function " + instance.symbol())
        self.module.uses.setdefault(target, self.module.user)
        return self.module.code(mangled(target.symbol()), instance_shape(target))

    def resolved(self, instance):
        """The same function where it has a body."""
        if instance.function.node.body is not None:
            return instance
        found = self.program.definition(instance.symbol())
        if isinstance(found, objects.FunctionName) and found.node.body is not None:
            return found.instance()
        return None


def instance_shape(instance):
    type = instance.type
    receiver = () if instance.function.base is None else (instance.receiver,)
    return shape(receiver + type.parameters, type.results)


def method_word(type):
    """The type of the first parameter for a method in a table: the word of data in an interface."""
    return type if direct(type) else t.pointer(type)
