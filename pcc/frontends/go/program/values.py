"""How values travel: in registers as up to four numbers and pointers, or in memory with the layout of Go."""
from __future__ import annotations

import hashlib
import re

from . import types as t
from .tokens import GoError

MANY = 4  # Parts of a value in registers.
RESULTS = 6  # Parts of all results of a function in registers.

_INTEGERS = {1: "i8", 2: "i16", 4: "i32", 8: "i64"}
_PLAIN = re.compile(r"[A-Za-z0-9_.]+\Z")
_OTHER = re.compile(r"[^A-Za-z0-9_.]")


def scalars(type):
    """((type of the register, offset), ...) for a value in registers, or None for one in memory."""
    found = type._parts
    if found is None:
        found = type._parts = _scalars(type.underlying)
    return None if found == 0 else found


def _scalars(type):
    """0 stands for memory, because None says that nobody asked yet."""
    if type.basic:
        group, size = type.group, type.size
        if group == "bool":
            return (("i1", 0),)
        if group in ("int", "uint"):
            return ((_INTEGERS[size], 0),)
        if group == "float":
            return (("float" if size == 4 else "double", 0),)
        if group == "complex":
            part = "float" if size == 8 else "double"
            return (part, 0), (part, size // 2)
        if group == "string":
            return ("ptr", 0), ("i64", 8)
        return (("ptr", 0),)
    if isinstance(type, t.SliceType):
        return ("ptr", 0), ("i64", 8), ("i64", 16)
    if isinstance(type, t.Interface):
        return ("ptr", 0), ("ptr", 8)
    if isinstance(type, t.Array):
        return () if not t.size(type) else 0
    if isinstance(type, t.Struct):
        found = []
        for field, offset in zip(type.fields, t.layout(type)[2]):
            inner = scalars(field.type)
            if inner is None or len(found) + len(inner) > MANY:
                return 0
            found += [(part, offset + at) for part, at in inner]
        return tuple(found)
    if isinstance(type, t.Tuple):
        raise GoError("internal error: a tuple has no parts")
    return (("ptr", 0),)


def in_memory(type):
    """The type of a register as memory and calls have it."""
    return "i8" if type == "i1" else type


def zero(type):
    return {"ptr": "null", "i1": "false", "float": "0.0", "double": "0.0"}.get(type, "0")


def zeros(parts):
    return [(type, zero(type)) for type, _ in parts]


def tuple_layout(types):
    """(size, alignment, offsets) of values one after the other."""
    at, align, offsets = 0, 1, []
    for type in types:
        size, one = t.layout(type)[:2]
        at = (at + one - 1) // one * one
        offsets.append(at)
        at += size
        align = max(align, one)
    return (at + align - 1) // align * align, align, offsets


class Shape:
    """The machine signature of a function type. `inputs` and `output` are texts."""
    __slots__ = ("types", "results", "inputs", "output", "parts", "memory", "offsets", "size", "align")

    def __init__(self, parameters, results):
        self.types, self.results = tuple(parameters), tuple(results)
        self.inputs = []
        self.parts, self.memory = [], False
        for type in self.results:
            parts = scalars(type)
            if parts is None:
                self.memory = True
                break
            self.parts.append(len(parts))
        given = [in_memory(part) for type in self.results for part, _ in scalars(type) or ()]
        if len(given) > RESULTS:
            self.memory = True
        if self.memory:
            self.output = "void"
            self.inputs.append("ptr")
            self.size, self.align, self.offsets = tuple_layout(self.results)
        elif not given:
            self.output = "void"
        else:
            self.output = given[0] if len(given) == 1 else "{ " + ", ".join(given) + " }"
        for type in self.types:
            parts = scalars(type)
            self.inputs += ["ptr"] if parts is None else [in_memory(part) for part, _ in parts]


_shapes = {}


def shape(parameters, results):
    key = tuple(parameters), tuple(results)
    found = _shapes.get(key)
    if found is None:
        found = _shapes[key] = Shape(*key)
    return found


_names = {}


def mangled(symbol):
    """A name for the linker. Different symbols get different names."""
    found = _names.get(symbol)
    if found is None:
        text = symbol if _PLAIN.match(symbol) else _OTHER.sub(lambda m: "$%x$" % ord(m[0]), symbol)
        if len(text) > 200:
            text = text[:120] + "$h$" + hashlib.sha256(symbol.encode()).hexdigest()[:24]
        found = _names[symbol] = "go." + text
    return found


def direct(type):
    """Whether an interface holds the value itself, which is a pointer, and not the address of a copy. A pointer to what
    never lies in the heap goes by address: the library makes such interfaces itself and relies on it."""
    type = type.underlying
    if isinstance(type, t.Struct):
        return len(type.fields) == 1 and direct(type.fields[0].type)
    if isinstance(type, t.Array):
        return type.length == 1 and direct(type.element)
    if isinstance(type, t.Pointer):
        return not t.off_heap(type.element)
    return type is t.POINTER or isinstance(type, (t.Map, t.Chan, t.Function))


def plain_memory(type):
    """Whether two values are equal exactly if their bytes are."""
    under = type.underlying
    if under.basic:
        return under.group in ("bool", "int", "uint", "pointer")
    if isinstance(under, (t.Pointer, t.Chan)):
        return True
    if isinstance(under, t.Array):
        return plain_memory(under.element)
    if isinstance(under, t.Struct):
        at = 0
        for field, offset in zip(under.fields, t.layout(under)[2]):
            if offset != at or field.name == "_" or not plain_memory(field.type):
                return False
            at += t.size(field.type)
        return at == t.size(under)
    return False


def pointers(type):
    """A number whose bit n says whether word n of a value is a pointer that counts. The first word of an interface is
    not one: what describes a type lives as long as the program."""
    size, _, offsets, inside = t.layout(type)
    under = type.underlying
    if not inside:
        return 0
    if isinstance(under, t.Interface):
        return 2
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
