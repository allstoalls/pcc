"""The types of Go (https://go.dev/ref/spec#Types). Identical types are one object, so `is` compares them.

Only a named type can refer to itself. Its underlying type is found when somebody asks for it.
"""
from __future__ import annotations

from .tokens import GoError, exported

_known = {}


class Type:
    __slots__ = ("_layout", "_text", "_symbol", "_methods", "_parts", "_extra", "_off_heap")
    basic = named = parameter = False
    untyped = False

    def __init__(self):
        self._layout = self._text = self._symbol = self._methods = self._parts = self._extra = None
        self._off_heap = None

    @property
    def underlying(self):
        return self

    def __repr__(self):
        return describe(self)


def _once(cls, *key):
    """The one type of a class with these parts."""
    found = _known.get((cls,) + key)
    if found is None:
        found = cls.__new__(cls)
        Type.__init__(found)
        for name, value in zip(cls.parts, key):
            setattr(found, name, value)
        _known[(cls,) + key] = found
    return found


class _Made(Type):
    """A type that its parts define."""
    __slots__ = ()
    parts = ()

    def __reduce__(self):
        return _once, (type(self),) + tuple(getattr(self, name) for name in self.parts)


class Basic(Type):
    __slots__ = ("name", "size", "group", "untyped")
    basic = True

    def __init__(self, name, size, group, untyped=False):
        super().__init__()
        self.name, self.size, self.group, self.untyped = name, size, group, untyped

    def __reduce__(self):
        return _basic, (self.name,)


def _basic(name):
    return BASIC[name]


BASIC = {row[0]: Basic(*row) for row in (
    ("bool", 1, "bool"), ("string", 16, "string"),
    ("int", 8, "int"), ("int8", 1, "int"), ("int16", 2, "int"), ("int32", 4, "int"), ("int64", 8, "int"),
    ("uint", 8, "uint"), ("uint8", 1, "uint"), ("uint16", 2, "uint"), ("uint32", 4, "uint"), ("uint64", 8, "uint"),
    ("uintptr", 8, "uint"), ("float32", 4, "float"), ("float64", 8, "float"),
    ("complex64", 8, "complex"), ("complex128", 16, "complex"), ("unsafe.Pointer", 8, "pointer"),
    ("untyped bool", 1, "bool", True), ("untyped int", 8, "int", True), ("untyped rune", 4, "int", True),
    ("untyped float", 8, "float", True), ("untyped complex", 16, "complex", True),
    ("untyped string", 16, "string", True), ("untyped nil", 8, "nil", True),
)}
BOOL, STRING, INT, UINT8, INT32, UINT, UINTPTR, FLOAT64 = (
    BASIC[n] for n in ("bool", "string", "int", "uint8", "int32", "uint", "uintptr", "float64"))
INT64, UINT32, UINT64, FLOAT32 = (BASIC[n] for n in ("int64", "uint32", "uint64", "float32"))
COMPLEX64, COMPLEX128, POINTER = (BASIC[n] for n in ("complex64", "complex128", "unsafe.Pointer"))
NIL, UNTYPED_BOOL, UNTYPED_INT, UNTYPED_RUNE, UNTYPED_FLOAT, UNTYPED_COMPLEX, UNTYPED_STRING = (
    BASIC["untyped " + n] for n in ("nil", "bool", "int", "rune", "float", "complex", "string"))
DEFAULTS = {UNTYPED_BOOL: BOOL, UNTYPED_INT: INT, UNTYPED_RUNE: INT32, UNTYPED_FLOAT: FLOAT64,
            UNTYPED_COMPLEX: COMPLEX128, UNTYPED_STRING: STRING}


class Pointer(_Made):
    __slots__ = parts = ("element",)


class SliceType(_Made):
    __slots__ = parts = ("element",)


class Array(_Made):
    __slots__ = parts = ("length", "element")


class Map(_Made):
    __slots__ = parts = ("key", "element")


class Chan(_Made):
    __slots__ = parts = ("direction", "element")  # "both", "send" or "receive"


