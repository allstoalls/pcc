"""Machine code for the functions of a program, as text in pcc's intermediate language.

`Emitter` is the `Machine` that writes instructions for what a body does. A handle is `(type, text)`, for example
`("i32", "%7")`. All functions that something reaches from the roots are written, each once.

A value travels between functions as its layout says: a number or a pointer in one register, a pair in two, and
anything else as the address of memory that the callee copies. A result in memory goes to an address that the caller
gives first. A function with `#[track_caller]` gets the location of the call as its last argument.
"""
from __future__ import annotations

import hashlib
import re

from . import vectors
from .allocation import Allocation
from .interfaces import COUNT, KIND, is_object
from .evaluation import evaluator
from .items import signature
from .layout import MEMORY, Scalar
from .machine import Frame, Machine, Place, Value
from .mir import TERMINATE, successors
from .tokens import RustError, Unsupported
from .types import substitute

_NUMBERS = {("int", 8): "i8", ("int", 16): "i16", ("int", 32): "i32", ("int", 64): "i64", ("int", 128): "i128",
            ("float", 16): "half", ("float", 32): "float", ("float", 64): "double", ("float", 128): "fp128"}
_INTEGER = {"+": "add", "-": "sub", "*": "mul", "&": "and", "|": "or", "^": "xor", "<<": "shl"}
_FLOATING = {"+": "fadd", "-": "fsub", "*": "fmul", "/": "fdiv", "%": "frem"}
_ORDER = {"<": "lt", "<=": "le", ">": "gt", ">=": "ge"}
_NAME = re.compile(r"[^A-Za-z0-9_.$]+")
_INLINE = 12  # Statements and calls of a function that is written into its callers.
_FOREIGN = 3  # The same for a function of another crate that does not ask for it.
_DEEP = 6
_ROOM = 120  # Lines that one call can become, with all that is written into it.
_LONG = 4000  # Lines from which on a function takes in only the smallest others.

# The functions that the language, not a crate, names.
_PANIC = "rust_begin_unwind"
_REFERENCE = re.compile(r"@([A-Za-z0-9_.$]+)")
_PARAMETER = re.compile(r" %a\d+")
_VALUE = re.compile(r"%\.\d+")
# What a value takes that nothing uses, and that does nothing else.
_SHARED = 24  # Bytes of a value whose memory others can use after it.
_PURE = frozenset(("alloca load getelementptr add sub mul and or xor shl lshr ashr icmp fcmp fadd fsub fmul fdiv fneg "
                   "trunc zext sext fptrunc fpext ptrtoint inttoptr bitcast select extractvalue insertvalue sitofp "
                   "uitofp").split())


def bits_type(scalar):
    return "ptr" if scalar.kind == "pointer" else _NUMBERS[scalar.kind, scalar.bits]


def is_truth(scalar):
    return scalar.bits == 8 and scalar.kind == "int" and scalar.low == 0 and scalar.high == 1


def register(scalar):
    """The type of a scalar outside memory: a truth value is a single bit there."""
    return "i1" if is_truth(scalar) else bits_type(scalar)


_MODULE_NAME = re.compile(rb"[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)*")


def float_text(bits, width):
    if width == 64:
        return "0x%016X" % bits
    if width == 32:
        from .numbers import converted
        exponent, fraction = bits >> 23 & 255, bits & 0x7FFFFF
        if exponent == 255:
            wide = bits >> 31 << 63 | 0x7FF << 52 | fraction << 29
        else:
            wide = converted(bits, 32, 64)
        return "0x%016X" % wide
    if width == 16:
        return "0xH%04X" % bits
    return "0xL%016X%016X" % (bits & (1 << 64) - 1, bits >> 64)


def _linked_name(item) -> str:
    """The name by which the linker knows an item of an `extern` block. macOS has some functions of C twice, and the
    suffix asks for the one with Apple's extensions. pcc's library has only that one."""
    return (item.attributes.text("link_name") or item.name).removesuffix("$DARWIN_EXTSN")


class Unit:
    """One module of the intermediate language."""

    def __init__(self, emitter):
        self.emitter = emitter
        self.functions, self.objects, self.declared, self.kept = [], [], {}, {}
        self.waiting = []

    def text(self):
        return self.texts(1)[0]

    def add_names(self):
        """Keep the literals that can be names of modules as C strings too. A Rust string has no end in memory, and
        whoever links a Python program looks for the modules that an extension imports by name."""
        names = sorted({bytes(memory.data) for _, memory in self.kept.values()
                        if memory is not None and _MODULE_NAME.fullmatch(memory.data)})
        if names and any(crate.interface for crate in self.emitter.program.crates.values()):
            data = b"\0" + b"\0".join(names) + b"\0"
            self.objects.append("@" + self.emitter.prefix + "module.names = internal constant [" + str(len(data)) + (
                ' x i8] c"\\' + data.hex("\\").upper() + '", align 1'))

    def texts(self, count):
        """The module, in `count` parts of about the same size that can be compiled at the same time."""
        head = ['target triple = "' + self.emitter.triple + '"', 'target datalayout = ""']
        self.add_names()
        if count == 1:
            return ["\n".join([*head, *self.objects, *self.declared.values(), *self.functions]) + "\n"]
        known = {}  # What to say about a name in the parts that do not define it.
        for text in self.objects:
            name = text[1:text.index(" ")]
            local = "thread_local " if " thread_local " in text[:len(name) + 60] else ""
            # The code of `asm!` stays internal: each part that calls it has its own.
            shared = " = external " in text or ", section " in text
            known[name] = text if shared else "@" + name + " = external " + local + "global i8"
        known.update(self.declared)
        for text in self.functions:
            line = text[:text.index("\n")]
            known[_REFERENCE.search(line)[1]] = "declare " + _PARAMETER.sub("", line[7:-2]).replace("internal ", "", 1)
        parts = [[] for _ in range(count)]
        sizes = [0] * count
        for text in (*self.objects, *self.functions):
            least = sizes.index(min(sizes)) if text[0] == "d" else 0
            if text[0] != "@" or " = external " not in text and ", section " not in text:
                parts[least].append(text)
                sizes[least] += len(text) + 200
        found = []
        for texts in parts:
            own, used = set(), {}
            for text in texts:
                names = _REFERENCE.findall(text)
                own.add(names[0])
                used.update(dict.fromkeys(names))
            lines = [known[n] for n in used if n not in own]
            lines.sort(key=lambda t: t[0] != "@")
            texts = [t.replace(" = internal ", " = ", 1) if t[0] == "@" else t.replace("define internal ", "define ", 1)
                     for t in texts]
            texts.sort(key=lambda t: t[0] != "@")
            objects = sum(t[0] == "@" for t in texts)
            found.append("\n".join([*head, *texts[:objects], *lines, *texts[objects:]]) + "\n")
        return found


class Landing:
    """Where a panic enters a function: what keeps the panic, and what gives the label of the block."""
    __slots__ = ("exception", "label")

    def __init__(self, exception, label):
        self.exception, self.label = exception, label


