"""C aggregate-layout records and target scalar layout helpers."""

from __future__ import annotations

from dataclasses import dataclass

from pcc.frontends.c.c_abi_layout import (
    CAbiScalarLayout, floating_scalar_layout, integer_scalar_layout,
    natural_record_layout, pointer_scalar_layout,
)
from pcc.ir.compat import ir_c as ir


@dataclass
class StructFieldLayout:
    name: object
    byte_offset: int
    semantic_ir_type: object
    decl_type: object
    is_bitfield: bool = False
    storage_byte_offset: int = 0
    storage_ir_type: object = None
    bit_offset: int = 0
    bit_width: int = 0
    is_unsigned: bool = False
    # A packed bit-field's exact byte window: storage_span bytes (when not a
    # power of two, accessed byte by byte) at alignment storage_align.
    storage_span: int = 0
    storage_align: int = 0
    # The member's own alignment when an attribute or specifier raises its type's.
    alignment: int = 0


@dataclass
class StructStorageSegment:
    kind: str
    byte_offset: int
    ir_type: object
    field_index: object = None
    bitfield_indices: tuple = ()


@dataclass
class BitFieldRef:
    container_ptr: object
    storage_ir_type: object
    bit_offset: int
    bit_width: int
    semantic_ir_type: object
    is_unsigned: bool
    storage_span: int = 0
    storage_align: int = 0

    @classmethod
    def for_layout(cls, container_ptr, layout):
        return cls(
            container_ptr=container_ptr,
            storage_ir_type=layout.storage_ir_type,
            bit_offset=layout.bit_offset,
            bit_width=layout.bit_width,
            semantic_ir_type=layout.semantic_ir_type,
            is_unsigned=layout.is_unsigned,
            storage_span=layout.storage_span,
            storage_align=layout.storage_align,
        )


def is_floating_ir_type(ir_type) -> bool:
    return isinstance(ir_type, (ir.HalfType, ir.FloatType, ir.DoubleType)) or str(ir_type) in ("x86_fp80", "fp128")


def floating_ir_width(ir_type):
    """Semantic format width; x87's 80 value bits occupy 16 ABI bytes."""
    spelling = str(ir_type)
    if spelling == "half": return 16
    if spelling == "float": return 32
    if spelling == "double": return 64
    if spelling == "x86_fp80": return 80
    if spelling == "fp128": return 128
    raise ValueError("not a floating type: " + spelling)


def complex_ir_type(element):
    """C11 6.2.5p13: a complex type is represented as two ``element`` values."""
    pair = ir.LiteralStructType([element, element])
    pair.is_complex = True
    return pair


def is_complex_ir_type(ir_type) -> bool:
    """True for a C complex type, which is a scalar and never a record."""
    return getattr(ir_type, "is_complex", False)


def complex_element_type(ir_type):
    return ir_type.elements[0]


def is_struct_ir_type(ir_type) -> bool:
    return (isinstance(ir_type, (ir.LiteralStructType, ir.IdentifiedStructType))
            and not is_complex_ir_type(ir_type))


def ir_type_align(ir_type):
    custom_align = getattr(ir_type, "custom_align", None)
    if custom_align is not None:
        return custom_align
    if isinstance(ir_type, ir.VoidType):
        return 1
    if isinstance(ir_type, ir.IntType):
        return integer_scalar_layout(ir_type.width).alignment
    if isinstance(ir_type, ir.HalfType):
        return floating_scalar_layout(16).alignment
    if isinstance(ir_type, ir.FloatType):
        return floating_scalar_layout(32).alignment
    if isinstance(ir_type, ir.DoubleType):
        return floating_scalar_layout(64).alignment
    if str(ir_type) in ("x86_fp80", "fp128"):
        return floating_scalar_layout(floating_ir_width(ir_type)).alignment
    if isinstance(ir_type, ir.PointerType):
        return pointer_scalar_layout().alignment
    if isinstance(ir_type, ir.ArrayType):
        return ir_type_align(ir_type.element)
    if is_complex_ir_type(ir_type):
        return ir_type_align(complex_element_type(ir_type))
    if is_struct_ir_type(ir_type):
        if not ir_type.elements:
            return 1
        return max(ir_type_align(element) for element in ir_type.elements)
    return 8