class Function(_Made):
    """The last parameter of a variadic function has the type of a slice."""
    __slots__ = parts = ("parameters", "results", "variadic")


class Tuple(_Made):
    """What a call gives that does not give one value."""
    __slots__ = parts = ("elements",)


class Field:
    __slots__ = ("name", "type", "embedded", "tag", "package")

    def __init__(self, name, type, embedded, tag, package):
        self.name, self.type, self.embedded, self.tag, self.package = name, type, embedded, tag, package

    def key(self):
        return self.name, self.type, self.embedded, self.tag, None if exported(self.name) else self.package


class Struct(_Made):
    __slots__ = parts = ("key",)

    @property
    def fields(self):
        if self._extra is None:
            self._extra = tuple(Field(*key) for key in self.key)
        return self._extra


class Interface(_Made):
    """`methods` has (name, package or None, function type), sorted. `terms` is None or the (tilde, type) of the types
    that the interface admits, and `comparable` says whether it is, or embeds, `comparable`."""
    __slots__ = parts = ("methods", "terms", "comparable")

    @property
    def basic_interface(self):
        return self.terms is None and not self.comparable


class Parameter(Type):
    """A type parameter in the signature of a generic function, while its arguments are looked for."""
    __slots__ = ("name", "owner", "constraint")
    parameter = True

    def __init__(self, name, owner):
        super().__init__()
        self.name, self.owner, self.constraint = name, owner, None


class Named(Type):
    """A declared type, with the arguments of a generic one. `declaration` knows how to find the underlying type."""
    __slots__ = ("declaration", "arguments", "_underlying")
    named = True

    @property
    def name(self):
        return self.declaration.name

    @property
    def package(self):
        return self.declaration.package

    @property
    def underlying(self):
        if self._underlying is None:
            self._underlying = self.declaration.underlying_of(self)
        return self._underlying

    def __reduce__(self):
        return self.declaration.reduce(self)


def named(declaration, arguments=()):
    key = (Named, declaration, arguments)
    found = _known.get(key)
    if found is None:
        found = Named()
        found.declaration, found.arguments, found._underlying = declaration, arguments, None
        _known[key] = found
    return found


def pointer(element):
    return _once(Pointer, element)


def slice_of(element):
    return _once(SliceType, element)


def array(length, element):
    return _once(Array, length, element)


def map_of(key, element):
    return _once(Map, key, element)


def chan(direction, element):
    return _once(Chan, direction, element)


def function(parameters, results, variadic=False):
    return _once(Function, tuple(parameters), tuple(results), bool(variadic))


def tuple_of(elements):
    return _once(Tuple, tuple(elements))


def struct(fields):
    return _once(Struct, tuple(f.key() for f in fields))


def interface(methods=(), terms=None, comparable=False):
    return _once(Interface, tuple(sorted(methods, key=_method_order)), terms, comparable)


def _method_order(method):
    # The order of the runtime: exported names first, by name alone, then the others by name and package.
    return method[0], method[1] or ""


EMPTY = tuple_of(())
ANY = interface()
BYTES, RUNES = slice_of(UINT8), slice_of(INT32)


# Groups of types

def group(type):
    under = type.underlying
    return under.group if under.basic else None


def is_integer(type):
    return group(type) in ("int", "uint")


def is_numeric(type):
    return group(type) in ("int", "uint", "float", "complex")


def is_string(type):
    return group(type) == "string"


def is_boolean(type):
    return group(type) == "bool"


def is_interface(type):
    return isinstance(type.underlying, Interface)


def default(type):
    return DEFAULTS.get(type, type)


def has_nil(type):
    under = type.underlying
    return under is POINTER or under is NIL or isinstance(
        under, (Pointer, SliceType, Map, Chan, Function, Interface))


def comparable(type):
    under = type.underlying
    if under.basic:
        return under is not NIL
    if isinstance(under, Struct):
        return all(comparable(f.type) for f in under.fields)
    if isinstance(under, Array):
        return comparable(under.element)
    return not isinstance(under, (SliceType, Map, Function))


