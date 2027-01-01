"""Calls between Rust and C: which registers a value travels in (the C ABI of the target)."""
from __future__ import annotations

from .codegen import Shape, bits_type, register
from .layout import Scalar
from .machine import Place, Value
from .tokens import Unsupported
from .types import describe


def _pieces(emitter, type, offset, found):
    """The scalars that lie in a type, as (offset, scalar). It is false if fields share memory."""
    layout = emitter.layout(type)
    if not layout.size:
        return True
    form = layout.form
    if form[0] == "vector":
        found.append((offset, form))
        return True
    if type.kind == "array":
        inner = emitter.layout(type.args[0])
        return all([_pieces(emitter, type.args[0], offset + n * inner.size, found) for n in range(type.args[1].item)])
    if type.kind == "tuple" or type.kind == "closure" or type.kind == "adt" and type.item.kind == "struct":
        types = emitter.layouts.field_types(type)
        return all([_pieces(emitter, t, offset + layout.offsets[n], found) for n, t in enumerate(types)])
    if form[0] == "scalar" and not (type.kind == "adt" and type.item.kind == "union"):
        found.append((offset, form[1]))
        return True
    if form[0] == "pair" and type.kind != "adt":
        found.append((offset, form[1]))
        found.append((offset + max(form[1].size, form[2].size), form[2]))
        return True
    return False