class Emitter(Machine):
    def __init__(self, program, triple="arm64-apple-darwin"):
        self.interpreter = evaluator(program)
        super().__init__(program, self.interpreter.layouts, self.interpreter.instances)
        self.evaluator, self.triple = self.interpreter, triple
        self.unit = Unit(self)
        self.names, self.taken, self.shapes, self.done, self.waiting = {}, {}, {}, set(), []
        self.statics = {}
        self.prefix = "rs." + _NAME.sub("_", list(program.crates.values())[-1].name) + "."
        self.allocation = Allocation(self)
        self.lines = self.entry = self.block = None
        self.serial, self.pos, self.depth, self.limit = 0, 0, 0, 0
        self.held, self.written, self.wanted = {}, {}, set()  # About slots: see `write_slot`.
        self.used, self.spare = [], []  # Memory as (size, alignment, name): what has a value now, and what has none.
        # Where a panic in the next call goes: a `Landing`, TERMINATE, or None for the caller of this function.
        self.target, self.landings, self.cold = None, 0, False

    # Text

    def emit(self, text):
        self.lines.append("  " + text)

    def give(self, type, text):
        self.serial += 1
        name = "%." + str(self.serial)
        self.lines.append("  " + name + " = " + text)
        return type, name

    def label(self):
        self.serial += 1
        return "b" + str(self.serial)

    def start(self, label):
        self.lines.append(label + ":")
        self.block = label
        self.held = {}

    def jump(self, label):
        self.lines.append("  br label %" + label)

    def choose(self, condition, yes, no):
        self.lines.append("  br i1 " + condition[1] + ", label %" + yes + ", label %" + no)

    def room(self, type, align=None):
        """Memory of the function, reserved at its start."""
        self.serial += 1
        name = "%." + str(self.serial)
        self.entry.append("  " + name + " = alloca " + type + (", align " + str(align) if align else ""))
        return "ptr", name

    # Storage

    def new_slot(self, scalar):
        type = register(scalar)
        return self.room(type)[1], type

    def read_slot(self, slot, scalar):
        name, type = slot
        found = self.held.get(name)
        if found is None:
            self.wanted.add(name)
            found = self.held[name] = self.give(type, "load " + type + ", ptr " + name)
        return found

    def write_slot(self, slot, scalar, part):
        """Only slots are read and written here, so a block knows what is in them. What nothing reads, `lean` removes."""
        name, type = slot
        part = self.held[name] = self.as_type(part, type)
        self.written.setdefault(name, []).append(len(self.lines))
        self.emit("store " + type + " " + part[1] + ", ptr " + name)

    def lean(self):
        """The lines of the function without what nothing uses."""
        lines = self.lines
        for name, places in self.written.items():
            if name not in self.wanted:
                for place in places:
                    lines[place] = ""
        used, kept = set(), []
        for part in (lines, self.entry):
            for line in reversed(part):
                if line[:4] == "  %.":
                    name, _, rest = line[2:].partition(" = ")
                    if name not in used:
                        operation, _, more = rest.partition(" ")
                        if operation in _PURE and not more.startswith(("atomic", "volatile")):
                            continue
                    line_values = _VALUE.findall(rest)
                elif line:
                    line_values = _VALUE.findall(line)
                else:
                    continue
                used.update(line_values)
                kept.append(line)
            kept.append(None)
        at = kept.index(None)
        return kept[:at][::-1], kept[at + 1:-1][::-1]

    def new_memory(self, size, align):
        """Memory for a value until the end of the statement that is being written, or of the function at its start."""
        if not _SHARED <= size or align > 16:
            return self.own_memory(size, align)
        fit = None
        for one in self.spare:
            if size <= one[0] <= 2 * size + 64 and align <= one[1] and (fit is None or one[0] < fit[0]):
                fit = one
        if fit is None:
            fit = size, align, self.own_memory(size, align)[1]
        else:
            self.spare.remove(fit)
        self.used.append(fit)
        return "ptr", fit[2]

    def release(self, count):
        """Only the first `count` memories in use keep their values."""
        self.spare += self.used[count:]
        del self.used[count:]

    def own_memory(self, size, align):
        if align > 16:  # More than the stack has: an aligned part of something larger.
            _, wide = self.room("[" + str((size + align) // 16) + " x i128]", 16)
            steps = "ptrtoint ptr {} to i64", "add i64 {}, " + str(align - 1), "and i64 {}, " + str(-align), (
                "inttoptr i64 {} to ptr")
            for step in steps:
                self.serial += 1
                self.entry.append("  %." + str(self.serial) + " = " + step.format(wide))
                wide = "%." + str(self.serial)
            return "ptr", wide
        if align > 8:
            return self.room("[" + str((size + 15) // 16) + " x i128]", align)
        unit = {1: "i8", 2: "i16", 4: "i32", 8: "i64"}[align]
        # What several values share has the size of the largest and the alignment of the strictest.
        return self.room("[" + str((size + align - 1) // align) + " x " + unit + "]", align)

    def dangling(self, align):
        return "ptr", "inttoptr (i64 " + str(align) + " to ptr)"

    def read(self, address, scalar, align):
        type = bits_type(scalar)
        found = self.give(type, "load " + type + ", ptr " + address[1] + ", align " + str(align))
        return self.give("i1", "trunc i8 " + found[1] + " to i1") if is_truth(scalar) else found

    def write(self, address, scalar, part, align):
        type = bits_type(scalar)
        part = self.as_type(part, type)
        self.emit("store " + type + " " + part[1] + ", ptr " + address[1] + ", align " + str(align))

    def move_memory(self, target, source, size, align):
        if target[1] == source[1]:
            return
        if size <= 32:
            offset, found = 0, []
            for step in (8, 4, 2, 1):
                while size - offset >= step:
                    type = "i" + str(8 * step)
                    at = min(align, offset & -offset) if offset else align
                    found.append((offset, type, at, self.give(type, "load " + type + ", ptr " + self.add(
                        source, offset)[1] + ", align " + str(at))))
                    offset += step
            for offset, type, at, part in found:
                self.emit("store " + type + " " + part[1] + ", ptr " + self.add(target, offset)[1] + ", align " + str(at))
            return
        self.move_many(target, source, ("i64", str(size)), align, False, False)

    def move_many(self, target, source, size, align, overlapping, volatile):
        name = "llvm.memmove.p0.p0.i64" if overlapping else "llvm.memcpy.p0.p0.i64"
        self.runtime("void", name, target, source, size, ("i1", "true" if volatile else "false"))

    def set_many(self, target, byte, size, align, volatile):
        self.runtime("void", "llvm.memset.p0.i64", target, byte, size, ("i1", "true" if volatile else "false"))

    def fill(self, out, value, count):
        inner = self.layout(value.type)
        size = inner.size * count
        if value.parts is not None and len(value.parts) == 1:
            part = value.parts[0]
            if part[1] in ("0", "false", "null") or inner.size == 1:
                byte = self.as_type(part, "i8") if inner.size == 1 else ("i8", "0")
                if size > 16:
                    self.set_many(out.address, byte, ("i64", str(size)), out.align, False)
                    return
        if count <= 4:
            for number in range(count):
                self.store(self.fixed_element(out, number), value)
            return
        slot = self.room("i64")[1]
        self.emit("store i64 0, ptr " + slot)
        again, after = self.label(), self.label()
        self.jump(again)
        self.start(again)
        number = self.give("i64", "load i64, ptr " + slot)
        self.store(self.element(out, number), value)
        following = self.give("i64", "add i64 " + number[1] + ", 1")
        self.emit("store i64 " + following[1] + ", ptr " + slot)
        self.choose(self.give("i1", "icmp ult i64 " + following[1] + ", " + str(count)), again, after)
        self.start(after)

    def add(self, address, offset):
        if not offset:
            return address
        return self.give("ptr", "getelementptr i8, ptr " + address[1] + ", i64 " + str(offset))

    def scaled(self, address, index, stride):
        if not stride:
            return address
        if stride in (1, 2, 4, 8):
            return self.give("ptr", "getelementptr i%d, ptr %s, i64 %s" % (8 * stride, address[1], index[1]))
        offset = self.arithmetic("*", index, ("i64", str(stride)), self.size_scalar)
        return self.give("ptr", "getelementptr i8, ptr " + address[1] + ", i64 " + offset[1])

    # Numbers

    def integer(self, number, scalar):
        type = register(scalar)
        if type == "ptr":
            return ("ptr", "null") if not number else ("ptr", "inttoptr (i64 " + str(number) + " to ptr)")
        if scalar.kind == "float":
            return type, float_text(number, scalar.bits)
        if type == "i1":
            return type, "true" if number else "false"
        if number >> scalar.bits - 1:
            number -= 1 << scalar.bits
        return type, str(number)

    def as_type(self, part, type):
        """The same bits as another type of the same size, or a truth value as a byte and back."""
        own, text = part
        if own == type:
            return part
        if own == "i1":
            if text in ("true", "false"):
                part = "i8", "1" if text == "true" else "0"
            else:
                part = self.give("i8", "zext i1 " + text + " to i8")
            return self.as_type(part, type)
        if type == "i1":
            part = self.as_type(part, "i8")
            return self.give("i1", "trunc i8 " + part[1] + " to i1")
        if own == "ptr":
            if text == "null":
                part = "i64", "0"
            else:
                part = self.give("i64", "ptrtoint ptr " + text + " to i64")
            return self.as_type(part, type)
        if type == "ptr":
            part = self.as_type(part, "i64")
            return self.give("ptr", "inttoptr i64 " + part[1] + " to ptr")
        return self.give(type, "bitcast " + own + " " + text + " to " + type)

    def same_bits(self, part, a, b):
        return self.as_type(part, register(b))

    def arithmetic(self, operator, a, b, scalar):
        type = a[0]
        if scalar.kind == "float" and operator == "%" and scalar.bits in (32, 64):
            return self.runtime(type, "fmod" if scalar.bits == 64 else "fmodf", a, b)
        if scalar.kind == "float":
            return self.give(type, _FLOATING[operator] + " " + type + " " + a[1] + ", " + b[1])
        if type == "ptr":
            raise RustError("internal error: arithmetic with a pointer", self.pos)
        b = self.as_type(b, type)
        if operator in ("*", "+", "-", ">>", "<<", "&", "|") and a[1].lstrip("-").isdigit() and b[1].lstrip("-").isdigit():
            known = self.known(operator, int(a[1]), int(b[1]), scalar)
            if known is not None:
                return known
        if operator == "*" and b[1] == "1" or operator in "+-|^" and b[1] == "0" or operator in ("<<", ">>") and b[1] == "0":
            return a
        name = _INTEGER.get(operator)
        if name is None:
            if operator == ">>":
                name = "ashr" if scalar.signed else "lshr"
            else:
                name = ("s" if scalar.signed else "u") + ("div" if operator == "/" else "rem")
        return self.give(type, name + " " + type + " " + a[1] + ", " + b[1])

    def known(self, operator, a, b, scalar):
        mask = (1 << scalar.bits) - 1
        if operator == ">>":
            if not scalar.signed:
                a &= mask
            found = a >> (b & mask)
        else:
            found = {"*": a * b, "+": a + b, "-": a - b, "&": a & b, "|": a | b}.get(operator)
            if found is None:
                found = a << (b & mask)
        return self.integer(found & mask, Scalar("int", scalar.bits))

    def negate(self, part, scalar):
        return self.give(part[0], "fneg " + part[0] + " " + part[1])

    def compare(self, operator, a, b, scalar):
        type = a[0]
        if scalar.kind == "float":
            name = "oeq" if operator == "==" else "une" if operator == "!=" else "o" + _ORDER[operator]
            return self.give("i1", "fcmp " + name + " " + type + " " + a[1] + ", " + b[1])
        b = self.as_type(b, type)
        if operator in ("==", "!="):
            name = "eq" if operator == "==" else "ne"
        else:
            name = ("s" if scalar.signed and type != "i1" else "u") + _ORDER[operator]
        return self.give("i1", "icmp " + name + " " + type + " " + a[1] + ", " + b[1])

    def truth(self, part):
        return part if part[0] == "i1" else self.as_type(part, "i1")

    def select(self, condition, a, b, scalar):
        if a == b:
            return a
        b = self.as_type(b, a[0])
        return self.give(a[0], "select i1 " + self.truth(condition)[1] + ", " + a[0] + " " + a[1] + ", " + b[0] + " " + b[1])

    def resize(self, part, a, b):
        type, wanted = part[0], register(b)
        if type == wanted:
            return part
        if type == "ptr" or wanted == "ptr":
            return self.as_type(part, wanted)
        if wanted == "i1":
            return self.give("i1", "trunc " + type + " " + part[1] + " to i1")
        own, size = int(type[1:]), int(wanted[1:])
        if part[1].lstrip("-").isdigit() or part[1] in ("true", "false"):
            number = {"true": 1, "false": 0}.get(part[1])
            if number is None:
                number = int(part[1])
                if not a.signed:
                    number &= (1 << own) - 1
            return self.integer(number & (1 << size) - 1, Scalar("int", size))
        if own > size:
            how = "trunc"
        else:
            how = "sext" if a.signed and own > 1 else "zext"
        return self.give(wanted, how + " " + type + " " + part[1] + " to " + wanted)

    def to_float(self, part, a, b):
        part = self.as_type(part, bits_type(a))
        wanted = register(b)
        return self.give(wanted, ("sitofp " if a.signed else "uitofp ") + part[0] + " " + part[1] + " to " + wanted)

    def to_integer(self, part, a, b):
        """The nearest number of the integer type, and 0 for NaN."""
        from .numbers import from_integer, parts
        type, wanted = part[0], register(b)
        low, high = (-(1 << b.bits - 1), (1 << b.bits - 1) - 1) if b.signed else (0, (1 << b.bits) - 1)
        ends = []
        for end in (low, high):
            bits = from_integer(end, a.bits)
            sign, size = parts(bits, a.bits)
            if size == "inf" or size > abs(end):  # The next number towards 0.
                bits -= 1
            ends.append((type, float_text(bits, a.bits)))
        found = self.give(wanted, ("fptosi " if b.signed else "fptoui ") + type + " " + part[1] + " to " + wanted)
        less = self.give("i1", "fcmp ult " + type + " " + part[1] + ", " + ends[0][1])
        more = self.give("i1", "fcmp ogt " + type + " " + part[1] + ", " + ends[1][1])
        mask = (1 << b.bits) - 1
        found = self.select(less, self.integer(low & mask, b), found, b)
        found = self.select(more, self.integer(high & mask, b), found, b)
        if b.signed:
            number = self.give("i1", "fcmp ord " + type + " " + part[1] + ", " + part[1])
            found = self.select(number, found, self.integer(0, b), b)
        return found

    def resize_float(self, part, a, b):
        wanted = register(b)
        return self.give(wanted, ("fptrunc " if a.bits > b.bits else "fpext ") + part[0] + " " + part[1] + " to " + wanted)

    def exact_division(self, part, stride, scalar):
        if not stride & stride - 1:
            shift = stride.bit_length() - 1
            return self.give("i64", "ashr i64 " + part[1] + ", " + str(shift)) if shift else part
        return self.arithmetic("/", part, ("i64", str(stride)), scalar)

    def bits(self, name, part, scalar):
        width = scalar.bits
        plain = Scalar("int", width)
        part = self.as_type(part, "i" + str(width))
        type = part[0]
        if name in ("ctpop", "ctlz", "cttz"):
            wide = Scalar("int", 32) if width < 32 else plain
            part = self.resize(part, plain, wide)
            type = part[0]
            if name == "ctpop":
                return self.runtime(type, "llvm.ctpop." + type, part)
            if name == "cttz" and width < 32:
                part = self.arithmetic("|", part, self.integer(1 << width, wide), wide)
            found = self.runtime(type, "llvm." + name + "." + type, part, ("i1", "false"))
            return found if name == "cttz" else self.arithmetic("-", found, self.integer(wide.bits - width, wide), wide)
        if width > 8:
            part = self.runtime(type, "llvm.bswap." + type, part)
        if name == "bitreverse":
            for shift, byte in ((4, 0x0F), (2, 0x33), (1, 0x55)):
                mask = self.integer(int.from_bytes(bytes((byte,)) * (width // 8), "little"), plain)
                count = self.integer(shift, plain)
                high = self.arithmetic("&", self.arithmetic(">>", part, count, plain), mask, plain)
                low = self.arithmetic("<<", self.arithmetic("&", part, mask, plain), count, plain)
                part = self.arithmetic("|", high, low, plain)
        return self.as_type(part, register(scalar))

    def overflowing(self, operator, a, b, scalar):
        """The low bits of the exact result, and whether that is all of it."""
        width = scalar.bits
        zero = self.integer(0, scalar)
        if operator != "*":
            found = self.arithmetic(operator, a, b, scalar)
            if not scalar.signed:
                return found, self.compare("<", found, a, scalar) if operator == "+" else self.compare("<", a, b, scalar)
            x = self.arithmetic("^", a, found if operator == "+" else b, scalar)
            y = self.arithmetic("^", b if operator == "+" else a, found, scalar)
            return found, self.compare("<", self.arithmetic("&", x, y, scalar), zero, scalar)
        if width < 128:
            wide = Scalar("int", 2 * width, scalar.signed)
            exact = self.arithmetic("*", self.resize(a, scalar, wide), self.resize(b, scalar, wide), wide)
            found = self.resize(exact, wide, scalar)
            return found, self.compare("!=", self.resize(found, scalar, wide), exact, wide)
        return self.wide_product(a, b, scalar)

    def wide_product(self, a, b, scalar):
        """128 bits: the product of the halves tells whether there is more."""
        plain, half = Scalar("int", 128), Scalar("int", 64)
        negative = None
        if scalar.signed:
            zero = self.integer(0, scalar)
            x, y = self.compare("<", a, zero, scalar), self.compare("<", b, zero, scalar)
            negative = self.give("i1", "xor i1 " + x[1] + ", " + y[1])
            a = self.select(x, self.arithmetic("-", zero, a, plain), a, plain)
            b = self.select(y, self.arithmetic("-", zero, b, plain), b, plain)
        shift = self.integer(64, plain)
        halves = []
        for one in (a, b):
            halves.append(self.resize(self.resize(one, plain, half), half, plain))
            halves.append(self.arithmetic(">>", one, shift, plain))
        low_a, high_a, low_b, high_b = halves
        nothing = self.integer(0, plain)
        both = self.give("i1", "and i1 " + self.compare("!=", high_a, nothing, plain)[1] + ", " + self.compare(
            "!=", high_b, nothing, plain)[1])
        x, y = self.arithmetic("*", low_a, high_b, plain), self.arithmetic("*", high_a, low_b, plain)
        most = self.integer((1 << 64) - 1, plain)
        flags = [both, self.compare(">", x, most, plain), self.compare(">", y, most, plain)]
        middle = self.arithmetic("<<", self.arithmetic("+", x, y, plain), shift, plain)
        low = self.arithmetic("*", low_a, low_b, plain)
        found = self.arithmetic("+", low, middle, plain)
        flags.append(self.compare("<", found, low, plain))
        flags.append(self.compare(">", self.arithmetic("+", x, y, plain), most, plain))
        if negative is not None:
            limit = self.select(negative, self.integer(1 << 127, plain), self.integer((1 << 127) - 1, plain), plain)
            flags.append(self.compare(">", found, limit, plain))
            found = self.select(negative, self.arithmetic("-", nothing, found, plain), found, plain)
        flag = flags[0]
        for one in flags[1:]:
            flag = self.give("i1", "or i1 " + flag[1] + ", " + one[1])
        return found, flag

    _LIBRARY = {"powi": None, "sin": "sin", "cos": "cos", "pow": "pow", "exp": "exp", "exp2": "exp2", "log": "log",
                "log10": "log10", "log2": "log2", "fma": "fma", "fmuladd": None, "round": "round", "trunc": "trunc",
                "round_ties_even": "rint", "sqrt": "sqrt", "floor": "floor", "ceil": "ceil", "fabs": "fabs",
                "copysign": "copysign", "minnum": "fmin", "maxnum": "fmax"}

    def float_call(self, name, parts, scalar):
        type, width = register(scalar), scalar.bits
        if width in (16, 128):
            if name in ("fabs", "copysign"):
                integer = Scalar("int", width)
                sign = self.integer(1 << width - 1, integer)
                rest = self.integer((1 << width - 1) - 1, integer)
                found = self.arithmetic("&", self.same_bits(parts[0], scalar, integer), rest, integer)
                if name == "copysign":
                    other = self.arithmetic("&", self.same_bits(parts[1], scalar, integer), sign, integer)
                    found = self.arithmetic("|", found, other, integer)
                return self.same_bits(found, integer, scalar)
            if width == 128:
                raise Unsupported("`" + name + "` of a 128-bit floating-point number", self.pos)
            double = Scalar("float", 64)
            wide = [self.resize_float(p, scalar, double) if p[0] == type else p for p in parts]
            return self.resize_float(self.float_call(name, wide, double), double, scalar)
        suffix = "f" if width == 32 else ""
        if name == "fmuladd":
            return self.arithmetic("+", self.arithmetic("*", parts[0], parts[1], scalar), parts[2], scalar)
        if name == "powi":
            exponent = self.to_float(parts[1], Scalar("int", 32, True), scalar)
            return self.runtime(type, "pow" + suffix, parts[0], exponent)
        if name in ("sqrt", "floor", "ceil", "trunc", "fabs", "copysign"):
            return self.runtime(type, "llvm." + name + ".f" + str(width), *parts)
        return self.runtime(type, self._LIBRARY[name] + suffix, *parts)

    def compare_bytes(self, left, right, count):
        return self.runtime("i32", "memcmp", left, right, count)

    def hidden(self, value):
        """A value that the optimizer cannot follow."""
        if value.parts is None or not value.parts:
            return value
        found = []
        for type, text in value.parts:
            kept = "i8" if type == "i1" else type
            slot = self.room(kept)[1]
            self.emit("store volatile " + kept + " " + self.as_type((type, text), kept)[1] + ", ptr " + slot)
            found.append(self.as_type(self.give(kept, "load volatile " + kept + ", ptr " + slot), type))
        return Value(value.type, tuple(found))

    def stop(self, abort):
        if abort:
            self.runtime("void", "llvm.trap")

    # Atomic operations

    def fence(self, order, single):
        if not single:
            self.emit("fence " + order)

    def atomic_read(self, address, scalar, order):
        type = bits_type(scalar)
        found = self.give(type, "load atomic " + type + ", ptr " + address[1] + " " + order + ", align " + str(scalar.size))
        return self.as_type(found, register(scalar))

    def atomic_write(self, address, scalar, part, order):
        type = bits_type(scalar)
        self.emit("store atomic " + type + " " + self.as_type(part, type)[1] + ", ptr " + address[1] + " " + order
                  + ", align " + str(scalar.size))

    def statement(self, statement):
        _, place, value, pos = statement
        known = value[0] in ("ref", "raw") and self.object_field(value[1]) or self.object_field(place)
        if known and known[1] == COUNT:
            self.pos = pos
            change = value[0] == "binary" and value[1] in ("+", "-") and value[2] == ("copy", place) and value[3]
            if not change or change[0] != "constant" or change[1][0] != "scalar" or (
                    str(change[1][1]) != "1"):
                raise Unsupported("a reference count that is not only read or changed by one", pos)
            object = super().place((place[0], place[1][:known[0]]))
            self.library_call("Py_INCREF" if value[1] == "+" else "Py_DECREF", "void", object.address)
            return
        super().statement(statement)

    def object_field(self, place):
        """The number of the step that goes from an object to its reference count or type, and the field's name, if the
        object is behind a pointer. `interfaces` says more."""
        local, steps = place
        behind = False
        for number, step in enumerate(steps):
            if step[0] == "deref":
                behind = True
            elif step[0] != "field":
                behind = False
            elif behind:
                type = self.place_type((local, steps[:number]))
                if is_object(type):
                    name = type.item.node.fields[step[1]].name
                    return (number, name) if name in (COUNT, KIND) else None
        return None

    def place(self, place):
        known = self.object_field(place) if len(place[1]) > 1 else None
        if known is None:
            return super().place(place)
        number, name = known
        object = super().place((place[0], place[1][:number]))
        type = self.place_type((place[0], place[1][:number + 1]))
        if name == KIND:
            found = Place(type, self.library_call("pcc_capi_type_addr", "ptr", object.address), None, 8)
        else:
            found = Place(type, self.new_memory(8, 8), None, 8)
            self.emit("store i64 " + self.library_call("pcc_capi_refcnt", "i64", object.address)[1] + ", ptr " + found.address[1])
        for step in place[1][number + 1:]:
            found = self.step(found, step)
        return found

    def library_call(self, name, result, *parts):
        """A call of a function of the library that is no item of a crate."""
        self.unit.declared[name] = "declare " + result + " @" + name + "(" + ", ".join([p[0] for p in parts]) + ")"
        text = "call " + result + " @" + name + "(" + ", ".join([p[0] + " " + p[1] for p in parts]) + ")"
        if result == "void":
            self.emit(text)
            return None
        return self.give(result, text)

    def atomic_exchange(self, address, scalar, old, new, order, failed, weak):
        type = "i" + str(scalar.bits)
        old, new = self.as_type(old, type), self.as_type(new, type)
        pair = "{ " + type + ", i1 }"
        found = self.give(pair, "cmpxchg ptr " + address[1] + ", " + type + " " + old[1] + ", " + type + " " + new[1]
                          + " " + order + " " + failed)
        before = self.give(type, "extractvalue " + pair + " " + found[1] + ", 0")
        return self.as_type(before, register(scalar)), self.give("i1", "extractvalue " + pair + " " + found[1] + ", 1")

    _UPDATES = {"xchg": "xchg", "xadd": "add", "xsub": "sub", "and": "and", "or": "or", "xor": "xor"}

    def atomic_update(self, name, address, scalar, part, order):
        type = "i" + str(scalar.bits)
        part = self.as_type(part, type)
        known = self._UPDATES.get(name)
        if known is not None:
            found = self.give(type, "atomicrmw " + known + " ptr " + address[1] + ", " + type + " " + part[1] + " " + order)
            return self.as_type(found, register(scalar))
        plain = Scalar("int", scalar.bits, name in ("max", "min"))
        slot = self.room(type)[1]
        first = self.atomic_read(address, plain, "monotonic")
        self.emit("store " + type + " " + first[1] + ", ptr " + slot)
        again, after = self.label(), self.label()
        self.jump(again)
        self.start(again)
        old = self.give(type, "load " + type + ", ptr " + slot)
        if name == "nand":
            new = self.arithmetic("^", self.arithmetic("&", old, part, plain), self.integer((1 << scalar.bits) - 1, plain), plain)
        else:
            new = self.select(self.compare(">" if name.endswith("max") else "<", old, part, plain), old, part, plain)
        failed = {"release": "monotonic", "acq_rel": "acquire"}.get(order, order)
        seen, done = self.atomic_exchange(address, plain, old, new, order, failed, False)
        self.emit("store " + type + " " + seen[1] + ", ptr " + slot)
        self.choose(done, after, again)
        self.start(after)
        return self.as_type(old, register(scalar))

    # What a constant refers to

    def static_bytes(self, data):
        return self.constant_address(self.interpreter.static_bytes(data).memory)

    def constant_address(self, memory):
        return "ptr", self.object(memory)

    def constant_value(self, memory, type):
        """A constant: its numbers, or the address of its bytes."""
        layout = self.layout(type)
        form = layout.form
        if form[0] == "none":
            return Value(type, ())
        if form[0] not in ("scalar", "pair"):
            return Value(type, None, self.constant_address(memory), None, max(memory.align, layout.align))
        parts, offset = [], 0
        for scalar in form[1:]:
            offset = -(-offset // scalar.size) * scalar.size
            pointer = memory.pointers.get(offset)
            if pointer is not None and scalar.size == 8:
                parts.append(self.as_type(("ptr", self.reference(pointer)), register(scalar)))
            else:
                parts.append(self.integer(int.from_bytes(memory.data[offset:offset + scalar.size], "little"), scalar))
            offset += scalar.size
        return Value(type, tuple(parts))

    def reference(self, pointer):
        """The text for a pointer to a part of an object."""
        base = self.object(pointer.memory)
        if not pointer.offset:
            return base
        if base.startswith("inttoptr"):
            return "inttoptr (i64 " + str(int(base.split()[2]) + pointer.offset) + " to ptr)"
        return "getelementptr (i8, ptr " + base + ", i64 " + str(pointer.offset) + ")"

    def object(self, memory, writable=False):
        """The name of the object for what the interpreter keeps in memory."""
        kind = memory.kind
        if kind == "function":
            return "@" + self.symbol(memory.item)
        if kind in ("static", "filled"):
            return "@" + self.static(memory.item)
        found = self.unit.kept.get(id(memory))
        if found is None:
            if not memory.data:
                return "inttoptr (i64 " + str(memory.align) + " to ptr)"
            name = "@" + self.prefix + "data." + str(len(self.unit.kept))
            found = self.unit.kept[id(memory)] = name, memory
            self.unit.objects.append("")
            place = len(self.unit.objects) - 1
            type, text = self.contents(memory, writable)
            kind = "global " if writable else "constant "
            self.unit.objects[place] = name + " = internal " + kind + type + " " + text + ", align " + str(memory.align)
        return found[0]

    def contents(self, memory, writable):
        """The type and the initial value of an object."""
        data = bytes(memory.data)
        if not memory.pointers:
            type = "[" + str(len(data)) + " x i8]"
            return type, "zeroinitializer" if not any(data) else 'c"\\' + data.hex("\\").upper() + '"'
        parts, at = [], 0

        def some(end):
            piece = data[at:end]
            if piece:
                parts.append(("[" + str(len(piece)) + " x i8]", 'c"\\' + piece.hex("\\").upper() + '"'))
        for offset in sorted(memory.pointers):
            some(offset)
            pointer = memory.pointers[offset]
            if writable and pointer.memory.kind == "data":
                self.object(pointer.memory, True)
            parts.append(("ptr", self.reference(pointer)))
            at = offset + 8
        some(len(data))
        if any(offset & 7 for offset in memory.pointers):
            raise Unsupported("a pointer in packed static memory", self.pos)
        return "{ " + ", ".join(t for t, _ in parts) + " }", "{ " + ", ".join(t + " " + x for t, x in parts) + " }"

    def static(self, item):
        """The name of a static, which is defined when something needs it."""
        found = self.statics.get(item)
        if found is None:
            foreign = item.node.value is None
            attributes = item.attributes
            exported = attributes.text("export_name") or (item.name if "no_mangle" in attributes else None)
            local = "thread_local" in attributes
            if foreign:
                found = self.statics[item] = _linked_name(item)
                self.unit.objects.append("@" + found + " = external " + ("thread_local " if local else "") + "global i8")
                return found
            found = self.statics[item] = exported or self.unique(item.path())
            self.unit.objects.append("")
            place = len(self.unit.objects) - 1
            memory = self.interpreter.constant(item, ())
            type, text = self.contents(memory, True) if memory.data else ("[1 x i8]", "zeroinitializer")
            self.unit.objects[place] = "@%s = %s%sglobal %s %s, align %d" % (
                found, "" if exported else "internal ", "thread_local " if local else "", type, text, memory.align)
        return found

    def static_address(self, item):
        name = "@" + self.static(item)
        if "thread_local" in item.attributes:
            return self.runtime("ptr", "llvm.threadlocal.address.p0", ("ptr", name))
        return "ptr", name

    def function_address(self, instance):
        return "ptr", "@" + self.symbol(instance)

    def table_address(self, table):
        return self.constant_address(self.interpreter.table_address(table).memory)

    def location(self, pos):
        return self.constant_address(self.interpreter.location(pos).memory)

    # Names

    def unique(self, name):
        text = _NAME.sub("_", name)
        if len(text) > 120:
            text = text[:100] + hashlib.sha256(name.encode()).hexdigest()[:16]
        count = self.taken.get(text, 0)
        self.taken[text] = count + 1
        return self.prefix + text + ("" if not count else "." + str(count))

    def symbol(self, instance):
        """The name of a function. Whatever has one is written or declared."""
        found = self.names.get(instance)
        if found is not None:
            return found
        item, foreign = instance.item, instance.kind == "foreign"
        if instance.kind == "intrinsic":
            raise Unsupported("the address of the intrinsic `" + item.name + "`", self.pos)
        exported = False
        if instance.outside is not None:
            shape = self.shape_of(instance)
            item.crate.interface.used_function(
                instance.outside, item, [self.layout(t) for t in shape.types], self.layout(shape.output))
            found = self.names[instance] = instance.outside.symbol
            self.declare(found, shape)
            return found
        if foreign:  # Another crate can have the function.
            provided = self.allocation.provide(_PANIC if item.attributes.text("lang") == "panic_impl" else (
                _linked_name(item)))
            if provided is not None:
                found = self.names[instance] = self.symbol(provided)
                return found
        if item is not None and instance.kind in ("fn", "foreign"):
            attributes = item.attributes
            if attributes.text("lang") == "panic_impl" or "panic_handler" in attributes:
                found, exported = _PANIC, True
            elif foreign:
                found = _linked_name(item)
            else:
                found = attributes.text("export_name")
                if found is None and ("no_mangle" in attributes or "rustc_std_internal_symbol" in attributes):
                    found = item.name
                exported = found is not None
        if found is None:
            found = self.unique(repr(instance))
        self.names[instance] = found
        if foreign:
            self.declare(found, self.shape_of(instance))
        elif found not in self.done:
            self.done.add(found)
            self.waiting.append((instance, exported))
        return found

    def declare(self, name, shape):
        if name not in self.unit.declared and name not in self.done:
            self.unit.declared[name] = "declare " + shape.result + " @" + name + "(" + ", ".join(
                shape.inputs + ["..."] * shape.variadic) + ")"

    def runtime(self, result, name, *parts):
        """Call a function of the C library or of the intermediate language."""
        if name not in self.unit.declared:
            self.unit.declared[name] = "declare " + result + " @" + name + "(" + ", ".join(p[0] for p in parts) + ")"
        text = "call " + result + " @" + name + "(" + ", ".join(p[0] + " " + p[1] for p in parts) + ")"
        if result == "void":
            self.emit(text)
            return None
        return self.give(result, text)

    # Calls

    def shape_of(self, instance):
        if instance.data is None:
            inputs, output = self.instances.types(instance)
            abi, variadic = "Rust", False
            if instance.kind in ("fn", "foreign"):
                known = signature(instance.item)
                abi, variadic = known.abi, known.variadic
                if instance.outside is not None:
                    abi = "C"
            instance.data = self.shape(inputs, output, abi, variadic, instance.tracked)
        return instance.data

    def shape(self, inputs, output, abi="Rust", variadic=False, tracked=False):
        if abi not in ("Rust", "rust-call", "rust-cold", "rust-intrinsic"):
            from .calling import foreign_shape
            return foreign_shape(self, inputs, output, abi, variadic)
        return Shape(self, inputs, output, tracked)

    def run_instance(self, instance, values, out):
        if instance.kind == "foreign" and (instance.item.attributes.text("link_name") or "").startswith("llvm."):
            vectors.foreign(self, instance.item.attributes.text("link_name"), values, out)
            return
        if instance.kind not in ("foreign",) and self.depth < _DEEP and self.inlined(instance):
            self.write_inside(instance, values, out)
            return
        location = self.caller() if instance.tracked else None
        self.invoke("@" + self.symbol(instance), self.shape_of(instance), values, out, location)

    def call_address(self, code, type, values, out):
        shape = self.shape(type.args[:-1], type.args[-1], type.extra[1], type.extra[2])
        self.invoke(self.as_type(code, "ptr")[1], shape, values, out, None)

    def invoke(self, name, shape, values, out, location):
        result, parts = shape.arguments(self, values, out)
        if location is not None:
            parts.append(location)
        text = ", ".join([p[0] + " " + p[1] for p in parts])
        kind = shape.result
        if shape.variadic:
            kind += " (" + ", ".join(shape.inputs + ["..."]) + ")"
        given = self.call_text(shape.result, "call " + kind + " " + name + "(" + text + ")", shape.unwinds)
        shape.receive(self, given, result, out)

    def call_text(self, result, text, unwinds):
        """A call, with the marks for a panic that can come out of it (`pcc.backend.self_backend_unwind`)."""
        target = self.target if unwinds else TERMINATE
        landing = target is not None and target != TERMINATE
        if landing:
            self.landings += 1
        if target != TERMINATE:
            self.runtime("void", "llvm.pcc.unwind.site", ("i32", str(self.landings if landing else 0)))
        given = self.emit(text) if result == "void" else self.give(result, text)
        if landing:
            exception = self.runtime("ptr", "llvm.pcc.unwind.landing", ("i32", str(self.landings)))
            entered, after, held = self.label(), self.label(), self.held
            self.choose(self.give("i1", "icmp ne ptr " + exception[1] + ", null"), entered, after)
            self.start(entered)
            self.emit("store ptr " + exception[1] + ", ptr " + target.exception)
            self.jump(target.label())
            self.start(after)
            self.held = held
        return given

    def landing(self, unwind):
        """Where a panic goes from a block of the body with this `unwind`."""
        data = self.frame.data
        if unwind == TERMINATE:
            return TERMINATE
        if unwind is None or not self.matters(unwind):
            return data["target"]
        found = data["landings"].get(unwind)
        if found is None:
            if data["exception"] is None:
                data["exception"] = self.room("ptr")[1]
            found = data["landings"][unwind] = Landing(data["exception"], lambda: data["label"](unwind))
        return found

    def matters(self, number):
        """Whether the blocks for a panic from this one on do anything, now that the types are known."""
        known = self.frame.data["matters"]
        found = known.get(number)
        if found is None:
            known[number] = False
            block = self.frame.mir.blocks[number]
            end = block.end
            found = end[0] == "call" or any(s[1][1] for s in block.statements)  # An assignment behind a pointer.
            if end[0] == "drop":
                type = self.place_type(end[1])
                found = type.kind == "dyn" or self.instances.needs_drop(type)
            found = known[number] = found or any(map(self.matters, successors(end)))
        return found

    def resume(self):
        """The panic goes on."""
        data = self.frame.data
        target = data["target"]
        if target == TERMINATE:
            self.stop(True)
        else:
            exception = self.give("ptr", "load ptr, ptr " + data["exception"])
            if target is not None:
                self.emit("store ptr " + exception[1] + ", ptr " + target.exception)
                self.jump(target.label())
                return
            self.runtime("void", "llvm.pcc.unwind.site", ("i32", "0"))
            self.runtime("void", "_Unwind_Resume", exception)
        self.emit("unreachable")

    def catch(self, values, nowhere, out):
        """Call `values[0]` with `values[1]`. After a panic, `values[2]` gets it too, and the result is 1."""
        outside, exception = self.target, self.room("ptr")[1]
        entered, after = self.label(), self.label()
        self.target = Landing(exception, lambda: entered)
        self.call_address(values[0].parts[0], values[0].type, [values[1]], nowhere)
        self.target = outside
        scalar = self.scalar_of(out.type)
        self.store(out, Value(out.type, (self.integer(0, scalar),)))
        self.jump(after)
        self.start(entered)
        given = Value(values[1].type, (self.give("ptr", "load ptr, ptr " + exception),))
        self.call_address(values[2].parts[0], values[2].type, [values[1], given], nowhere)
        self.store(out, Value(out.type, (self.integer(1, scalar),)))
        self.jump(after)
        self.start(after)

    def flow_of(self, mir):
        """From how many places each block is reached, and the blocks to which only a panic leads."""
        found = mir.facts.get("flow")
        if found is None:
            blocks = mir.blocks
            ways, warm, work = [0] * len(blocks), {0}, [0]
            for block in blocks:
                for target in successors(block.end):
                    ways[target] += 1
                if block.unwind is not None and block.unwind != TERMINATE:
                    ways[block.unwind] += 2  # Never by going on from the block before it.
            while work:
                for target in successors(blocks[work.pop()].end):
                    if target not in warm:
                        warm.add(target)
                        work.append(target)
            found = mir.facts["flow"] = ways, frozenset(range(len(blocks))) - warm
        return found

    def inlined(self, instance):
        """Whether to write the function itself in place of a call."""
        item = instance.item
        if instance.kind == "intrinsic" or self.cold or instance.outside is not None:
            return False
        if item is not None and instance.kind == "fn":
            attributes = item.attributes
            if "rustc_std_internal_symbol" in attributes or "no_mangle" in attributes or "panic_handler" in attributes:
                return False
            if signature(item).abi not in ("Rust", "rust-call") or attributes.has("inline", "never") or "cold" in attributes:
                return False
        mir = self.instances.body(instance)
        cost = mir.facts.get("cost")
        if cost is None:
            cost, cold = 0, self.flow_of(mir)[1]
            for number, block in enumerate(mir.blocks):
                if number in cold:
                    continue
                cost += sum([s[2][0] not in ("use", "ref", "raw") for s in block.statements]) + 2 * (
                    block.end[0] in ("call", "drop", "switch"))
            mir.facts["cost"] = cost
        frame = self.frame
        while frame is not None:
            if frame.instance is instance:
                return False
            frame = frame.data.get("outside")
        limit = _INLINE
        if item is not None and instance.kind == "fn":
            if item.attributes.has("inline", "always"):
                return cost <= 60
            if "inline" not in item.attributes and not instance.args and item.crate is not self.outer_crate():
                limit = _FOREIGN
        if self.depth and len(self.lines) > self.limit or len(self.lines) > _LONG:
            limit = _FOREIGN
        return cost <= limit

    def outer_crate(self):
        """The crate of the function that is being written."""
        frame = self.frame
        while frame.data.get("outside") is not None:
            frame = frame.data["outside"]
        item = frame.instance.item
        return getattr(item, "crate", None)

    def write_inside(self, instance, values, out):
        """The body of a function in the middle of another one."""
        mir = self.instances.body(instance)
        outside, pos, target = self.frame, self.pos, self.target
        location = self.caller() if instance.tracked else None
        if not self.depth:
            self.limit = len(self.lines) + _ROOM
        self.depth += 1
        frame = self.enter(instance, mir, out if out.slots is None else None)
        frame.location, frame.data["outside"] = location, outside
        for number, one in enumerate(values):
            self.store(frame.places[number + 1], one)
        frame.data["after"] = after = self.label()
        frame.data["exits"] = 0
        self.execute()
        if frame.data["exits"] == 1 and self.lines[-1] == "  br label %" + after:
            self.lines.pop()  # The only way out goes on right here.
        else:
            self.start(after)
        self.pos = pos
        result = self.load(frame.places[0])
        self.frame, self.target = outside, target
        self.depth -= 1
        if out.slots is not None or result.parts is not None:
            self.store(out, result)

    def enter(self, instance, mir, out):
        frame = self.frame = Frame(instance, mir, instance.args)
        frame.data.update(target=self.target, landings={}, matters={}, exception=None)
        normal = self.layouts.normal
        frame.types = [normal(substitute(v.type, instance.args)) for v in mir.locals]
        frame.places = places = []
        homes, apart = mir.homes, []
        for number, type in enumerate(frame.types):
            layout = self.layout(type)
            if number == 0 and out is not None and out.address is not None and layout.form[0] in ("memory", "vector"):
                places.append(Place(type, out.address, None, out.align))
            elif number in homes and layout.sized and layout.size >= _SHARED and layout.align <= 16 and self.lies_in_memory(
                    number, layout):
                places.append(None)
                apart.append((-layout.size, number, layout))
            else:
                places.append(self.local_place(number, type) if layout.sized else None)
        # Locals that never have a value at the same time share their memory, the largest ones first.
        shared = []
        for size, number, layout in sorted(apart, key=lambda a: a[:2]):
            first, last = homes[number]
            for group in shared:
                if all(last < a or b < first for a, b in group[1]):
                    break
            else:
                group = [-size, [], [], 1]
                shared.append(group)
            group[1].append((first, last))
            group[2].append((number, layout.align))
            group[3] = max(group[3], layout.align)
        for size, _, locals, align in shared:
            address = self.new_memory(size, align)
            for number, own in locals:
                places[number] = Place(frame.types[number], address, None, own)
        return frame

    # Functions

    def function(self, instance, exported=False):
        """Write a whole function."""
        mir, shape = self.instances.body(instance), self.shape_of(instance)
        self.lines, self.entry, self.serial, self.depth = [], [], 0, 0
        self.held, self.written, self.wanted = {}, {}, set()
        self.used, self.spare = [], []
        self.pos = 0
        self.frame, self.landings, self.cold = None, 0, False
        self.target = None if shape.unwinds else TERMINATE
        body = self.label()
        self.start(body)
        out, values, location = shape.receive_arguments(self)
        self.result = out
        frame = self.enter(instance, mir, out)
        frame.location = location
        if len(values) != mir.parameters:
            raise RustError("internal error: %d parameters for `%r`" % (len(values), instance))
        for number, one in enumerate(values):
            if frame.places[number + 1] is None:
                frame.places[number + 1] = Place(one.type, one.address, one.meta, one.align)
            else:
                self.store(frame.places[number + 1], one)
        self.execute()
        lines, entry = self.lean()
        text = ["define " + ("" if exported else "internal ") + shape.result + " @" + self.names[instance] + "(" + ", ".join(
            t + " %a" + str(n) for n, t in enumerate(shape.inputs)) + ") {", "entry:", *entry,
            "  br label %" + body, *lines, "}"]
        self.unit.functions.append("\n".join(text))
        self.frame = None

    def execute(self):
        frame = self.frame
        blocks = frame.mir.blocks
        labels, waiting = {}, []
        ways, cold = self.flow_of(frame.mir)

        def label(number):
            found = labels.get(number)
            if found is None:
                found = labels[number] = self.label()
                waiting.append(number)
            return found
        frame.data["label"] = label
        following = None if ways[0] else 0  # The block that goes on without a jump.
        if following is None:
            self.jump(label(0))
        while following is not None or waiting:
            if following is not None:
                number, following = following, None
            else:
                number = waiting.pop()
                self.start(labels[number])
            block = blocks[number]
            self.cold = number in cold
            count = len(self.used)
            for statement in block.statements:
                self.statement(statement)
                self.release(count)
            end = block.end
            kind = end[0]
            if kind == "goto":
                if ways[end[1]] == 1:
                    following = end[1]
                else:
                    self.jump(label(end[1]))
            elif kind == "switch":
                self.switch(self.operand(end[1]), end[2], end[3], label)
            elif kind == "call":
                self.target = self.landing(block.unwind)
                self.call(end[1], end[2], end[3], end[5])
                if end[4] is None:
                    self.emit("unreachable")
                elif ways[end[4]] == 1:
                    following = end[4]
                else:
                    self.jump(label(end[4]))
            elif kind == "drop":
                self.target = self.landing(block.unwind)
                self.drop(end[1])
                if ways[end[2]] == 1:
                    following = end[2]
                else:
                    self.jump(label(end[2]))
            elif kind == "return":
                after = frame.data.get("after")
                if after is not None:
                    frame.data["exits"] += 1
                    self.jump(after)
                else:
                    self.shape_of(frame.instance).leave(self, self.load(frame.places[0]))
            elif kind == "resume":
                self.resume()
            else:
                self.emit("unreachable")
            self.release(count)
        self.cold = False

    def switch(self, value, cases, otherwise, label):
        part = value.parts[0]
        if part[0] == "i1":
            targets = dict(cases)
            self.choose(part, label(targets.get(1, otherwise)), label(targets.get(0, otherwise)))
            return
        if part[0] in ("ptr",):
            part = self.as_type(part, "i64")
        scalar = Scalar("int", int(part[0][1:]))
        mask = (1 << scalar.bits) - 1
        if len(cases) == 1:
            same = self.compare("==", part, self.integer(cases[0][0] & mask, scalar), scalar)
            self.choose(same, label(cases[0][1]), label(otherwise))
            return
        self.emit("switch " + part[0] + " " + part[1] + ", label %" + label(otherwise) + " [ " + " ".join(
            part[0] + " " + self.integer(n & mask, scalar)[1] + ", label %" + label(b) for n, b in cases) + " ]")

    def assembly(self, out, spec, values):
        from .assembly import emit
        emit(self, out, spec, values)

    def drop_object(self, place):
        code = self.table_entry(place.meta, 0, Scalar("pointer", 64))
        inside, after = self.label(), self.label()
        self.choose(self.give("i1", "icmp ne ptr " + code[1] + ", null"), inside, after)
        self.start(inside)
        self.call_text("void", "call void " + code[1] + "(ptr " + place.address[1] + ")", True)
        self.jump(after)
        self.start(after)

    # The program

    def c_main(self, item):
        """The C function `main` for the function `main` of a program."""
        start = self.program.lang["start"]
        output = self.layouts.normal(signature(item).output)
        started = self.symbol(self.instances.resolve(start, (output,)))
        self.unit.functions.append(
            "define i32 @main(i32 %count, ptr %arguments) {\nentry:\n  %wide = sext i32 %count to i64\n"
            "  %code = call i64 @" + started + "(ptr @" + self.symbol(self.instances.untracked(
                self.instances.resolve(item, ()))) + ", i64 %wide, ptr %arguments, i8 0)\n"
            "  %short = trunc i64 %code to i32\n  ret i32 %short\n}")

    def program_text(self, roots):
        """Everything that the roots reach, as one module."""
        self.compile(roots)
        return self.unit.text()

    def compile(self, roots):
        """Write all functions that the roots reach."""
        for item in roots:
            if item.name == "main" and item.path() == item.crate.name + "::main" and "no_mangle" not in item.attributes:
                self.c_main(item)
            else:
                self.symbol(self.instances.resolve(item, ()))
        while self.waiting:
            self.function(*self.waiting.pop())
        for name in list(self.unit.declared):
            if name in self.done:
                del self.unit.declared[name]


class Shape:
    """How the arguments and the result of a Rust function travel. `unwinds`: whether a panic can leave it."""
    variadic, unwinds = False, True

    def __init__(self, emitter, inputs, output, tracked):
        self.types, self.output, self.tracked = tuple(inputs), output, tracked
        form = emitter.layout(output).form
        if form[0] == "pair" and 128 in (form[1].bits, form[2].bits):
            form = MEMORY  # Two of them do not fit into the registers for a result.
        self.form = form
        self.inputs = []
        if form[0] == "none":
            self.result = "void"
        elif form[0] == "scalar":
            self.result = register(form[1])
        elif form[0] == "pair":
            self.result = "{ " + register(form[1]) + ", " + register(form[2]) + " }"
        else:
            self.result = "void"
            self.inputs.append("ptr")
        for type in self.types:
            layout = emitter.layout(type)
            if not layout.sized:
                self.inputs += ["ptr", "ptr" if emitter.layouts.metadata(type) == "table" else "i64"]
            elif layout.form[0] in ("scalar", "pair"):
                self.inputs += map(register, layout.form[1:])
            elif layout.form[0] != "none":
                self.inputs.append("ptr")
        if tracked:
            self.inputs.append("ptr")

    def in_memory(self):
        return self.form[0] not in ("none", "scalar", "pair")

    def arguments(self, emitter, values, out):
        """The place that gets the result, and the operands of the call."""
        parts = []
        result = out
        if self.in_memory():
            if out.address is None:
                layout = emitter.layout(self.output)
                result = Place(self.output, emitter.new_memory(layout.size, layout.align), None, layout.align)
            parts.append(result.address)
        if len(values) != len(self.types):
            raise RustError("internal error: %d arguments for %d parameters" % (len(values), len(self.types)), emitter.pos)
        for type, value in zip(self.types, values):
            layout = emitter.layout(type)
            if not layout.sized:
                parts += [value.address, value.meta]
            elif layout.form[0] in ("scalar", "pair"):
                parts += [emitter.as_type(p, register(s)) for p, s in zip(value.parts, layout.form[1:])]
            elif layout.form[0] != "none":
                parts.append(emitter.in_memory(value).address)
        return result, parts

    def receive(self, emitter, given, result, out):
        """Store what a call gave."""
        if self.in_memory():
            if result is not out:
                emitter.store(out, emitter.load(result))
            return
        if self.form[0] == "scalar":
            parts = given,
        elif self.form[0] == "pair":
            parts = tuple([emitter.give(register(s), "extractvalue " + self.result + " " + given[1] + ", " + str(n))
                           for n, s in enumerate(self.form[1:])])
        else:
            return
        emitter.store(out, Value(self.output, parts))

    def receive_arguments(self, emitter):
        """The place for the result, the values of the parameters and the location of the call."""
        given = [(t, "%a" + str(n)) for n, t in enumerate(self.inputs)]
        out = None
        if self.in_memory():
            out = Place(self.output, given.pop(0), None, emitter.layout(self.output).align)
        location = given.pop() if self.tracked else None
        values = []
        for type in self.types:
            layout = emitter.layout(type)
            if not layout.sized:
                values.append(Value(type, None, given.pop(0), given.pop(0), layout.align))
            elif layout.form[0] in ("scalar", "pair"):
                values.append(Value(type, tuple([given.pop(0) for _ in layout.form[1:]])))
            elif layout.form[0] == "none":
                values.append(Value(type, ()))
            else:
                values.append(Value(type, None, given.pop(0), None, layout.align))
        return out, values, location

    def leave(self, emitter, value):
        if self.form[0] == "scalar":
            part = emitter.as_type(value.parts[0], self.result)
            emitter.emit("ret " + self.result + " " + part[1])
        elif self.form[0] == "pair":
            whole = "undef"
            for number, part in enumerate(value.parts):
                part = emitter.as_type(part, register(self.form[1 + number]))
                whole = emitter.give(self.result, "insertvalue " + self.result + " " + whole + ", " + part[0] + " " + part[1]
                                     + ", " + str(number))[1]
            emitter.emit("ret " + self.result + " " + whole)
        else:
            if self.in_memory() and value.parts is not None:
                emitter.store(emitter.result, value)
            emitter.emit("ret void")
