"""Types, constants in types, and substitution (Reference: types).

Equal types are one object. Lifetimes are not a part of a type: nothing after the borrow checker depends on them.
A generic parameter is a number: those of the enclosing trait or impl come first, and `Self` is 0 in a trait.
"""
from __future__ import annotations

PARAMETERS, VARIABLES, ALIASES = 1, 2, 4  # What `flags` tells to occur in a type.
_INTERNED = {}


class Type:
    """`kind` decides what the other fields mean:

    bool char str never         -
    int float                   item: the name
    adt                         item: the definition, args
    foreign                     item: the definition
    ref pointer                 args: the target, extra: whether it is mutable
    slice                       args: the element
    array                       args: the element and the length
    tuple                       args
    function                    args: the parameters and the result, extra: (unsafe, abi, variadic)
    item                        the type of a function: item: the definition, args
    closure                     item: a `Closure`, args: those of the function around it
    dyn                         item: the principal trait or None, args: its arguments without `Self`,
                                extra: (((associated type, its arguments), type), ...), the auto traits
    param                       item: the number, extra: the name
    projection                  item: the associated type, args
    opaque                      item: an `Opaque`, args
    pattern                     args: the base, extra: the ranges of valid values
    infer                       item: a `Variable`
    value                       a constant: item: its value, extra: its type
    constant                    a constant parameter: item: the number, extra: (the name, its type)
    unevaluated                 a constant: item: what to evaluate, args
    """
    __slots__ = ("kind", "item", "args", "extra", "flags", "cache")

    def __init__(self, kind, item, args, extra, flags):
        self.kind, self.item, self.args, self.extra, self.flags, self.cache = kind, item, args, extra, flags, None

    def __repr__(self):
        return describe(self)

    @property
    def target(self):
        """What a reference or a pointer points to, or the element of an array or a slice."""
        return self.args[0]


def make(kind, item=None, args=(), extra=None):
    key = kind, item, args, extra
    found = _INTERNED.get(key)
    if found is None:
        flags = 0
        for arg in args:
            flags |= arg.flags
        if kind in ("param", "constant"):
            flags |= PARAMETERS
        elif kind == "infer":
            flags |= VARIABLES
        elif kind in ("projection", "opaque", "unevaluated"):
            flags |= ALIASES
        elif kind == "dyn":
            for (_, inner), bound in extra[0]:
                flags |= bound.flags
                for arg in inner:
                    flags |= arg.flags
        found = _INTERNED[key] = Type(kind, item, args, extra, flags)
    return found


BOOL, CHAR, STR, NEVER = make("bool"), make("char"), make("str"), make("never")
INTEGERS = {name: make("int", name) for name in "i8 i16 i32 i64 i128 isize u8 u16 u32 u64 u128 usize".split()}
FLOATS = {name: make("float", name) for name in ("f16", "f32", "f64", "f128")}
PRIMITIVES = {"bool": BOOL, "char": CHAR, "str": STR, **INTEGERS, **FLOATS}
U8, I32, U32, U64, USIZE, ISIZE, F64 = (PRIMITIVES[n] for n in "u8 i32 u32 u64 usize isize f64".split())
BITS = {"i8": 8, "i16": 16, "i32": 32, "i64": 64, "i128": 128, "isize": 64,
        "u8": 8, "u16": 16, "u32": 32, "u64": 64, "u128": 128, "usize": 64}
UNIT = make("tuple")


def reference(target, mutable=False):
    return make("ref", None, (target,), mutable)


def pointer(target, mutable=False):
    return make("pointer", None, (target,), mutable)


def slice_of(element):
    return make("slice", None, (element,))


def array_of(element, length):
    return make("array", None, (element, length if isinstance(length, Type) else usize_value(length)))


def tuple_of(elements):
    return make("tuple", None, tuple(elements))


def function(parameters, result, unsafe=False, abi="Rust", variadic=False):
    return make("function", None, (*parameters, result), (unsafe, abi, variadic))


def value(number, type):
    return make("value", number, (), type)


def usize_value(number):
    return make("value", number, (), USIZE)


class Variable:
    """An unknown of inference. `kind` is "type", "integer", "float" or "constant"."""
    __slots__ = ("kind", "value", "pos", "number", "type", "diverging")
    count = 0

    def __init__(self, kind, pos=0, type=None):
        Variable.count += 1
        self.kind, self.value, self.pos, self.number, self.type = kind, None, pos, Variable.count, type
        self.diverging = False

    def __repr__(self):
        return {"integer": "{integer}", "float": "{float}"}.get(self.kind, "_")