class ForeignShape(Shape):
    """Each parameter is one of ("none",), ("direct", scalar), ("words", types, size) or ("address",)."""

    def __init__(self, emitter, inputs, output, variadic):
        self.types, self.output, self.tracked, self.variadic = tuple(inputs), output, False, variadic
        self.arm = not emitter.triple.startswith("x86_64")
        self.inputs = []
        self.ways = [self.way(emitter, t, False) for t in self.types]
        self.back = self.way(emitter, output, True)
        self.form = emitter.layout(output).form
        kind = self.back[0]
        self.result = "void"
        if kind == "address":
            self.inputs.append("ptr")
        elif kind == "direct":
            self.result = register(self.back[1])
        elif kind == "words":
            self.result = self.back[1][0] if len(self.back[1]) == 1 else "{ " + ", ".join(self.back[1]) + " }"
        for way in self.ways:
            if way[0] == "direct":
                self.inputs.append(register(way[1]))
            elif way[0] == "words":
                self.inputs += way[1]
            elif way[0] == "address":
                self.inputs.append("ptr")

    def way(self, emitter, type, result):
        layout = emitter.layout(type)
        if not layout.sized:
            raise Unsupported("`" + describe(type) + "` as an argument of a foreign function", emitter.pos)
        if not layout.size:
            return ("none",)
        plain = type.kind not in ("adt", "tuple", "array", "closure") or (
            layout.form[0] == "scalar" and type.kind == "adt" and type.item.kind == "enum")
        found = []
        whole = _pieces(emitter, type, 0, found)
        if layout.form[0] == "scalar" and (plain or whole and len(found) == 1 and found[0][1].__class__ is Scalar):
            return "direct", layout.form[1]
        if layout.form[0] == "vector" or any(p[1].__class__ is tuple for p in found):
            raise Unsupported("a vector in a call of a foreign function", emitter.pos)
        size = layout.size
        if self.arm:
            if whole and 1 <= len(found) <= 4 and len({(p[1].kind, p[1].bits) for p in found}) == 1 and found[0][1].kind == "float":
                return "words", [bits_type(found[0][1])] * len(found), size
            if size > 16:
                return ("address",)
            return "words", ["i64"] * ((size + 7) // 8), size
        if size > 16:
            raise Unsupported("a value in memory in a call of a foreign function on x86-64", emitter.pos)
        words = []
        for start in range(0, size, 8):
            inside = [p for p in found if start <= p[0] < start + 8]
            if whole and inside and all(p[1].kind == "float" for p in inside):
                words.append("double" if size - start > 4 else "float")
            else:
                words.append("i64")
        return "words", words, size

    def arguments(self, emitter, values, out):
        parts, result = [], out
        if self.back[0] == "address" or self.back[0] == "words":
            layout = emitter.layout(self.output)
            if self.back[0] == "address" and out.address is not None:
                parts.append(out.address)
            elif self.back[0] == "address":
                result = Place(self.output, emitter.new_memory(layout.size, layout.align), None, layout.align)
                parts.append(result.address)
        for way, value in zip(self.ways, values):
            if way[0] == "direct":
                parts.append(emitter.as_type(value.parts[0], register(way[1])))
            elif way[0] == "words":
                parts += self.words(emitter, way, value)
            elif way[0] == "address":  # The callee owns the memory, so it gets a copy.
                layout = emitter.layout(value.type)
                copy = Place(value.type, emitter.new_memory(layout.size, layout.align), None, layout.align)
                emitter.store(copy, value)
                parts.append(copy.address)
        for value in values[len(self.ways):]:
            parts.append(self.promoted(emitter, value))
        return result, parts

    def promoted(self, emitter, value):
        """An argument without a parameter (C11 6.5.2.2p7)."""
        if value.parts is None or len(value.parts) != 1:
            raise Unsupported("`" + describe(value.type) + "` as a variable argument", emitter.pos)
        return value.parts[0]

    def words(self, emitter, way, value):
        """The registers for a value: its bytes, as if it were in memory."""
        types, size = way[1], way[2]
        place = emitter.in_memory(value)
        whole = sum(_SIZES[t] for t in types)
        address = place.address
        if whole > size:
            address = emitter.new_memory(whole, 8)
            emitter.move_memory(address, place.address, size, place.align)
        parts, offset = [], 0
        for type in types:
            at = emitter.add(address, offset)
            parts.append(emitter.give(type, "load " + type + ", ptr " + at[1] + ", align " + str(min(place.align, _SIZES[type]) if whole == size else _SIZES[type])))
            offset += _SIZES[type]
        return parts

    def from_words(self, emitter, way, parts, type):
        """The value of a type whose bytes came in registers."""
        layout = emitter.layout(type)
        whole = sum(_SIZES[t] for t in way[1])
        address, offset = emitter.new_memory(max(whole, layout.size), max(8, layout.align)), 0
        for one, part in zip(way[1], parts):
            emitter.emit("store " + one + " " + part[1] + ", ptr " + emitter.add(address, offset)[1] + ", align " + str(_SIZES[one]))
            offset += _SIZES[one]
        return emitter.load(Place(type, address, None, layout.align))

    def receive(self, emitter, given, result, out):
        kind = self.back[0]
        if kind == "direct":
            emitter.store(out, Value(self.output, (given,)))
        elif kind == "address":
            if result is not out:
                emitter.store(out, emitter.load(result))
        elif kind == "words":
            types = self.back[1]
            parts = [given] if len(types) == 1 else [
                emitter.give(t, "extractvalue " + self.result + " " + given[1] + ", " + str(n)) for n, t in enumerate(types)]
            emitter.store(out, self.from_words(emitter, self.back, parts, self.output))

    def receive_arguments(self, emitter):
        if self.variadic:
            raise Unsupported("the definition of a function with variable arguments", emitter.pos)
        given = [(t, "%a" + str(n)) for n, t in enumerate(self.inputs)]
        out = None
        if self.back[0] == "address":
            out = Place(self.output, given.pop(0), None, emitter.layout(self.output).align)
        values = []
        for type, way in zip(self.types, self.ways):
            layout = emitter.layout(type)
            if way[0] == "none":
                values.append(Value(type, ()))
            elif way[0] == "direct":
                values.append(Value(type, (given.pop(0),)))
            elif way[0] == "words":
                values.append(self.from_words(emitter, way, [given.pop(0) for _ in way[1]], type))
            else:
                values.append(emitter.load(Place(type, given.pop(0), None, layout.align)))
        return out, values, None

    def leave(self, emitter, value):
        kind = self.back[0]
        if kind == "direct":
            emitter.emit("ret " + self.result + " " + emitter.as_type(value.parts[0], self.result)[1])
        elif kind == "words":
            parts = self.words(emitter, self.back, value)
            whole = parts[0][1]
            if len(parts) > 1:
                whole = "undef"
                for number, part in enumerate(parts):
                    whole = emitter.give(self.result, "insertvalue " + self.result + " " + whole + ", " + part[0] + " "
                                         + part[1] + ", " + str(number))[1]
            emitter.emit("ret " + self.result + " " + whole)
        else:
            emitter.emit("ret void")


_SIZES = {"i64": 8, "double": 8, "float": 4, "half": 2, "fp128": 16}


def foreign_shape(emitter, inputs, output, abi, variadic):
    if abi.removesuffix("-unwind") not in ("C", "system", "cdecl", "sysv64", "aapcs", "efiapi"):
        raise Unsupported('the ABI "' + abi + '"', emitter.pos)
    found = ForeignShape(emitter, inputs, output, variadic)
    found.unwinds = abi.endswith("-unwind")
    return found