def ir_body_align(ir_type):
    """The alignment a backend derives from the IR type alone, without a record's C alignment."""
    if isinstance(ir_type, ir.ArrayType):
        return ir_body_align(ir_type.element)
    if is_struct_ir_type(ir_type):
        return max([1, *map(ir_body_align, ir_type.elements or ())])
    return ir_type_align(ir_type)


def _scalars(ir_type, offset):
    """The scalars of an IR type with the offsets a backend gives them."""
    if isinstance(ir_type, ir.ArrayType):
        for index in range(ir_type.count):
            yield from _scalars(ir_type.element, offset + index * ir_type_size(ir_type.element))
    elif is_struct_ir_type(ir_type) or is_complex_ir_type(ir_type):
        for element in ir_type.elements or ():
            alignment = ir_body_align(element)
            offset = (offset + alignment - 1) // alignment * alignment
            yield from _scalars(element, offset)
            offset += ir_type_size(element)
    else:
        yield offset, ir_type


def floating_union_body(members, size, alignment, by_eightbytes):
    """The IR members that make a backend pass a union in floating registers, or None.

    A call passes a union by the types of all its members. Where they are one
    floating type, each ABI passes the union as an array of it. The x86-64 SysV
    ABI decides for every eightbyte instead (``by_eightbytes``): one that no
    integer or pointer reaches goes in a vector register. Anything else is
    passed as integers or in memory, as a body of integers is.
    """
    if not 0 < size <= 32:  # At most the four doubles of a homogeneous aggregate.
        return None
    scalars = [scalar for member in members for scalar in _scalars(member, 0)]
    floating = [(offset, ir_type) for offset, ir_type in scalars
                if isinstance(ir_type, (ir.FloatType, ir.DoubleType, ir.X86FP80Type))]
    if not floating:
        return None
    first = floating[0][1]
    if len(floating) == len(scalars) and all(ir_type == first for _, ir_type in floating):
        count, rest = divmod(size, ir_type_size(first))
        if rest == 0 and alignment == ir_type_align(first):
            return [first] if count == 1 else [ir.ArrayType(first, count)]
    if not by_eightbytes or size > 16 or alignment < 4 or any(
            isinstance(ir_type, ir.X86FP80Type) for _, ir_type in floating):
        return None
    integers = {(offset + byte) // 8 for offset, ir_type in scalars if (offset, ir_type) not in floating
                for byte in range(ir_type_size(ir_type))}
    vectors = {offset // 8 for offset, _ in floating} - integers
    if not vectors:
        return None
    width, number, integer = (8, ir.DoubleType(), ir.IntType(64)) if alignment >= 8 else (
        4, ir.FloatType(), ir.IntType(32))
    return [number if offset // 8 in vectors else integer for offset in range(0, size, width)]


def ir_type_size(ir_type):
    custom_size = getattr(ir_type, "custom_size", None)
    if custom_size is not None:
        return custom_size
    if isinstance(ir_type, ir.IntType):
        return integer_scalar_layout(ir_type.width).size
    if isinstance(ir_type, ir.HalfType):
        return floating_scalar_layout(16).size
    if isinstance(ir_type, ir.FloatType):
        return floating_scalar_layout(32).size
    if isinstance(ir_type, ir.DoubleType):
        return floating_scalar_layout(64).size
    if str(ir_type) in ("x86_fp80", "fp128"):
        return floating_scalar_layout(floating_ir_width(ir_type)).size
    if isinstance(ir_type, ir.PointerType):
        return pointer_scalar_layout().size
    if isinstance(ir_type, ir.ArrayType):
        return int(ir_type.count) * ir_type_size(ir_type.element)
    if is_complex_ir_type(ir_type):
        return 2 * ir_type_size(complex_element_type(ir_type))
    if is_struct_ir_type(ir_type):
        return natural_record_layout(
            (CAbiScalarLayout(ir_type_size(element), ir_type_align(element))
             for element in ir_type.elements),
            record_alignment=ir_type_align(ir_type),
        ).size
    return 8
