"""How values lie in memory (Reference: type layout; the `Rust` representation as rustc's `rustc_abi` lays it out).

The Reference leaves the order of fields and the use of invalid values open. The library counts on what rustc does, in
the size of an `Option<Box<T>>` for example, so this module makes the same choices.
"""
from __future__ import annotations

from .interfaces import COUNT, KIND, object_interface
from .items import _number, fields, representation, variants
from .tokens import RustError
from .traits import Engine
from .types import (BITS, VARIABLES, describe, substitute)

POINTER_BITS = 64


class Scalar:
    """A number or a pointer. The valid values go from `low` to `high`, and past the greatest one on to 0.

    `kind` is "int", "float" or "pointer". Without a range, the value need not be initialized.
    """
    __slots__ = ("kind", "bits", "signed", "low", "high")

    def __init__(self, kind, bits, signed=False, low=None, high=None):
        self.kind, self.bits, self.signed, self.low, self.high = kind, bits, signed, low, high

    @property
    def size(self):
        return self.bits // 8

    def within(self, low, high):
        return Scalar(self.kind, self.bits, self.signed, low, high)

    def loose(self):
        return Scalar(self.kind, self.bits, self.signed)

    def same(self, other):
        return self.kind == other.kind and self.bits == other.bits

    def free(self):
        """How many values are not valid."""
        if self.low is None:
            return 0
        return self.low - self.high - 1 & (1 << self.bits) - 1

    def reserve(self, count):
        """Make `count` more values valid. It gives the first of them and the new scalar."""
        top = (1 << self.bits) - 1
        low, high = self.low, self.high
        if low is None or count > self.free():
            return None
        down = low - count & top, self.within(low - count & top, high)
        up = high + 1 & top, self.within(low, high + count & top)
        if low > high:
            return up
        if low <= top - high:
            return down if count <= low else up
        return down if 1 <= (high + count & top) <= high else up


class Niche:
    __slots__ = ("offset", "scalar")

    def __init__(self, offset, scalar):
        self.offset, self.scalar = offset, scalar

    def free(self):
        return self.scalar.free()


def _niche(offset, scalar):
    return Niche(offset, scalar) if scalar.free() else None


class Layout:
    """`form` is how a value travels: ("scalar", a), ("pair", a, b), ("vector", a, count), ("memory",) or ("none",).

    `offsets` are those of the fields in the order of the source. An enum has `variants`, a layout for each, and
    `tag`: None if only the variant `single` is possible, ("tag", offset, scalar, values) or
    ("niche", offset, scalar, the variant without a mark, the first and the last marked variant, the first mark).
    An unsized type has the size of what comes before its last field.
    `rest` is None, or what a whole value has beside its fields: see `interfaces`. There, a field can lack an offset.
    """
    __slots__ = ("type", "size", "align", "form", "offsets", "niche", "variants", "tag", "single", "sized", "empty",
                 "order", "rest")

    def __init__(self, type, size, align, form, offsets=(), niche=None, sized=True, empty=False):
        self.type, self.size, self.align, self.form, self.offsets, self.niche = type, size, align, form, offsets, niche
        self.variants, self.tag, self.single, self.sized, self.empty = None, None, 0, sized, empty
        self.order, self.rest = (), None

    def is_nothing(self):
        return self.sized and not self.size


