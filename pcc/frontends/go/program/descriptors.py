"""What a program knows about its types while it runs: type descriptors with the layout of `internal/abi`, the tables of
methods for interfaces, and the adapters with which `reflect` calls functions.

A name is an offset into one array of bytes. A type and the code of a method are numbers of a table, from 1 on.
"""
from __future__ import annotations

import zlib

from . import lookup
from . import types as t
from .emission import Image, Writer, at_offset, byte_text
from .tokens import exported
from .values import direct, mangled, plain_memory, scalars, shape

_KINDS = {name: number for number, name in enumerate(
    """invalid bool int int8 int16 int32 int64 uint uint8 uint16 uint32 uint64 uintptr float32 float64 complex64
    complex128 array chan func interface map pointer slice string struct unsafe.Pointer""".split())}
_UNCOMMON, _NAMED, _PLAIN, _ON_DEMAND, _DIRECT = 1, 4, 8, 16, 32
_HEAD = 48
_SIZES = {t.Array: 72, t.Chan: 64, t.Function: 56, t.Interface: 80, t.Map: 136, t.Pointer: 56, t.SliceType: 56,
          t.Struct: 80}
_MASK = 2048  # Bytes of the longest bit mask that is written out.
_SLOTS = 8
_INDIRECT = 128  # Keys and elements above this size are behind a pointer in a map.

_EQUAL = {"string": "strequal", "float32": "f32equal", "float64": "f64equal", "complex64": "c64equal",
          "complex128": "c128equal"}
_HASH = {"string": "strhash", "float32": "f32hash", "float64": "f64hash", "complex64": "c64hash",
         "complex128": "c128hash"}
FUNCTIONS = tuple(_EQUAL.values()) + tuple(_HASH.values()) + tuple(
    name + str(bits) for name in ("memequal", "memhash") for bits in (8, 16, 32, 64, 128)) + (
    "interequal", "nilinterequal", "interhash", "nilinterhash", "equaltype", "hashtype")


def group_type(type):
    """The type of eight slots of a map, and of one of them."""
    key, element = (t.pointer(one) if t.size(one) > _INDIRECT else one for one in (type.key, type.element))
    slot = t.struct([t.Field("key", key, False, b"", None), t.Field("elem", element, False, b"", None)])
    return t.struct([t.Field("ctrl", t.UINT64, False, b"", None),
                     t.Field("slots", t.array(_SLOTS, slot), False, b"", None)]), slot


def children(type):
    """The types that the descriptor of a type names."""
    under = type.underlying
    found = []
    if isinstance(under, (t.Pointer, t.SliceType, t.Chan)):
        found.append(under.element)
    elif isinstance(under, t.Array):
        found += [under.element, t.slice_of(under.element)]
    elif isinstance(under, t.Map):
        found += [under.key, under.element, group_type(under)[0]]
    elif isinstance(under, t.Function):
        found += under.parameters + under.results
    elif isinstance(under, t.Struct):
        found += [field.type for field in under.fields]
    elif isinstance(under, t.Interface):
        found += [signature for _, _, signature in under.methods]
    if type.named:
        found.append(t.pointer(type))
        if isinstance(under, t.Interface):
            found.append(under)
    return found


def pointers(type):
    """A number whose bit n says whether word n of a value has a pointer."""
    size, _, offsets, inside = t.layout(type)
    under = type.underlying
    if not inside:
        return 0
    if isinstance(under, t.Interface):
        return 3
    if isinstance(under, t.Array):
        one, words, found = pointers(under.element), t.size(under.element) // 8, 0
        for index in range(under.length):
            found |= one << index * words
        return found
    if isinstance(under, t.Struct):
        found = 0
        for field, offset in zip(under.fields, offsets):
            found |= pointers(field.type) << offset // 8
        return found
    return 1