def variable(kind="type", pos=0, type=None):
    return Type("infer", Variable(kind, pos, type), (), None, VARIABLES)


def rebuild(type, change):
    """The type with `change` applied to all its parts."""
    kind, args = type.kind, type.args
    extra = type.extra
    if kind == "dyn":
        extra = (tuple(((item, tuple([change(a) for a in inner])), change(bound)) for (item, inner), bound in extra[0]),
                 extra[1])
    return make(kind, type.item, tuple([change(a) for a in args]), extra)


_SUBSTITUTED = {}


def substitute(type, args):
    """The type with the generic parameters replaced by `args`."""
    if not type.flags & PARAMETERS:
        return type
    kind = type.kind
    if kind == "param" or kind == "constant":
        return args[type.item]
    key = type, args
    found = _SUBSTITUTED.get(key)
    if found is None:
        found = _SUBSTITUTED[key] = rebuild(type, lambda t: substitute(t, args))
    return found


def substitute_all(types, args):
    return tuple([substitute(t, args) for t in types])


def parts(type):
    """All types in a type, itself first."""
    yield type
    for arg in type.args:
        yield from parts(arg)
    if type.kind == "dyn":
        for (_, inner), bound in type.extra[0]:
            for arg in inner:
                yield from parts(arg)
            yield from parts(bound)


def is_unsized_kind(type):
    return type.kind in ("str", "slice", "dyn")


def describe(type):
    """The text that `core::any::type_name` gives, and that diagnostics use."""
    kind, args = type.kind, type.args
    if kind in ("bool", "char", "str"):
        return kind
    if kind == "never":
        return "!"
    if kind in ("int", "float"):
        return type.item
    if kind == "adt":
        return type.item.path() + _arguments(args)
    if kind == "foreign":
        return type.item.path()
    if kind == "ref":
        return ("&mut " if type.extra else "&") + describe(args[0])
    if kind == "pointer":
        return ("*mut " if type.extra else "*const ") + describe(args[0])
    if kind == "slice":
        return "[" + describe(args[0]) + "]"
    if kind == "array":
        return "[" + describe(args[0]) + "; " + describe(args[1]) + "]"
    if kind == "tuple":
        return "(" + ", ".join(map(describe, args)) + (",)" if len(args) == 1 else ")")
    if kind == "function":
        unsafe, abi, variadic = type.extra
        text = ("unsafe " if unsafe else "") + ('extern "' + abi + '" ' if abi != "Rust" else "") + "fn("
        text += ", ".join([describe(a) for a in args[:-1]] + ["..."] * variadic) + ")"
        return text + (" -> " + describe(args[-1]) if args[-1] is not UNIT else "")
    if kind == "item":
        return type.item.path() + _arguments(args)
    if kind == "closure":
        return type.item.owner.path() + "::{{closure}}"
    if kind == "dyn":
        principal, (projections, autos) = type.item, type.extra
        names = []
        if principal is not None:
            inside = [describe(a) for a in args] + [item.name + " = " + describe(b) for (item, _), b in projections]
            names.append(principal.path() + ("<" + ", ".join(inside) + ">" if inside else ""))
        return "dyn " + " + ".join(names + [a.path() for a in autos])
    if kind == "param":
        return type.extra
    if kind == "projection":
        trait = type.item.parent
        own = len(args) - _own_count(type.item)
        return "<" + describe(args[0]) + " as " + trait.path() + _arguments(args[1:own]) + ">::" + type.item.name + (
            _arguments(args[own:]))
    if kind == "opaque":
        return "impl " + repr(type.item)
    if kind == "pattern":
        return describe(args[0]) + " is " + repr(type.extra)
    if kind == "infer":
        inner = type.item.value
        return describe(inner) if inner is not None else repr(type.item)
    if kind == "value":
        if type.extra is BOOL:
            return "true" if type.item else "false"
        return repr(chr(type.item)) if type.extra is CHAR else str(type.item)
    if kind == "constant":
        return type.extra[0]
    return "{const}"


def _own_count(item):
    return sum(p.kind != "lifetime" for p in item.node.generics.parameters)


def _arguments(args):
    return "<" + ", ".join(map(describe, args)) + ">" if args else ""