def up(offset, align):
    return -(-offset // align) * align


NONE, MEMORY = ("none",), ("memory",)


def _pair_offset(a, b):
    return up(a.size, _scalar_align(b))


def _scalar_align(scalar):
    return scalar.size


def _loose_form(form):
    if form[0] in ("scalar", "pair"):
        return (form[0], *[s.loose() for s in form[1:]])
    return form


class Layouts:
    def __init__(self, program):
        self.program, self.known = program, {}
        self.engine = Engine(program, program.concrete)
        self.normals = {}

    def normal(self, type):
        """A type without parameters as what it stands for."""
        found = self.normals.get(type)
        if found is None:
            nested = []
            found = self.engine.normalize(type, nested)
            if nested:
                self.engine.fulfil(nested)
            found = self.engine.resolve(found)
            if found.flags & VARIABLES:
                raise RustError("internal error: `" + describe(type) + "` has no single meaning")
            found = self.normals[type] = self.values(found)
        return found

    def values(self, type):
        return type

    def of(self, type):
        found = self.known.get(type)
        if found is None:
            if type in self.known:
                raise RustError("the type `" + describe(type) + "` contains itself")
            self.known[type] = None
            try:
                found = self.known[type] = self.find(type)
            except BaseException:
                del self.known[type]
                raise
            found.type = type
        return found

    def field_types(self, type, item=None):
        """The types of the fields of a struct, a union, a tuple, a closure or a variant."""
        kind = type.kind
        if kind == "tuple":
            return type.args
        if kind == "closure":
            return [self.normal(substitute(c.type, type.args)) for c in type.item.captures]
        return [self.normal(substitute(f.type, type.args)) for f in fields(item or type.item)]

    def tail(self, type):
        """The part of a type that decides whether it is unsized."""
        while True:
            if type.kind == "adt" and type.item.kind == "struct" and fields(type.item):
                type = self.normal(substitute(fields(type.item)[-1].type, type.args))
            elif type.kind == "tuple" and type.args:
                type = type.args[-1]
            else:
                return type

    def metadata(self, type):
        """What a pointer to the type has beside the address: None, "length" or "table"."""
        kind = self.tail(type).kind
        return "length" if kind in ("str", "slice") else "table" if kind == "dyn" else None

    def address(self, target, valid):
        """The layout of a pointer to `target`."""
        data = Scalar("pointer", POINTER_BITS, False, 1 if valid else 0, (1 << POINTER_BITS) - 1)
        meta = self.metadata(target)
        size = POINTER_BITS // 8
        if meta is None:
            return Layout(None, size, size, ("scalar", data), (0,), _niche(0, data))
        other = Scalar("int", POINTER_BITS, False, 0, (1 << POINTER_BITS) - 1)
        if meta == "table":
            other = Scalar("pointer", POINTER_BITS, False, 1, (1 << POINTER_BITS) - 1)
        niche = _niche(0, data)
        if niche is None or other.free() > niche.free():
            niche = _niche(size, other)
        return Layout(None, 2 * size, size, ("pair", data, other), (0, size), niche)

    def find(self, type):
        kind = type.kind
        if kind == "int":
            bits = BITS[type.item]
            scalar = Scalar("int", bits, type.item.startswith("i"), 0, (1 << bits) - 1)
        elif kind == "bool":
            scalar = Scalar("int", 8, False, 0, 1)
        elif kind == "char":
            scalar = Scalar("int", 32, False, 0, 0x10FFFF)
        elif kind == "float":
            bits = int(type.item[1:])
            scalar = Scalar("float", bits, False, 0, (1 << bits) - 1)
        elif kind == "function":
            scalar = Scalar("pointer", POINTER_BITS, False, 1, (1 << POINTER_BITS) - 1)
        elif kind in ("ref", "pointer"):
            return self.address(type.args[0], kind == "ref")
        elif kind == "pattern":
            return self.pattern(type)
        elif kind in ("item", "never"):
            return Layout(type, 0, 1, NONE, empty=kind == "never")
        elif kind == "array":
            element, count = self.of(type.args[0]), type.args[1]
            if count.kind != "value":
                raise RustError("internal error: the length of `" + describe(type) + "`")
            size = element.size * count.item
            return Layout(type, size, element.align, MEMORY if size else NONE, (),
                          element.niche if count.item else None, empty=element.empty and count.item > 0)
        elif kind == "slice":
            return Layout(type, 0, self.of(type.args[0]).align, MEMORY, sized=False)
        elif kind in ("str", "dyn", "foreign"):
            return Layout(type, 0, 1, MEMORY, sized=False)
        elif kind == "tuple":
            return self.struct([self.of(t) for t in type.args], None, bool(type.args))
        elif kind == "closure":
            return self.struct([self.of(t) for t in self.field_types(type)], None, False)
        elif kind == "adt":
            return self.definition(type)
        else:
            raise RustError("internal error: the layout of the " + kind + " `" + describe(type) + "`")
        return Layout(type, scalar.size, _scalar_align(scalar), ("scalar", scalar), (), _niche(0, scalar))

    def pattern(self, type):
        base = self.of(type.args[0])
        ranges = type.extra
        if ranges == ("not null",):
            scalar = base.form[1].within(1, base.form[1].high)
            form = (base.form[0], scalar, *base.form[2:])
        else:
            scalar = base.form[1]
            mask = (1 << scalar.bits) - 1
            low, high = ranges[0][0], ranges[-1][1]
            if len(ranges) == 2:  # What is left out lies in the middle, as 0 does.
                low, high = ranges[1][0], ranges[0][1]
            scalar = scalar.within(low & mask, high & mask)
            form = "scalar", scalar
        return Layout(type, base.size, base.align, form, base.offsets, _niche(0, scalar))

    # Structs

    def object(self, type, record, parts):
        """The layout of a struct with the head of an object and the fields `parts`, the first two of them in the head."""
        offsets, offset, align = [record.offsets[COUNT], record.offsets[KIND]], record.size, record.align
        for part in parts[2:]:
            offset = up(offset, part.align)
            offsets.append(offset)
            offset += part.size
            align = max(align, part.align)
        found = Layout(type, up(offset, align), align, MEMORY, tuple(offsets))
        found.rest = ((8, 8, 0),)
        return found

    def struct(self, parts, repr, unsizing, prefix=None):
        """The layout of fields. The last one stays last if it can be unsized. `prefix` is a size and an alignment."""
        found = self.arranged(parts, repr, unsizing, prefix, False)
        niche = found.niche
        if niche is not None and not unsizing and len(parts) > 1:
            head = niche.offset
            if head and found.size - head - niche.scalar.size > 0:
                other = self.arranged(parts, repr, unsizing, prefix, True)
                if head > other.size - other.niche.offset - other.niche.scalar.size:
                    return other
        return found

    def arranged(self, parts, repr, unsizing, prefix, to_end):
        pack = repr.packed if repr is not None else None
        order = list(range(len(parts)))
        keep = repr is not None and (repr.c or repr.simd or repr.integer is not None and prefix is not None)
        if not keep and len(parts) > 1:
            end = len(parts) - (unsizing and prefix is None)
            movable = parts[:end]
            top = max([p.align for p in movable], default=1)
            most = max([p.niche.free() if p.niche is not None else 0 for p in movable], default=0)

            def group(part):
                if pack is not None:
                    return min(part.align, pack).bit_length()
                size = max(part.align, part.size)
                size = (size & -size).bit_length()
                if most:
                    free = part.niche.free() if part.niche is not None else 0
                    if not to_end:
                        size = min(top.bit_length(), size)
                    elif free == most:
                        size = part.align.bit_length()
                return size

            def key(number):
                part = parts[number]
                free = part.niche.free() if part.niche is not None else 0
                if prefix is not None:
                    return group(part), free
                offset = 0
                if part.niche is not None:
                    offset = part.niche.offset
                    if to_end:
                        offset = -(part.size - part.niche.scalar.size - offset) - 1
                return part.size != 0, -group(part), free if to_end else -free, offset

            order[:end] = sorted(order[:end], key=key)
        offset, align, niche, most = 0, 1, None, 0
        if prefix is not None:
            size, needed = prefix
            align = min(needed, pack) if pack else needed
            offset = up(size, align)
        offsets, sized, empty = [0] * len(parts), True, False
        for number in order:
            part = parts[number]
            needed = min(part.align, pack) if pack else part.align
            offset = up(offset, needed)
            align = max(align, needed)
            offsets[number] = offset
            if part.niche is not None:
                free = part.niche.free()
                if free > most or to_end and free == most:
                    niche, most = Niche(offset + part.niche.offset, part.niche.scalar), free
            offset += part.size
            sized, empty = sized and part.sized, empty or part.empty
        if repr is not None and repr.align:
            align = max(align, repr.align)
        size = up(offset, align) if sized else offset
        found = Layout(None, size, align, MEMORY, tuple(offsets), niche, sized, empty)
        found.order = tuple(order)
        if sized:
            found.form = self.form_of(parts, offsets, size, align) if prefix is None else MEMORY
        return found

    def form_of(self, parts, offsets, size, align):
        if not size:
            return NONE
        some = [(offsets[n], p) for n, p in enumerate(parts) if p.size]
        if len(some) == 1:
            offset, part = some[0]
            if not offset and part.size == size and part.align == align:
                return part.form
        elif len(some) == 2:
            some.sort(key=lambda s: s[0])
            (first, a), (second, b) = some
            if a.form[0] == b.form[0] == "scalar":
                a, b = a.form[1], b.form[1]
                offset = _pair_offset(a, b)
                most = max(_scalar_align(a), _scalar_align(b))
                if not first and second == offset and align == most and size == up(offset + b.size, most):
                    return "pair", a, b
        return MEMORY

    def definition(self, type):
        item = type.item
        repr = representation(item)
        if item.kind == "enum":
            return self.enum(type, item, repr)
        interface = item.crate.interface
        if interface is not None and repr.c and item.kind == "struct":
            types = self.field_types(type)
            record = interface.record(item, types[0] if types else None)
            if record is not None:
                offsets = tuple([record.offsets.get(f.name) for f in item.node.fields])
                size, align = record.size, record.align
                if size is None:  # Only the head is known.
                    size, align = self.of(types[0]).size, self.of(types[0]).align
                found = Layout(type, size, align, MEMORY, offsets)
                found.rest = record.rest
                return found
        parts = [self.of(t) for t in self.field_types(type)]
        if repr.c and item.kind == "struct":
            interface = object_interface(item)
            if interface is not None:
                return self.object(type, interface.object_record(), parts)
        if item.kind == "union":
            align = max([min(p.align, repr.packed) if repr.packed else p.align for p in parts], default=1)
            align = max(align, repr.align or 1)
            size = up(max([p.size for p in parts], default=0), align)
            some = [p for p in parts if p.size]
            form = MEMORY if size else NONE
            if some and not repr.packed and all(p.size == size and p.align == align for p in some):
                first = _loose_form(some[0].form)
                if all(self.same_form(first, p.form) for p in some):
                    form = first
            return Layout(type, size, align, form, (0,) * len(parts))
        if repr.simd:
            array = parts[0]
            element = self.of(self.field_types(type)[0].args[0]) if len(parts) == 1 else parts[0]
            count = array.size // element.size if len(parts) == 1 else len(parts)
            size = element.size * count
            align = 1 << (size - 1).bit_length()
            size = up(size, align)
            return Layout(type, size, align, ("vector", element.form[1], count), (0,))
        found = self.struct(parts, repr, bool(parts) and self.can_unsize(item))
        if item is self.program.lang.get("unsafe_cell"):
            found.form, found.niche = _loose_form(found.form), None
        low, high = (self.limit(item, "rustc_layout_scalar_valid_range_" + n) for n in ("start", "end"))
        if (low is not None or high is not None) and found.form[0] in ("scalar", "pair"):
            scalar = found.form[1]
            scalar = scalar.within(low or 0, high if high is not None else scalar.high)
            found.form, found.niche = (found.form[0], scalar, *found.form[2:]), _niche(0, scalar)
        return found

    @staticmethod
    def limit(item, name):
        for attribute in item.attributes.get(name):
            return _number(attribute.tokens[0].items[0])
        return None

    @staticmethod
    def same_form(a, b):
        return a[0] == b[0] and a[0] in ("scalar", "pair") and all(x.same(y) for x, y in zip(a[1:], b[1:]))

    def can_unsize(self, item):
        """Whether the last field is unsized for some arguments."""
        found = item.__dict__.get("unsizing")
        if found is None:
            from .inference import environment_of
            last = fields(item)[-1].type
            found = last.kind in ("str", "slice", "dyn", "foreign") or last.kind in (
                "param", "projection", "adt", "tuple") and Engine(self.program, environment_of(item)).holds(
                self.program.lang["sized"], last) is False
            item.__dict__["unsizing"] = found
        return found

    # Enums

    def enum(self, type, item, repr):
        known = variants(item)
        parts = [[self.of(t) for t in self.field_types(type, v)] for v in known]

        def absent(of):
            return any(p.empty for p in of) and all(p.sized and not p.size and p.align == 1 for p in of)

        fixed = repr.c or repr.integer is not None
        present = [n for n, p in enumerate(parts) if repr.c or not absent(p)]
        if len(present) < 2 and not fixed:
            if not present:
                found = Layout(type, 0, 1, NONE, empty=True)
                found.variants = [self.struct(p, repr, False) for p in parts]
                return found
            found = self.struct(parts[present[0]], repr, False)
            found.single = present[0]
            whole = Layout(type, found.size, found.align, found.form, (), found.niche, True, found.empty)
            whole.single = present[0]
            whole.variants = [found if n == present[0] else self.struct(p, repr, False) for n, p in enumerate(parts)]
            return whole
        from .evaluation import discriminants
        values = discriminants(item)
        tagged = self.tagged(type, parts, repr, values)
        if fixed or len(parts) < 2:
            return tagged
        other = self.niched(type, parts, repr, absent)
        if other is None:
            return tagged
        a, b = (l.niche.free() if l.niche is not None else 0 for l in (tagged, other))
        return other if tagged.size > other.size or tagged.size == other.size and a < b else tagged

    def niched(self, type, parts, repr, absent):
        """Mark all variants but the largest with values that its field cannot have."""
        found = [self.struct(p, repr, False) for p in parts]
        align = max(l.align for l in found)
        largest = max(range(len(found)), key=lambda n: (found[n].size, n))
        others = [n for n in range(len(found)) if n != largest and not absent(parts[n])]
        niche = found[largest].niche
        if not others or niche is None:
            return None
        first, last = others[0], others[-1]
        reserved = niche.scalar.reserve(last - first + 1)
        if reserved is None:
            return None
        start, scalar = reserved
        size = up(found[largest].size, align)
        for number, part in enumerate(found):
            if number == largest or part.size <= niche.offset:
                continue
            after = up(niche.offset + niche.scalar.size, part.align)
            if after + part.size > size:
                return None
            part.offsets = tuple([o + after for o in part.offsets])
            part.form, part.size = MEMORY, part.size + after
        main = found[largest]
        form = MEMORY
        if size == main.size and align == main.align and all(not l.size for n, l in enumerate(found) if n != largest):
            if main.form[0] == "scalar":
                form = "scalar", scalar
            elif main.form[0] == "pair":
                form = ("pair", scalar, main.form[2].loose()) if not niche.offset else (
                    "pair", main.form[1].loose(), scalar)
        whole = Layout(type, size, align, form, (), _niche(niche.offset, scalar), True, all(l.empty for l in found))
        whole.variants, whole.tag = found, ("niche", niche.offset, scalar, largest, first, last, start)
        return whole

    def tagged(self, type, parts, repr, values):
        used = [v for v, p in zip(values, parts) if repr.c or not any(f.empty for f in p)] or [0]
        low, high = min(used), max(used)
        signed = low < 0
        if repr.integer is not None:
            bits, signed = BITS[repr.integer], repr.integer.startswith("i")
        else:
            bits = 32 if repr.c else 8
            while not (-(1 << bits - 1) <= low and high < 1 << bits - 1 if signed else high < 1 << bits):
                bits *= 2
        size, prefix = bits // 8, bits // 8
        if repr.c:
            prefix = max([prefix] + [f.align for p in parts for f in p])
        found = [self.struct(p, repr, False, (size, prefix)) for p in parts]
        align = max([prefix] + [l.align for l in found])
        start = 256
        for part, one in zip(parts, found):
            for number in one.order:
                if part[number].size or part[number].align > 1:
                    start = min(start, part[number].align)
                    break
        whole = up(max(l.size for l in found), align)
        if not fixed_tag(repr) and start <= 16 and start > size:
            wider = min(start, 8)
            if wider > size:
                for one in found:
                    one.offsets = tuple([wider if o <= size else o for o in one.offsets])
                    one.size = max(one.size, wider)
                size = wider
        bits = size * 8
        tag = Scalar("int", bits, signed, low & (1 << bits) - 1, high & (1 << bits) - 1)
        form = MEMORY
        if size == whole:
            form = "scalar", tag
        else:
            form = self.tagged_form(tag, parts, found, whole, align) or MEMORY
        layout = Layout(type, whole, align, form, (), _niche(0, tag), True, all(l.empty for l in found))
        layout.variants, layout.tag = found, ("tag", 0, tag, values)
        return layout

    def tagged_form(self, tag, parts, found, size, align):
        """A tag with one scalar beside it."""
        common, everywhere = None, True
        for part, one in zip(parts, found):
            some = [(f, o) for f, o in zip(part, one.offsets) if f.size]
            if not some:
                everywhere = False
                continue
            if len(some) > 1 or some[0][0].form[0] != "scalar":
                return None
            scalar, offset = some[0][0].form[1], some[0][1]
            everywhere = everywhere and scalar.low is not None
            if common is None:
                common = scalar, offset
                continue
            before, at = common
            if at != offset or before.bits != scalar.bits:
                return None
            if before.kind != scalar.kind:
                if "float" in (before.kind, scalar.kind):
                    return None
                common = (before if before.kind == "int" else scalar), offset
        if common is None:
            return None
        scalar, offset = common
        most = max(_scalar_align(tag), _scalar_align(scalar))
        if _pair_offset(tag, scalar) != offset or align != most or size != up(offset + scalar.size, most):
            return None
        return "pair", tag, scalar.within(0, (1 << scalar.bits) - 1) if everywhere else scalar.loose()


def fixed_tag(repr):
    return repr.c or repr.integer is not None
