"""The storage of base subobjects, Itanium C++ ABI 2.4.

The record of a class has the table pointer, unless the primary base holds it,
the primary base, the other nonempty bases, the members, and at last the
virtual bases, which a base subobject of this class does not contain. An empty
base has no field. It has the address of the object, unless that address has a
subobject of the same class already ([intro.object]/8). It then follows the
data before it, and a nonempty part moves on in the same way. The bytes that C
would not leave out for that are fields of their own.

What follows a base can start inside its tail padding if the base is no POD
for the purpose of layout. The C field of the base is then an array of the bytes
up to the end of its data, with its alignment, and an access goes through a
pointer to the class. So is the field of a base with virtual bases of its own.

Assignment to such a base must not touch its tail padding, which can hold a
member of another object. store() therefore copies the data alone.

A virtual base is never the primary one here, also if it has no data, which
differs from the ABI.
"""
from dataclasses import dataclass

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ReferenceType, array_type, unqualified

BASE_FIELD = "__pcc_cpp_base"
VIRTUAL_FIELD = "__pcc_cpp_virtual_base"
PADDING_FIELD = "__pcc_cpp_padding"
# Array elements whose empty subobjects are compared with those of the bases.
MAX_COMPARED_ELEMENTS = 64


def _element(dtype):
    dtype = unqualified(dtype)
    while array_type(dtype):
        dtype = unqualified(dtype.element)
    return dtype


def _pod_member(member, pod):
    from pcc.frontends.cpp.classes import is_class_type
    element = _element(member.dtype)
    return (not isinstance(element, ReferenceType) and getattr(member, "default_initializer_tokens", None) is None
            and (not is_class_type(element) or _pod(element, pod)))


def _pod(dtype, rule):
    """The answer of the one `rule` that the target has, which a complete class keeps."""
    owner = unqualified(dtype)
    if owner.definition.pod is not None:
        return owner.definition.pod
    found = rule(owner)
    if owner.complete:
        owner.definition.pod = found
    return found


def _pod_cxx03(dtype):
    """An aggregate of C++03 without a constructor, a copy assignment or a destructor of its own."""
    definition = unqualified(dtype).definition
    return (not definition.bases and not definition.dynamic and not definition.constructors.overloads
            and not definition.defaulted_copies and definition.destructor is None
            and definition.scope.names.get("operator=") is None
            and all(member.access == "public" and _pod_member(member, _pod_cxx03) for member in definition.members))


def trivial_default(definition):
    """Whether default-initialization of the class calls no constructor that does anything."""
    constructors = definition.constructors.overloads
    return not constructors or any(
        not constructor.parameters and getattr(constructor, "constructor_trivial", False)
        and not constructor.constructor_deleted for constructor in constructors)


def _pod_cxx11(dtype):
    """A trivial class of standard layout."""
    from pcc.frontends.cpp.implicit_members import copies_memory
    from pcc.frontends.cpp.inheritance import base_chain
    owner = unqualified(dtype)
    definition, bases = owner.definition, base_chain(owner)
    return (not definition.dynamic and trivial_default(definition)
            and (definition.destructor is None or bool(getattr(definition.destructor, "destructor_trivial", False)))
            and not (definition.members and any(unqualified(specifier.dtype) is _element(definition.members[0].dtype)
                                                for specifier in definition.bases))
            and len({member.access for member in definition.members}) <= 1
            and sum(bool(item.definition.members) for item in [owner, *bases]) <= 1
            and all(_pod_member(member, _pod_cxx11) for member in definition.members)
            and all(_pod(specifier.dtype, _pod_cxx11) for specifier in definition.bases)
            and copies_memory(definition, False) and copies_memory(definition, True))  # Last, as they ask all bases.


def pod_for_layout(dtype, types):
    """Whether the tail padding of the class stays unused. Apple's arm64 ABI and
    WebAssembly's ask for a POD of C++11."""
    return _pod(dtype, _pod_cxx11 if types.target_triple.startswith(("arm64-apple", "aarch64-apple", "wasm64-"))
                else _pod_cxx03)


@dataclass
class BaseStorage:
    """One base subobject in the record of a class, whose `name` is None if it is empty."""

    dtype: object
    name: str
    offset: int
    size: int  # Of the C field.
    alignment: int
    opaque: bool  # Whether the field is an array of bytes.
    virtual: bool


