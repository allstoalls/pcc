"""The derive macros of the core library (Reference: derive).

A derived implementation is written as source text. The types of the fields stand in it as trees.
"""
from __future__ import annotations

from .syntax import *
from .tokens import IDENT, PUNCT, Group, RustError, Token, Unsupported, tokenize

_CACHE = {}


def _tokens(text, crate, pos, trees=()):
    """The tokens of `text`. `$core` is the core library and `$0` the first of `trees`."""
    template = _CACHE.get(text)
    if template is None:
        template = _CACHE[text] = tokenize("<derive>", text)

    def copy(items):
        found, at = [], 0
        while at < len(items):
            token = items[at]
            if token.kind is PUNCT and token.text == "$":
                after = items[at + 1]
                if after.kind is IDENT:
                    found.append(Token(IDENT, "$crate", pos, 0, crate))
                else:
                    found.append(Group("", [trees[after.value[1]]], pos, pos, "tree"))
                at += 2
                continue
            if type(token) is Group:
                found.append(Group(token.delimiter, copy(token.items), pos, pos))
            else:
                found.append(Token(token.kind, token.text, pos, 0, token.value))
            at += 1
        return found
    return copy(template)


class _Shape:
    """A struct, or one variant of an enum: the path to build it and its fields."""

    def __init__(self, path, node):
        self.path, self.name, self.shape = path, node.name, node.shape
        self.fields = [f.name if f.name.isdigit() else "r#" + f.name if f.name not in ("self", "Self") else f.name
                       for f in node.fields]
        self.labels = [f.name for f in node.fields]
        self.types = [f.type for f in node.fields]

    def pattern(self, prefix):
        return self.path + " { " + "".join("%s: %s%d, " % (f, prefix, n) for n, f in enumerate(self.fields)) + "}"


class _Item:
    def __init__(self, item):
        self.item, self.node = item, item.node
        self.enum = item.kind == "enum"
        if self.enum:
            self.shapes = [_Shape("Self::r#" + v.name, v) for v in item.node.variants]
        else:
            self.shapes = [_Shape("Self", item.node)]
        self.packed = any(word == "packed" for word, _ in item.attributes.words("repr"))

    def each(self, body, prefix="a", value="self"):
        """A match that gives each variant with its fields bound to `a0`, `a1`, ..."""
        if not self.shapes:
            return "match *" + value + " {}"
        if self.packed:  # A field may not be aligned, so it is copied first.
            shape = self.shapes[0]
            copied = "".join("let %s%d = &%s%d; " % (prefix, n, prefix, n) for n in range(len(shape.fields)))
            return "let " + shape.pattern(prefix) + " = *" + value + "; " + copied + body(shape)
        return "match " + value + " { " + "".join(
            s.pattern(prefix) + " => { " + body(s) + " } " for s in self.shapes) + "}"

    def pairs(self, body, other):
        """The same for `self` and `other`. `other` is the value for two different variants."""
        if not self.shapes:
            return "match *self {}"
        if self.packed:
            shape = self.shapes[0]
            copied = "".join("let a%d = &a%d; let b%d = &b%d; " % (n, n, n, n) for n in range(len(shape.fields)))
            return ("let " + shape.pattern("a") + " = *self; let " + shape.pattern("b") + " = *other; " + copied
                    + body(shape))
        arms = "".join("(" + s.pattern("a") + ", " + s.pattern("b") + ") => { " + body(s) + " } "
                       for s in self.shapes if s.fields or len(self.shapes) == 1)
        rest = "_ => { " + other + " }" if len(self.shapes) > 1 else ""
        return "match (self, other) { " + arms + rest + " }"


_DISCRIMINANTS = ("let left = $core::intrinsics::discriminant_value(self); "
                  "let right = $core::intrinsics::discriminant_value(other); ")


def _clone(it):
    def body(shape):
        return shape.path + " { " + "".join(
            "%s: $core::clone::Clone::clone(a%d), " % (f, n) for n, f in enumerate(shape.fields)) + "}"
    derived = {segment for a in it.item.attributes.get("derive") for segment, _ in it.item.attributes.words("derive")}
    if "Copy" in derived and not any(p.kind == "type" for p in it.node.generics.parameters) or it.item.kind == "union":
        text = "*self"
    else:
        text = it.each(body)
    return "#[inline] fn clone(&self) -> Self { " + text + " }"


def _equal(it):
    def body(shape):
        return " && ".join("*a%d == *b%d" % (n, n) for n in range(len(shape.fields))) or "true"
    text = it.pairs(body, "true")
    if len(it.shapes) > 1:
        text = _DISCRIMINANTS + "left == right && " + (text if any(s.fields for s in it.shapes) else "true")
    return "#[inline] fn eq(&self, other: &Self) -> bool { " + text + " }"


def _total(it):
    types = [t for s in it.shapes for t in s.types]
    checks = "".join("let _: $core::cmp::AssertParamIsEq<$%d>; " % n for n in range(len(types)))
    return "#[inline] fn assert_receiver_is_total_eq(&self) { " + checks + "}", types


def _ordering(it, name, method, wrap):
    def body(shape):
        text = wrap("$core::cmp::Ordering::Equal")
        for n in reversed(range(len(shape.fields))):
            text = ("match $core::cmp::%s::%s(a%d, b%d) { %s => { %s } different => different }"
                    % (name, method, n, n, wrap("$core::cmp::Ordering::Equal"), text))
        return text
    text = it.pairs(body, "$core::cmp::%s::%s(&left, &right)" % (name, method))
    if len(it.shapes) > 1:
        text = _DISCRIMINANTS + text
    return text