def strictly_comparable(type):
    under = type.underlying
    if isinstance(under, Interface):
        return False
    if isinstance(under, Struct):
        return all(strictly_comparable(f.type) for f in under.fields)
    if isinstance(under, Array):
        return strictly_comparable(under.element)
    return comparable(type)


def mentions(type, parameters=None):
    """Whether a type parameter (one of `parameters`, if given) occurs in the type."""
    if type.parameter:
        return parameters is None or type in parameters
    if type.basic:
        return False
    if type.named:
        return any(mentions(a, parameters) for a in type.arguments)
    if isinstance(type, (Pointer, SliceType, Array, Chan)):
        return mentions(type.element, parameters)
    if isinstance(type, Map):
        return mentions(type.key, parameters) or mentions(type.element, parameters)
    if isinstance(type, Function):
        return any(mentions(t, parameters) for t in type.parameters + type.results)
    if isinstance(type, Tuple):
        return any(mentions(t, parameters) for t in type.elements)
    if isinstance(type, Struct):
        return any(mentions(f.type, parameters) for f in type.fields)
    return (any(mentions(m[2], parameters) for m in type.methods)
            or any(mentions(t, parameters) for _, t in type.terms or ()))


def substitute(type, bound):
    """The type with `bound[p]` for each type parameter p in it."""
    if type.parameter:
        return bound.get(type, type)
    if type.basic or not mentions(type):
        return type
    if type.named:
        return named(type.declaration, tuple(substitute(a, bound) for a in type.arguments))
    if isinstance(type, (Pointer, SliceType)):
        return _once(type.__class__, substitute(type.element, bound))
    if isinstance(type, Array):
        return array(type.length, substitute(type.element, bound))
    if isinstance(type, Chan):
        return chan(type.direction, substitute(type.element, bound))
    if isinstance(type, Map):
        return map_of(substitute(type.key, bound), substitute(type.element, bound))
    if isinstance(type, Function):
        return function([substitute(t, bound) for t in type.parameters],
                        [substitute(t, bound) for t in type.results], type.variadic)
    if isinstance(type, Tuple):
        return tuple_of([substitute(t, bound) for t in type.elements])
    if isinstance(type, Struct):
        return struct([Field(f.name, substitute(f.type, bound), f.embedded, f.tag, f.package) for f in type.fields])
    terms = type.terms and tuple((tilde, substitute(t, bound)) for tilde, t in type.terms)
    return interface([(n, p, substitute(t, bound)) for n, p, t in type.methods], terms, type.comparable)


# Text

def _write(type, package, full):
    """`package` names a package: by its name for people and `reflect`, by its path in symbols."""
    def go(t):
        if t.basic or t.parameter:
            return t.name
        if t.named:
            return t.declaration.text(t, package, go)
        if isinstance(t, Pointer):
            return "*" + go(t.element)
        if isinstance(t, SliceType):
            return "[]" + go(t.element)
        if isinstance(t, Array):
            return "[%d]%s" % (t.length, go(t.element))
        if isinstance(t, Map):
            return "map[" + go(t.key) + "]" + go(t.element)
        if isinstance(t, Chan):
            inner = go(t.element)
            if t.direction == "both" and isinstance(t.element, Chan) and t.element.direction == "receive":
                inner = "(" + inner + ")"
            return {"both": "chan ", "send": "chan<- ", "receive": "<-chan "}[t.direction] + inner
        if isinstance(t, Function):
            return "func" + signature(t)
        if isinstance(t, Tuple):
            return "(" + ", ".join(map(go, t.elements)) + ")"
        if isinstance(t, Struct):
            return "struct {" + "; ".join(map(field, t.fields)).join((" ", " ") if t.fields else ("", "")) + "}"
        parts = [(package(p) + "." if p and full else "") + n + signature(f) for n, p, f in t.methods]
        if t.comparable:
            parts.append("comparable")
        if t.terms is not None:
            parts.append(" | ".join(("~" if tilde else "") + go(one) for tilde, one in t.terms) or "never")
        return "interface {" + "; ".join(parts).join((" ", " ") if parts else ("", "")) + "}"

    def signature(t):
        names = [go(p) for p in t.parameters]
        if t.variadic:
            names[-1] = "..." + go(t.parameters[-1].element)
        results = ", ".join(map(go, t.results))
        if len(t.results) > 1:
            results = "(" + results + ")"
        return "(" + ", ".join(names) + ")" + (" " + results if results else "")

    def field(f):
        name = "" if f.embedded else (package(f.package) + "." if full and not exported(f.name) else "") + f.name + " "
        if f.embedded and full and not exported(f.name):
            name = package(f.package) + "@"
        return name + go(f.type) + (" " + quote(f.tag) if f.tag else "")

    return go(type)