@dataclass
class Record:
    """The layout of a class without the alignment that the class itself requests."""

    bases: list  # The nonempty ones, which have a field.
    empty_bases: list
    members: list  # The offset of each member.
    bits: list  # (first bit, width) of each member that is a bit-field, else None.
    size: int
    alignment: int
    data_size: int  # The end of the data, where a member of a derived class can start.
    base_size: int  # The same without the virtual bases.
    base_alignment: int
    padding: dict  # The bytes in front of the C field at this position, or behind the last one.

    def __post_init__(self):
        # Each base by its class and whether it is virtual, but no empty one at the address of the object.
        self.places = {}
        for item in self.bases + self.empty_bases:
            if item.name is not None or item.offset:
                self.places.setdefault((id(item.dtype), item.virtual), item)


def ordered_bases(definition):
    """(index of the declaration, specifier) of the bases that are not virtual, the primary one first."""
    from pcc.frontends.cpp.virtual_functions import primary_base
    primary = primary_base(definition)
    found = [(index, specifier) for index, specifier in enumerate(definition.bases) if not specifier.virtual]
    return sorted(found, key=lambda item: item[1].dtype is not primary)


def record(dtype, types, coord):
    """The layout of a class that is no union."""
    owner = unqualified(dtype)
    definition = owner.definition
    if definition.record is not None:
        return definition.record
    from pcc.frontends.c.c_abi_layout import CAbiScalarLayout, pointer_scalar_layout
    from pcc.frontends.cpp import bit_fields
    from pcc.frontends.cpp.base_graph import virtual_bases
    from pcc.frontends.cpp.inheritance import is_empty_class
    from pcc.frontends.cpp.size_queries import limited, member_layout, object_layout
    from pcc.frontends.cpp.virtual_functions import owns_vptr
    direct = [specifier.dtype for _index, specifier in ordered_bases(definition)]
    shared = virtual_bases(owner)
    names = {id(specifier.dtype): BASE_FIELD + (str(index) if index else "")
             for index, specifier in ordered_bases(definition)}
    shared_names = {id(base): VIRTUAL_FIELD + str(index)
                    for index, base in enumerate([base for base in shared if not is_empty_class(base)])}
    declared = bit_fields.in_order(definition)

    def base_field(base):
        if not base.definition.bases and pod_for_layout(base, types):
            return limited(object_layout(base, types, coord), owner)
        found = record(base, types, coord)
        alignment = max(found.base_alignment, base.requested_alignment, base.empty_base_alignment)
        size = object_layout(base, types, coord).size if pod_for_layout(base, types) else found.base_size
        return limited(CAbiScalarLayout(size, alignment), owner)

    # Only the empty subobjects of a base can share an address with another part.
    compared = len(direct) + len(shared) > 1 or any(map(is_empty_class, direct + shared))
    occupied = set()

    def settled(part, start, step, complete=False):
        """The first offset from `start` on at which no empty subobject of the part meets one of its class."""
        if not compared:
            return start
        found = _empty_subobjects(part, types, coord, complete)
        while any([(id(item), start + place) in occupied for item, place in found]):
            start += step
        occupied.update([(id(item), start + place) for item, place in found])
        return start

    position = extent = 0  # The end of the data in bits, and that of all parts in bytes.
    fields, first_bits, bases, empty_bases = [], [], [], []

    def place(field, part=None, complete=False):
        nonlocal position, extent
        start, end = bit_fields.placed(field, position)
        moved = 0 if part is None else settled(part, start // 8, field.alignment, complete) * 8 - start
        fields.append(field)
        first_bits.append(start + moved)
        position = end + moved
        extent = max(extent, -(-position // 8))

    def place_base(base, virtual):
        nonlocal extent
        if not is_empty_class(base):
            name = (shared_names if virtual else names)[id(base)]
            bases.append(BaseStorage(base, name, len(fields), 0, 0, False, virtual))
            place(base_field(base), base)
            return
        layout = limited(object_layout(base, types, coord), owner)
        following = -(-position // (layout.alignment * 8)) * layout.alignment
        free = not compared or not any([(id(item), place) in occupied
                                        for item, place in _empty_subobjects(base, types, coord)])
        start = settled(base, 0 if free else following, layout.alignment)
        extent = max(extent, start + layout.size)
        empty_bases.append(BaseStorage(base, None, start, layout.size, layout.alignment, True, virtual))

    if owns_vptr(definition):
        place(limited(pointer_scalar_layout(), owner))
    for base in direct:
        place_base(base, False)
    before = len(fields)
    for member in declared:
        if member.bit_width or member.kind == "unnamed":
            place(bit_fields.storage(member, types, owner.pack_limit))
        else:
            place(limited(member_layout(member, types), owner), member.dtype, True)
    own, base_size = len(fields), extent
    for base in shared:
        place_base(base, True)
    alignment = max([field.alignment for field in fields], default=1)
    size = max(1, -(-extent // alignment) * alignment)
    offsets = [bit // 8 for bit in first_bits]
    starts = [*offsets, size]
    ends = [-(-(bit + (field.width if isinstance(field, bit_fields.Storage) else field.size * 8)) // 8)
            for bit, field in zip(first_bits, fields)]
    for item in bases:
        index, full = item.offset, object_layout(item.dtype, types, coord)
        item.offset, item.alignment = offsets[index], fields[index].alignment
        item.opaque = bool(virtual_bases(item.dtype)) or starts[index + 1] < item.offset + full.size
        item.size = fields[index].size if item.opaque else full.size
        ends[index] = item.offset + item.size
    padding, end = {}, 0
    for index, field in enumerate(fields):
        if not isinstance(field, bit_fields.Storage) and offsets[index] >= end + field.alignment:
            padding[index] = offsets[index] - end
        end = ends[index]
    if -(-end // alignment) * alignment < size and (fields or size > 1):
        padding[len(fields)] = max(extent, 1) - end
    places, bits = [], []
    for member, field, bit in zip(declared, fields[before:own], first_bits[before:own]):
        if member.kind != "unnamed":
            # A bit-field has the offset of its unit, whose bits count from there.
            start = bit // 8 if not member.bit_width else bit // (field.unit * 8) * field.unit
            places.append(start)
            bits.append((bit - start * 8, member.bit_width) if member.bit_width else None)
    result = Record(bases, empty_bases, places, bits, size, alignment, extent, base_size,
                    max([field.alignment for field in fields[:own]], default=1), padding)
    if owner.complete:
        definition.record = result
    return result


def data_size(dtype, types, coord):
    """The end of the data of the class, where a member of a derived class can start."""
    from pcc.frontends.cpp.size_queries import object_layout
    if unqualified(dtype).is_union or pod_for_layout(dtype, types):
        return object_layout(dtype, types, coord).size
    return record(dtype, types, coord).data_size


def storage(definition, base, *, virtual=False):
    """The BaseStorage of a direct or a virtual base, or None for an empty one at the address of the object."""
    found = record(definition.dtype, definition.layout_types, definition.dtype.coord)
    return found.places.get((id(unqualified(base)), bool(virtual)))


def base_fields_of(definition):
    """The class of each C field that holds a base as an object of its class."""
    if definition.dtype.is_union:
        return {}
    found = record(definition.dtype, definition.layout_types, definition.dtype.coord)
    return {item.name: item.dtype for item in found.bases if not item.opaque and not item.virtual}


def offset(definition, base, *, virtual=False):
    """The offset of a direct or a virtual base in an object of the class itself."""
    found = storage(definition, base, virtual=virtual)
    return 0 if found is None else found.offset


def base_fields(definition, *, virtual):
    """The C fields that hold the nonempty bases."""
    from pcc.frontends.cpp.classes import c_class_type
    coord, declarations = definition.dtype.coord, []
    for item in record(definition.dtype, definition.layout_types, coord).bases:
        if item.virtual != virtual:
            continue
        if not item.opaque:
            declarations.append(c_ast.Decl(item.name, [], [], [], c_class_type(item.name, item.dtype, coord),
                                           None, None, coord))
            continue
        dtype = c_ast.ArrayDecl(c_ast.TypeDecl(item.name, [], c_ast.IdentifierType(["unsigned", "char"], coord), coord),
                                c_ast.Constant("int", str(item.size), coord), [], coord)
        declarations.append(c_ast.Decl(item.name, [], [], [], dtype, None, None, coord, align=(
            c_ast.Alignas(c_ast.Constant("int", str(item.alignment), coord), coord),)))
    return declarations


def with_padding(definition, declarations):
    """The C fields of a class with those that stand for the bytes C would leave out."""
    coord, result = definition.dtype.coord, list(declarations)
    padding = record(definition.dtype, definition.layout_types, coord).padding
    for position in sorted(padding, reverse=True):
        name = PADDING_FIELD + str(position)
        dtype = c_ast.ArrayDecl(c_ast.TypeDecl(name, [], c_ast.IdentifierType(["unsigned", "char"], coord), coord),
                                c_ast.Constant("int", str(padding[position]), coord), [], coord)
        result.insert(position, c_ast.Decl(name, [], [], [], dtype, None, None, coord))
    return result


def base_address(item, record_node, operator, dtype, coord):
    """The address of the base that `item` describes in the object `record_node`."""
    from pcc.frontends.cpp.classes import c_class_type
    if item.name is None:
        pointer = record_node if operator == "->" else c_ast.UnaryOp("&", record_node, coord)
        byte = c_ast.PtrDecl([], c_ast.TypeDecl(None, [], c_ast.IdentifierType(["char"], coord), coord), coord)
        address = c_ast.BinaryOp("+", c_ast.Cast(c_ast.Typename(None, [], byte, coord), pointer, coord),
                                 c_ast.Constant("int", str(item.offset), coord), coord)
        return c_ast.Cast(c_ast.Typename(None, [], c_ast.PtrDecl([], c_class_type(None, dtype, coord), coord), coord),
                          address, coord)
    address = c_ast.UnaryOp("&", c_ast.StructRef(record_node, operator, c_ast.ID(item.name, coord), coord), coord)
    if not item.opaque:
        return address
    pointer = c_ast.PtrDecl([], c_class_type(None, dtype, coord), coord)
    return c_ast.Cast(c_ast.Typename(None, [], pointer, coord), address, coord)


def _empty_subobjects(dtype, types, coord, complete=False):
    """The (class, offset) of the empty subobjects of `dtype`. A `complete` object has its virtual bases too."""
    from pcc.frontends.cpp.base_graph import virtual_bases
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.inheritance import is_empty_class
    from pcc.frontends.cpp.size_queries import object_layout
    dtype = unqualified(dtype)
    if array_type(dtype):
        found = _empty_subobjects(dtype.element, types, coord, complete)
        size = object_layout(dtype.element, types, coord).size if found else 0
        return [(item, index * size + place) for index in range(min(dtype.bound or 0, MAX_COMPARED_ELEMENTS))
                for item, place in found]
    if not is_class_type(dtype) or isinstance(dtype, ReferenceType):
        return []
    definition = dtype.definition
    found = definition.empty_subobjects
    if found is None:
        found = [(dtype, 0)] if is_empty_class(dtype) else []
        offsets = [0] * len(definition.members) if dtype.is_union else record(dtype, types, coord).members
        parts = [(specifier.dtype, offset(definition, specifier.dtype), False)
                 for specifier in definition.bases if not specifier.virtual]
        parts += [(member.dtype, start, True) for member, start in zip(definition.members, offsets)]
        for part, start, whole in parts:
            found += [(item, start + place) for item, place in _empty_subobjects(part, types, coord, whole)]
        if dtype.complete:
            definition.empty_subobjects = found
    if complete and definition.bases:
        for shared in virtual_bases(dtype):
            start = offset(definition, shared, virtual=True)
            found = found + [(item, start + place) for item, place in _empty_subobjects(shared, types, coord)]
    return found


def overlaps(dtype, types, coord):
    """Whether an object of this class can have foreign data in its tail padding."""
    from pcc.frontends.cpp.inheritance import is_empty_class
    from pcc.frontends.cpp.size_queries import object_layout
    owner = unqualified(dtype)
    return (not owner.is_final and not is_empty_class(owner) and not owner.is_union
            and data_size(owner, types, coord) < object_layout(owner, types, coord).size)


def store(parser, dtype, target, value, coord):
    """The address of `target` after the data of `value` is copied to it. `value` is evaluated first."""
    from pcc.frontends.cpp.types import PointerType
    stored = parser._fresh_projection_name("__pcc_cpp_assigned_")
    pointer = parser._fresh_projection_name("__pcc_cpp_assigned_to_")
    address = (target.expr if isinstance(target, c_ast.UnaryOp) and target.op == "*"
               else c_ast.UnaryOp("&", target, coord))
    named = c_ast.ID(pointer, coord)
    copy = c_ast.FuncCall(c_ast.ID("__builtin_memcpy", coord), c_ast.ExprList([
        named, c_ast.UnaryOp("&", c_ast.ID(stored, coord), coord),
        c_ast.Constant("int", str(data_size(dtype, parser.types, coord)), coord)], coord), coord)
    return c_ast.StmtExpr(c_ast.Compound([
        parser._decl(stored, unqualified(dtype), coord, value),
        parser._decl(pointer, PointerType(dtype), coord, address), copy, named], coord), coord)