def _partial_order(it):
    return ("#[inline] fn partial_cmp(&self, other: &Self) -> $core::option::Option<$core::cmp::Ordering> { "
            + _ordering(it, "PartialOrd", "partial_cmp", lambda t: "$core::option::Option::Some(" + t + ")") + " }")


def _order(it):
    return ("#[inline] fn cmp(&self, other: &Self) -> $core::cmp::Ordering { "
            + _ordering(it, "Ord", "cmp", lambda t: t) + " }")


def _hash(it):
    def body(shape):
        return "".join("$core::hash::Hash::hash(a%d, state); " % n for n in range(len(shape.fields)))
    text = it.each(body)
    if len(it.shapes) > 1:
        text = ("let own = $core::intrinsics::discriminant_value(self); $core::hash::Hash::hash(&own, state); "
                + (text if any(s.fields for s in it.shapes) else ""))
    return "#[inline] fn hash<H: $core::hash::Hasher>(&self, state: &mut H) { " + text + " }"


def _debug(it):
    def body(shape):
        name = '"' + shape.name + '"'
        if not shape.fields:
            return "$core::fmt::Formatter::write_str(f, " + name + ")"
        if shape.shape == "tuple":
            fields = "".join(".field(&a%d)" % n for n in range(len(shape.fields)))
            return "$core::fmt::Formatter::debug_tuple(f, " + name + ")" + fields + ".finish()"
        fields = "".join('.field("%s", &a%d)' % (f, n) for n, f in enumerate(shape.labels))
        return "$core::fmt::Formatter::debug_struct(f, " + name + ")" + fields + ".finish()"
    return "#[inline] fn fmt(&self, f: &mut $core::fmt::Formatter<'_>) -> $core::fmt::Result { " + it.each(body) + " }"


def _default(it):
    if it.enum:
        chosen = [s for s, v in zip(it.shapes, it.node.variants) if any(a.path == "default" for a in v.attributes)]
        if len(chosen) != 1:
            raise RustError("`#[derive(Default)]` on an enum needs one `#[default]` variant", it.node.pos)
    else:
        chosen = it.shapes
    shape = chosen[0]
    return "#[inline] fn default() -> Self { " + shape.path + " { " + "".join(
        "%s: $core::default::Default::default(), " % f for f in shape.fields) + "} }"


# The trait, its members, and whether each type parameter needs the trait too.
_DERIVES = {
    "Clone": ("clone::Clone", _clone), "Copy": ("marker::Copy", None), "PartialEq": ("cmp::PartialEq", _equal),
    "Eq": ("cmp::Eq", _total), "PartialOrd": ("cmp::PartialOrd", _partial_order), "Ord": ("cmp::Ord", _order),
    "Hash": ("hash::Hash", _hash), "Debug": ("fmt::Debug", _debug), "Default": ("default::Default", _default),
    "ConstParamTy": ("marker::ConstParamTy_", None),
}


def _projections(types, names):
    """The associated types of type parameters among the types of the fields: each needs the trait as well."""
    found = []

    def walk(tree):
        if isinstance(tree, (list, tuple)):
            for one in tree:
                walk(one)
        elif isinstance(tree, PathType) and tree.path.qself is None and len(tree.path.segments) > 1 and (
                tree.path.segments[0].name in names):
            found.append(tree)
        elif isinstance(tree, (PathType, RefType, PointerType, SliceType, ArrayType, TupleType, Path, Segment,
                               Arguments)):
            for name in tree.__slots__:
                walk(getattr(tree, name))
    walk(types)
    return found


def derive(name, item, pos, constant, core):
    """The implementations that `#[derive(name)]` writes for an item."""
    if name not in _DERIVES:
        raise Unsupported("`#[derive(" + name + ")]`", pos)
    trait, write = _DERIVES[name]
    it = _Item(item)
    text, trees = write(it) if write else "", ()
    if isinstance(text, tuple):
        text, trees = text
    found = [_implementation(it, trait, _tokens(text, core, pos, trees), pos, constant, core)]
    if name == "PartialEq":
        found.append(_implementation(it, "marker::StructuralPartialEq", [], pos, False, core, False))
    return found


def _path(crate, names, pos):
    return Path(pos, [Segment(pos, n) for n in names.split("::")], False, None, 0, crate)


def _implementation(it, trait, members, pos, constant, core, bounded=True):
    node = it.node
    parameters, arguments, names = [], Arguments(pos, [], [], []), set()
    bounded = bounded and not (trait == "default::Default" and it.enum)
    for parameter in node.generics.parameters:
        bounds = parameter.bounds
        if parameter.kind == "type":
            names.add(parameter.name)
            if bounded:
                bounds = [*bounds, Bound(pos, _path(core, trait, pos), None, "[const]" if constant else "")]
        parameters.append(GenericParameter(parameter.pos, parameter.kind, parameter.name, bounds, parameter.type, None,
                                           parameter.attributes, parameter.mark))
        if parameter.kind == "lifetime":
            arguments.lifetimes.append(parameter.name)
        else:
            arguments.types.append(PathType(pos, Path(pos, [Segment(pos, parameter.name, parameter.mark)])))
    where = list(node.generics.where)
    if bounded and names:
        for type in _projections([t for s in it.shapes for t in s.types], names):
            where.append(WherePredicate(pos, type, [Bound(pos, _path(core, trait, pos))]))
    own = PathType(pos, Path(pos, [Segment(pos, node.name, node.mark, arguments)]))
    found = Impl(pos, [Attribute(pos, "automatically_derived", [])], None, "", 0, Generics(parameters, where),
                 _path(core, trait, pos), own, members, False, False, constant)
    return found