def quote(data):
    found = ['"']
    for char in data.decode("utf-8", "surrogateescape"):
        code = ord(char)
        if char in '"\\':
            found.append("\\" + char)
        elif code < 32 or code == 127:
            found.append({9: "\\t", 10: "\\n", 13: "\\r"}.get(code) or "\\x%02x" % code)
        elif 0xdc80 <= code <= 0xdcff:
            found.append("\\x%02x" % (code - 0xdc00))
        else:
            found.append(char)
    return "".join(found) + '"'


def describe(type):
    """The type as `reflect` and messages show it: packages by their names."""
    if type._text is None:
        type._text = _write(type, lambda path: path.rpartition("/")[2] if isinstance(path, str) else path.name, False)
    return type._text


def symbol(type):
    """A text that differs for different types, with the paths of packages."""
    if type._symbol is None:
        type._symbol = _write(type, lambda p: p if isinstance(p, str) else "go" if p is None else p.path, True)
    return type._symbol


def describes(type):
    """Whether a value begins with the descriptor of a type, as those that `reflect` makes."""
    while isinstance(type.underlying, Struct) and type.underlying.fields:
        if type.named and symbol(type) == "internal/abi.Type":
            return True
        type = type.underlying.fields[0].type
    return False


# Layout (the sizes of Go on 64-bit machines)

def layout(type):
    """(size, alignment, offsets of the fields, size of the front part that has all pointers)"""
    found = type._layout
    if found is None:
        found = type._layout = _layout(type.underlying)
    return found


_WORDS = {"string": (16, 8, (), 8), "pointer": (8, 8, (), 8), "nil": (8, 8, (), 8)}


def _layout(type):
    if type.basic:
        if type.group in _WORDS:
            return _WORDS[type.group]
        return type.size, type.size // 2 if type.group == "complex" else type.size, (), 0
    if isinstance(type, (Pointer, Map, Chan, Function)):
        return 8, 8, (), 8
    if isinstance(type, SliceType):
        return 24, 8, (), 8
    if isinstance(type, Interface):
        return 16, 8, (), 16
    if isinstance(type, Array):
        size, align, _, pointers = layout(type.element)
        if not type.length:
            return 0, align, (), 0
        return size * type.length, align, (), size * (type.length - 1) + pointers if pointers else 0
    if isinstance(type, Struct):
        at, align, offsets, pointers = 0, 1, [], 0
        for field in type.fields:
            size, one, _, inside = layout(field.type)
            at = (at + one - 1) // one * one
            offsets.append(at)
            if inside:
                pointers = at + inside
            at += size
            align = max(align, one)
        if type.fields and at and not layout(type.fields[-1].type)[0]:
            at += 1  # The address of a last field without a size stays inside of the object.
        return (at + align - 1) // align * align, align, tuple(offsets), pointers
    raise GoError("internal error: the size of " + describe(type))


def size(type):
    return layout(type)[0]


def off_heap(type):
    """Whether values of this type never lie in the collector's heap. The library marks such a type with a field of the
    type internal/runtime/sys.NotInHeap."""
    found = type._off_heap
    if found is None:
        if type.named and type.name == "nih" and type.package.path == "internal/runtime/sys":
            found = True
        else:
            under = type.underlying
            found = (isinstance(under, Struct) and any(off_heap(field.type) for field in under.fields)
                     or isinstance(under, Array) and off_heap(under.element))
        type._off_heap = found
    return found