def method_code(type, name, package):
    """What a table of methods calls: ("function", instance) or ("wrapper", type, name, package)."""
    if not direct(type):
        type = t.pointer(type)
    found = lookup.lookup(type, name, package)
    if found.method is not None and not found.path:
        instance = found.method.instance(found.owner.arguments)
        if instance.receiver is type and scalars(type) is not None:
            return "function", instance
    return "wrapper", type, name, package


def wrapper_name(type, name, package):
    return "method." + mangled(t.symbol(type)) + "." + name + (
        "" if package is None else "$" + mangled(package.path))


class Tables:
    """Gives names, types and code their numbers, and writes the objects."""

    def __init__(self, program):
        self.program = program
        self.names, self.blob = {}, bytearray(b"\0")
        self.types, self.code = {}, {}

    def name(self, text, tag=b"", embedded=False, package=None, public=None):
        """The offset of an encoded name."""
        if public is None:
            public = exported(text)
        data = text.encode("utf-8", "surrogateescape")
        bits = bool(public) | (2 if tag else 0) | (4 if package else 0) | (8 if embedded else 0)
        key = bits, data, tag, package
        found = self.names.get(key)
        if found is None:
            path = self.name(package, public=False) if package else 0
            found = self.names[key] = len(self.blob)
            self.blob += bytes([bits]) + _number(len(data)) + data
            if tag:
                self.blob += _number(len(tag)) + tag
            if package:
                self.blob += path.to_bytes(4, "little")
        return found

    def add(self, types):
        for type in types:
            self.types.setdefault(type, len(self.types) + 1)

    def code_number(self, text):
        return self.code.setdefault(text, len(self.code) + 1)

    def descriptor(self, module, type, kept):
        """Define the descriptor of a type. `kept` has the methods that something can call: (name, package) -> codes for
        an interface and for a call with the receiver."""
        under = type.underlying
        size, align, _, inside = t.layout(type)
        base = _HEAD if under.basic else _SIZES[type.underlying.__class__]
        methods = () if isinstance(under, t.Interface) else lookup.method_set(type)
        flags = (_NAMED if type.named or type.basic else 0) | (_DIRECT if direct(type) else 0) | (
            _PLAIN if size and plain_memory(type) else 0)
        after = []
        if isinstance(under, t.Function):
            after = [self.pointer(module, one) for one in under.parameters + under.results] + (
                adapters(module, under) if "reflect" in self.program.packages else ["null"] * 3)
        uncommon = type.named or bool(methods)
        place = base + (16 if uncommon else 0)
        image = Image(place + 8 * len(after) + 16 * len(methods))
        data = image.data

        def put(at, value, width=8):
            data[at:at + width] = (value & (1 << 8 * width) - 1).to_bytes(width, "little")

        put(0, size)
        put(8, inside)
        put(16, zlib.crc32(t.symbol(type).encode("utf-8", "surrogateescape")), 4)
        data[21] = data[22] = align
        data[23] = _KINDS[_kind(under)]
        if t.comparable(type):
            image.pointers[24] = self.behaviour(module, type, _EQUAL, "memequal", "interequal", "equaltype")
        if inside:
            if inside // 64 > _MASK:
                flags |= _ON_DEMAND
                name = module.unique("mask")
                module.define(name, "internal global i64 0, align 8")
                image.pointers[32] = "@" + name
            else:
                mask = pointers(type)
                mask = mask.to_bytes((inside // 8 + 7) // 8, "little")
                image.pointers[32] = module.string(mask + b"\0")[1]
        data[20] = flags | (_UNCOMMON if uncommon else 0)
        own = type.declaration.name if type.named else type.element.declaration.name if (
            isinstance(type, t.Pointer) and type.element.named) else ""
        put(40, self.name(t.describe(type), public=exported(own) if own else False), 4)
        put(44, self.types.get(t.pointer(type), 0), 4)
        self.rest(module, type, image, put)
        if uncommon:
            path = type.package.symbol if type.named and type.package is not None else ""
            if type.named and type.package is not None and type.package.symbol == "main":
                path = "main"
            put(base, self.name(path, public=False) if path else 0, 4)
            put(base + 4, len(methods), 2)
            put(base + 6, sum(package is None for _, package, _ in methods), 2)
            put(base + 8, 16 + 8 * len(after), 4)
            if isinstance(under, t.Interface):
                put(base + 12, self.types.get(under, 0), 4)  # For `plaininterface` of the runtime.
        for number, text in enumerate(after):
            image.pointers[place + 8 * number] = text
        at = place + 8 * len(after)
        for name, package, found in methods:
            codes = kept.get((name, package))
            put(at, self.name(name, package=None if package is None else package.symbol), 4)
            if codes is None:
                put(at + 4, -1, 4)
                put(at + 8, -1, 4)
                put(at + 12, -1, 4)
            else:
                put(at + 4, self.types[lookup.signature(found)], 4)
                put(at + 8, self.code_number(codes[0]), 4)
                put(at + 12, self.code_number(codes[1]) if codes[1] else -1, 4)
            at += 16
        module.define("type." + mangled(t.symbol(type)), "global " + image.text() + ", align 8")

    def pointer(self, module, type):
        return module.external("type." + mangled(t.symbol(type)))

    def name_pointer(self, module, offset):
        return at_offset(module.external("names.go"), offset)

    def behaviour(self, module, type, basic, memory, interface, other):
        """The value of type `func` that compares or hashes values of a type."""
        under = type.underlying
        name = None
        if under.basic and under.name in basic:
            name = basic[under.name]
        elif isinstance(under, t.Interface):
            name = interface if under.methods else "nil" + interface
        elif plain_memory(type) and t.size(type) in (1, 2, 4, 8, 16):
            name = memory + str(8 * t.size(type))
        code = module.external(mangled("runtime." + (name or other)))
        if name is not None:
            return module.constant(("function", name), lambda: "ptr " + code + ", align 8")[1]
        target = self.pointer(module, type)
        return module.constant((other, type), lambda: "{ ptr, ptr } { ptr " + code + ", ptr " + target
                               + " }, align 8")[1]

    def rest(self, module, type, image, put):
        """What follows the part that all types have."""
        under, at = type.underlying, _HEAD
        if isinstance(under, (t.Pointer, t.SliceType, t.Chan)):
            image.pointers[at] = self.pointer(module, under.element)
            if isinstance(under, t.Chan):
                put(at + 8, {"receive": 1, "send": 2, "both": 3}[under.direction])
        elif isinstance(under, t.Array):
            image.pointers[at] = self.pointer(module, under.element)
            image.pointers[at + 8] = self.pointer(module, t.slice_of(under.element))
            put(at + 16, under.length)
        elif isinstance(under, t.Function):
            put(at, len(under.parameters), 2)
            put(at + 2, len(under.results) | (1 << 15 if under.variadic else 0), 2)
        elif isinstance(under, t.Struct):
            offsets = t.layout(under)[2]
            outside = next((f.package for f in under.fields if not exported(f.name) and f.package), None)
            if outside is not None:
                image.pointers[at] = self.name_pointer(module, self.name(outside.symbol, public=False))
            fields = Image(24 * len(under.fields))
            for number, field in enumerate(under.fields):
                name = self.name(field.name, field.tag, field.embedded)
                fields.pointers[24 * number] = self.name_pointer(module, name)
                fields.pointers[24 * number + 8] = self.pointer(module, field.type)
                fields.data[24 * number + 16:24 * number + 24] = offsets[number].to_bytes(8, "little")
            self.list(module, image, put, at + 8, fields, len(under.fields))
        elif isinstance(under, t.Interface):
            outside = next((package for _, package, _ in under.methods if package is not None), None)
            if outside is None and type.named:
                outside = type.package
            if outside is not None:
                image.pointers[at] = self.name_pointer(module, self.name(outside.symbol, public=False))
            rows = Image(8 * len(under.methods))
            for number, (name, package, signature) in enumerate(under.methods):
                name = self.name(name, package=None if package is None else package.symbol)
                rows.data[8 * number:8 * number + 8] = name.to_bytes(4, "little") + self.types[signature].to_bytes(
                    4, "little")
            self.list(module, image, put, at + 8, rows, len(under.methods))
        elif isinstance(under, t.Map):
            group, slot = group_type(under)
            slots, (_, _, (_, second), _) = t.layout(group)[2][1], t.layout(slot)
            image.pointers[at] = self.pointer(module, under.key)
            image.pointers[at + 8] = self.pointer(module, under.element)
            image.pointers[at + 16] = self.pointer(module, group)
            image.pointers[at + 24] = self.behaviour(module, under.key, _HASH, "memhash", "interhash", "hashtype")
            for number, value in enumerate((t.size(group), slots, t.size(slot), slots + second, t.size(slot),
                                            second)):
                put(at + 32 + 8 * number, value)
            put(at + 80, _replaced(under.key) | _can_panic(under.key) << 1 | (t.size(under.key) > _INDIRECT) << 2
                | (t.size(under.element) > _INDIRECT) << 3, 4)

    @staticmethod
    def list(module, image, put, at, rows, count):
        if count:
            name = module.unique("rows")
            module.define(name, "internal constant " + rows.text() + ", align 8")
            image.pointers[at] = "@" + name
        put(at + 8, count)
        put(at + 16, count)

    def table(self, module, type, interface, codes):
        """Define the table of methods of a type for an interface."""
        image = Image(24 + 8 * max(len(codes), 1))
        image.pointers[0] = self.pointer(module, interface)
        image.pointers[8] = self.pointer(module, type)
        image.data[16:20] = zlib.crc32(t.symbol(type).encode("utf-8", "surrogateescape")).to_bytes(4, "little")
        for number, code in enumerate(codes):
            image.pointers[24 + 8 * number] = module.external(code)
        module.define("itab." + mangled(t.symbol(type)) + "$" + mangled(t.symbol(interface)),
                      "constant " + image.text() + ", align 8")

    def lists(self, module, tables):
        """The objects that the runtime finds all others with."""
        module.define("names.go", "constant " + byte_text(self.blob) + ", align 1")
        self.numbers(module, "types.go", [self.pointer(module, type) for type in self.types])
        self.numbers(module, "code.go", [module.external(one) for one in self.code])
        unnamed = sorted((t.describe(type).encode("utf-8", "surrogateescape"), n, type) for n, type in enumerate(
            self.types) if not type.named and not type.basic)
        self.numbers(module, "links.go", [self.pointer(module, type) for _, _, type in unnamed])
        self.numbers(module, "tables.go", [module.external(one) for one in tables])

    @staticmethod
    def numbers(module, name, texts):
        """A list with its length before it. Code and types have numbers from 1 on, which is their place in it."""
        module.define(name, "constant { i64, [%d x ptr] } { i64 %d, [%d x ptr] [%s] }, align 8" % (
            len(texts), len(texts), len(texts), ", ".join("ptr " + one for one in texts)) if texts else
            "constant i64 0, align 8")


def _number(value):
    found = bytearray()
    while value > 127:
        found.append(value & 127 | 128)
        value >>= 7
    found.append(value)
    return bytes(found)


def _kind(under):
    if under.basic:
        return under.name
    return {t.Array: "array", t.Chan: "chan", t.Function: "func", t.Interface: "interface", t.Map: "map",
            t.Pointer: "pointer", t.SliceType: "slice", t.Struct: "struct"}[under.__class__]


def _replaced(type):
    """Whether equal keys can have different memory, so that an assignment writes the key again."""
    under = type.underlying
    if isinstance(under, t.Struct):
        return any(_replaced(field.type) for field in under.fields)
    if isinstance(under, t.Array):
        return _replaced(under.element)
    return isinstance(under, t.Interface) or under.basic and under.group in ("string", "float", "complex")


def _can_panic(type):
    under = type.underlying
    if isinstance(under, t.Struct):
        return any(_can_panic(field.type) for field in under.fields)
    if isinstance(under, t.Array):
        return _can_panic(under.element)
    return isinstance(under, t.Interface)


# Calls by `reflect`

def adapters(module, type):
    """The texts of three functions for a function type: one that calls with arguments in memory, one that also gives a
    receiver, and one that is called like the type says and puts its arguments into memory."""
    given, results = [tuple(scalars(one) or "m") for one in type.parameters], [
        (scalars(one) or ("m", t.layout(one)[:2])) for one in type.results]
    key = repr((given, results))
    name = "call.%08x%08x" % (zlib.crc32(key.encode()), zlib.adler32(key.encode()))
    if name not in module.defined:
        module.defined.add(name)
        for end, receiver in (("", False), (".method", True)):
            writer = Writer(module)
            _call(writer, type, receiver)
            writer.finish(name + end, shape((t.POINTER,) * 3, ()), internal=True)
        writer = Writer(module)
        _stub(writer, type)
        writer.finish(name + ".stub", shape(type.parameters, type.results), context=True, internal=True)
    return ["@" + name, "@" + name + ".method", "@" + name + ".stub"]


def _call(writer, type, receiver):
    """`adapter(code, context, memory)`: `memory` has the addresses of the arguments, then those of the results. With a
    receiver, `context` is the word of data of an interface."""
    memory = "ptr", "%a2"
    places = [writer.read_part(writer.add(memory, 8 * n), "ptr") for n in range(
        len(type.parameters) + len(type.results))]
    values = [writer.read(place, one) for place, one in zip(places, type.parameters)]
    wanted = shape(((t.POINTER,) if receiver else ()) + type.parameters, type.results)
    if receiver:
        values.insert(0, [("ptr", "%a1")])
    found = writer.call("%a0", wanted, values, None if receiver else ("ptr", "%a1"))
    for place, one, value in zip(places[len(type.parameters):], type.results, found):
        writer.write(place, one, value)
    writer.emit("ret void")
    writer.live = False


def _stub(writer, type):
    """The code of a function that `reflect` made. What it is made of follows the code in the closure."""
    wanted = shape(type.parameters, type.results)
    values, out, _ = writer.receive(wanted)
    memory = writer.own_memory(8 * (len(values) + len(type.results)) or 8)
    for number, (one, value) in enumerate(zip(type.parameters, values)):
        if scalars(one) is None:
            place = value[0]
        else:
            place = writer.own_memory(max(t.size(one), 1))
            writer.write(place, one, value)
        writer.write_part(writer.add(memory, 8 * number), place)
    results = []
    for number, one in enumerate(type.results):
        place = writer.own_memory(max(t.size(one), 1))
        writer.clear(place, (t.size(one) + 7) // 8 * 8)
        writer.write_part(writer.add(memory, 8 * (len(values) + number)), place)
        results.append(place)
    writer.emit("call void " + writer.module.external(mangled("reflect.calledstub")) + "(ptr %context, ptr "
                + memory[1] + ")")
    writer.give_back(wanted, [writer.read(place, one) for place, one in zip(results, type.results)], out)


# Calls for function types that the program makes while it runs (`reflect.FuncOf`). Go code puts the arguments where
# the machine's rules want them; these functions only move a block of memory to registers and back. The block: eight
# whole numbers, eight floating-point numbers, six words of results, then what goes to the stack.

_LAST = 48  # Words on the stack before the address of the closure, at most.
_STACKS = 0, 16, 128  # Words that a call can put on the stack.
_ANSWERS = (("i64",) * 2, ("double",) * 4, ("i32",) * 5, ("i64",) * 3, ("i64",) * 4, ("i64",) * 5, ("i64",) * 6)


def _place(lines, name, offset, base="%block"):
    lines.append("  %s = getelementptr i8, ptr %s, i64 %d" % (name, base, offset))


def _answer(parts):
    return "{ " + ", ".join(parts) + " }"


def any_calls(writer):
    """A table of functions `(code, block)`: for results in registers of each kind and for results in memory, each for
    some numbers of words on the stack."""
    module, rows = writer.module, []
    for kind, answer in enumerate((*_ANSWERS[:2], _ANSWERS[-1])):
        for words in _STACKS:
            name, lines, given = "call.any.%d.%d" % (kind, words), [], []
            for at in range(16 + words):
                type = "double" if 8 <= at < 16 else "i64"
                _place(lines, "%%p%d" % at, 8 * (at if at < 16 else at + 6))
                lines.append("  %%v%d = load %s, ptr %%p%d" % (at, type, at))
                given.append("%s %%v%d" % (type, at))
            lines.append("  %%r = call %s %%code(%s)" % (_answer(answer), ", ".join(given)))
            for at, type in enumerate(answer):
                _place(lines, "%%q%d" % at, 128 + 8 * at)
                lines.append("  %%r%d = extractvalue %s %%r, %d" % (at, _answer(answer), at))
                lines.append("  store %s %%r%d, ptr %%q%d" % (type, at, at))
            module.functions.append("\n".join([
                "define internal void @" + name + "(ptr %code, ptr %block) {", "entry:", *lines, "  ret void", "}"]))
            rows.append("ptr @" + name)
    return module.constant("call.any", lambda: "[%d x ptr] [%s], align 8" % (len(rows), ", ".join(rows)))


def any_stubs(writer):
    """A table of functions that give their arguments to `reflect.calledany`: for each way of results, one for each
    place where the address of the closure can be, because it comes after all arguments."""
    module, rows = writer.module, []
    called = writer.module_code(writer.program.packages["reflect"].names["calledany"].instance())
    module.declared.setdefault("llvm.frameaddress.p0", "declare ptr @llvm.frameaddress.p0(i32)")
    inputs = ["i64 %%v%d" % at for at in range(8)] + ["double %%v%d" % at for at in range(8, 16)]
    for kind, answer in enumerate(_ANSWERS):
        for place in range(8 + _LAST):
            name = "stub.any.%d.%d" % (kind, place)
            lines = ["  %block = alloca [22 x i64], align 8", "  %frame = call ptr @llvm.frameaddress.p0(i32 0)"]
            _place(lines, "%stack", 16, "%frame")
            for at in range(16):
                _place(lines, "%%p%d" % at, 8 * at)
                lines.append("  store %s %%v%d, ptr %%p%d" % ("i64" if at < 8 else "double", at, at))
            if place < 8:
                lines.append("  %%context = inttoptr i64 %%v%d to ptr" % place)
            else:
                _place(lines, "%place", 8 * (place - 8), "%stack")
                lines.append("  %context = load ptr, ptr %place")
            lines.append("  call void " + called + "(ptr %context, ptr %block, ptr %stack)")
            made, offset = "undef", 128
            for at, type in enumerate(answer):
                _place(lines, "%%q%d" % at, offset)
                lines.append("  %%r%d = load %s, ptr %%q%d" % (at, type, at))
                lines.append("  %%m%d = insertvalue %s %s, %s %%r%d, %d" % (at, _answer(answer), made, type, at, at))
                made, offset = "%%m%d" % at, offset + (4 if type == "i32" else 8)
            module.functions.append("\n".join([
                "define internal " + _answer(answer) + " @" + name + "(" + ", ".join(inputs) + ") {", "entry:", *lines,
                "  ret " + _answer(answer) + " " + made, "}"]))
            rows.append("ptr @" + name)
    return module.constant("stub.any", lambda: "[%d x ptr] [%s], align 8" % (len(rows), ", ".join(rows)))
