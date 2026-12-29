"""The storage of base subobjects, Itanium C++ ABI 2.4.

The record of a class has the table pointer, unless the primary base holds it,
the primary base, the other nonempty bases, the members, and at last the
virtual bases, which a base subobject of this class does not contain. An empty
base has the address of the object.

What follows a base can start inside its tail padding if the base is no POD
for the purpose of layout. The C field of the base is then an array of the bytes
up to the end of its data, with its alignment, and an access goes through a
pointer to the class. So is the field of a base with virtual bases of its own.

Assignment to such a base must not touch its tail padding, which can hold a
member of another object. store() therefore copies the data alone.

A virtual base is never the primary one here, also if it has no data, which
differs from the ABI. An empty subobject that would need another address than
the first possible one is diagnosed.
"""
from dataclasses import dataclass

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ReferenceType, array_type, unqualified

BASE_FIELD = "__pcc_cpp_base"
VIRTUAL_FIELD = "__pcc_cpp_virtual_base"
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
            and (not is_class_type(element) or pod(element)))


def _pod_cxx03(dtype):
    """An aggregate of C++03 without a constructor, a copy assignment or a destructor of its own."""
    definition = unqualified(dtype).definition
    return (not definition.bases and not definition.dynamic and not definition.constructors.overloads
            and not definition.defaulted_copies and definition.destructor is None
            and definition.scope.names.get("operator=") is None
            and all(member.access == "public" and _pod_member(member, _pod_cxx03) for member in definition.members))


def _trivial_default(definition):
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
    return (not definition.dynamic and _trivial_default(definition)
            and (definition.destructor is None or bool(getattr(definition.destructor, "destructor_trivial", False)))
            and copies_memory(definition, False) and copies_memory(definition, True)
            and len({member.access for member in definition.members}) <= 1
            and sum(bool(item.definition.members) for item in [owner, *bases]) <= 1
            and all(_pod_member(member, _pod_cxx11) for member in definition.members)
            and all(_pod_cxx11(specifier.dtype) for specifier in definition.bases))


def pod_for_layout(dtype, types):
    """Whether the tail padding of the class stays unused. Apple's arm64 ABI and
    WebAssembly's ask for a POD of C++11."""
    return (_pod_cxx11 if types.target_triple.startswith(("arm64-apple", "aarch64-apple", "wasm64-"))
            else _pod_cxx03)(dtype)


@dataclass
class BaseStorage:
    """One nonempty base subobject in the record of a class."""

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

    bases: list
    members: list  # The offset of each member.
    bits: list  # (first bit, width) of each member that is a bit-field, else None.
    size: int
    alignment: int
    data_size: int  # The end of the data, where a member of a derived class can start.
    base_size: int  # The same without the virtual bases.
    base_alignment: int


def ordered_bases(definition):
    """(index of the declaration, specifier) of the bases that are not virtual, the primary one first."""
    from pcc.frontends.cpp.virtual_functions import primary_base
    primary = primary_base(definition)
    found = [(index, specifier) for index, specifier in enumerate(definition.bases) if not specifier.virtual]
    return sorted(found, key=lambda item: item[1].dtype is not primary)


def record(dtype, types, coord):
    """The layout of a class that is no union."""
    from pcc.frontends.c.c_abi_layout import CAbiScalarLayout, pointer_scalar_layout
    from pcc.frontends.cpp import bit_fields
    from pcc.frontends.cpp.base_graph import virtual_bases
    from pcc.frontends.cpp.inheritance import is_empty_class
    from pcc.frontends.cpp.size_queries import member_layout, object_layout
    from pcc.frontends.cpp.virtual_functions import owns_vptr
    owner = unqualified(dtype)
    definition = owner.definition
    if definition.record is not None:
        return definition.record
    inner = [(BASE_FIELD + (str(index) if index else ""), specifier.dtype)
             for index, specifier in ordered_bases(definition) if not is_empty_class(specifier.dtype)]
    outer = [(VIRTUAL_FIELD + str(index), base) for index, base in enumerate(virtual_bases(owner))
             if not is_empty_class(base)]
    declared = bit_fields.in_order(definition)
    members = [bit_fields.storage(member, types) if member.bit_width or member.kind == "unnamed"
               else member_layout(member, types) for member in declared]

    def base_field(base):
        if not base.definition.bases and pod_for_layout(base, types):
            return object_layout(base, types, coord)
        found = record(base, types, coord)
        alignment = max(found.base_alignment, base.requested_alignment, base.empty_base_alignment)
        size = object_layout(base, types, coord).size if pod_for_layout(base, types) else found.base_size
        return CAbiScalarLayout(size, alignment)
    first = [pointer_scalar_layout()] if owns_vptr(definition) else []
    own = [*first, *[base_field(base) for _name, base in inner], *members]
    fields = [*own, *[base_field(base) for _name, base in outer]]
    first_bits, last_bits, end = bit_fields.laid_out(fields)
    offsets, ends = [bit // 8 for bit in first_bits], [-(-bit // 8) for bit in last_bits]
    alignment = max([field.alignment for field in fields], default=1)
    size = max(1, -(-end // (alignment * 8)) * alignment)
    starts = [*offsets, size]
    bases = []
    for position, (name, base) in [*enumerate(inner, len(first)), *enumerate(outer, len(own))]:
        full = object_layout(base, types, coord)
        opaque = bool(virtual_bases(base)) or starts[position + 1] < offsets[position] + full.size
        bases.append(BaseStorage(base, name, offsets[position], fields[position].size if opaque else full.size,
                                 fields[position].alignment, opaque, position >= len(own)))
    places, bits = [], []
    for member, field, bit in zip(declared, members, first_bits[len(own) - len(members):]):
        if member.kind != "unnamed":
            # A bit-field has the offset of its unit, whose bits count from there.
            start = bit // 8 if not member.bit_width else bit // (field.unit * 8) * field.unit
            places.append(start)
            bits.append((bit - start * 8, member.bit_width) if member.bit_width else None)
    result = Record(bases, places, bits, size, alignment, max(ends, default=0), max(ends[:len(own)], default=0),
                    max([field.alignment for field in own], default=1))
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
    """The BaseStorage of a direct or a virtual base, or None for an empty one."""
    base = unqualified(base)
    found = record(definition.dtype, definition.layout_types, definition.dtype.coord)
    return next((item for item in found.bases if item.dtype is base and item.virtual == virtual), None)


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


def base_address(item, record_node, operator, dtype, coord):
    """The address of the base that `item` describes in the object `record_node`."""
    from pcc.frontends.cpp.classes import c_class_type
    address = c_ast.UnaryOp("&", c_ast.StructRef(record_node, operator, c_ast.ID(item.name, coord), coord), coord)
    if not item.opaque:
        return address
    pointer = c_ast.PtrDecl([], c_class_type(None, dtype, coord), coord)
    return c_ast.Cast(c_ast.Typename(None, [], pointer, coord), address, coord)


def _empty_subobjects(dtype, types, coord, found, base):
    """Add the (class, offset) of the empty subobjects of `dtype` at the offset `base` to `found`."""
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.inheritance import is_empty_class
    from pcc.frontends.cpp.size_queries import object_layout
    dtype = unqualified(dtype)
    if array_type(dtype):
        size = object_layout(dtype.element, types, coord).size
        for index in range(min(dtype.bound or 0, MAX_COMPARED_ELEMENTS)):
            _empty_subobjects(dtype.element, types, coord, found, base + index * size)
        return
    if not is_class_type(dtype) or isinstance(dtype, ReferenceType):
        return
    if is_empty_class(dtype):
        found.append((dtype, base))
    definition = dtype.definition
    for specifier in definition.bases:
        if not specifier.virtual:
            _empty_subobjects(specifier.dtype, types, coord, found, base + offset(definition, specifier.dtype))
    offsets = [0] * len(definition.members) if dtype.is_union else record(dtype, types, coord).members
    for member, start in zip(definition.members, offsets):
        _empty_subobjects(member.dtype, types, coord, found, base + start)


def check_empty_subobjects(definition):
    """[intro.object]/8: two subobjects of one empty class have different addresses."""
    from pcc.frontends.cpp.base_graph import virtual_bases
    from pcc.frontends.cpp.inheritance import is_empty_class
    types, coord = definition.layout_types, definition.dtype.coord
    owner = definition.dtype
    if not any([is_empty_class(specifier.dtype) for specifier in definition.bases]) and len(definition.bases) < 2:
        return
    seen, laid_out = [], record(owner, types, coord)
    parts = [(specifier.dtype, offset(definition, specifier.dtype)) for specifier in definition.bases
             if not specifier.virtual]
    parts += [(member.dtype, start) for member, start in zip(definition.members, laid_out.members)]
    parts += [(base, offset(definition, base, virtual=True)) for base in virtual_bases(owner)]
    for dtype, start in parts:
        found = []
        _empty_subobjects(dtype, types, coord, found, start)
        if any([item is empty and place == at for item, place in seen for empty, at in found]):
            raise CppDiagnostic("cpp.unsupported.base-classes",
                                "two subobjects of an empty class at one address are not implemented", coord)
        seen.extend(found)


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
