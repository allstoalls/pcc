"""How pcc IR values map to WebAssembly values in the owned wasm64 ABI.

A pointer is an i64 and a narrow integer is a zero-extended i32. An aggregate
of at most ``MAX_LEAVES`` scalars travels as that many separate values; a
larger one lives in linear memory and travels as its address, with a hidden
first parameter for a result. A variadic callee takes one more i64: the address
of its unnamed arguments, each in a slot of eight aligned bytes.
"""

from __future__ import annotations

from . import BackendUnavailable
from .self_backend_ir import TypeDesc, _align_to
from .wasm64_encode import F32, F64, I32, I64

MAX_LEAVES = 16
VARIADIC_SLOT = 8

POINTER = TypeDesc("ptr")
INT1 = TypeDesc("int", 1)
INT8 = TypeDesc("int", 8)
INT32 = TypeDesc("int", 32)
INT64 = TypeDesc("int", 64)


def is_aggregate(type_desc: TypeDesc) -> bool:
    return type_desc.is_array or type_desc.is_struct


def scalar_code(type_desc: TypeDesc) -> int:
    if type_desc.is_ptr:
        return I64
    if type_desc.is_int:
        if type_desc.width <= 32:
            return I32
        if type_desc.width <= 64:
            return I64
    if type_desc.is_fp:
        if type_desc.width == 32:
            return F32
        if type_desc.width == 64:
            return F64
    raise BackendUnavailable("wasm64 has no scalar for " + type_desc.describe())


def _leaf_count(type_desc: TypeDesc) -> int:
    """Number of scalars, or ``MAX_LEAVES + 1`` as soon as it is exceeded."""
    if type_desc.is_array:
        if type_desc.count == 0:
            return 0
        assert type_desc.elem is not None
        each = _leaf_count(type_desc.elem)
        if each * type_desc.count > MAX_LEAVES:
            return MAX_LEAVES + 1
        return each * type_desc.count
    if type_desc.is_struct:
        total = 0
        for member in type_desc.fields:
            total += _leaf_count(member)
            if total > MAX_LEAVES:
                return MAX_LEAVES + 1
        return total
    if type_desc.is_int and type_desc.width > 64 or type_desc.is_fp and type_desc.width > 64:
        return MAX_LEAVES + 1
    return 1


def _append_leaves(type_desc: TypeDesc, offset: int, out: list[tuple[int, TypeDesc]]) -> None:
    if type_desc.is_array:
        assert type_desc.elem is not None
        stride = _align_to(type_desc.elem.slot_size, type_desc.elem.align)
        for index in range(type_desc.count):
            _append_leaves(type_desc.elem, offset + index * stride, out)
        return
    if type_desc.is_struct:
        for index, member in enumerate(type_desc.fields):
            _append_leaves(member, offset + type_desc.field_offset(index), out)
        return
    out.append((offset, type_desc))


class TypeLayouts:
    """Memoized leaf lists; one instance lives as long as one module."""

    def __init__(self) -> None:
        self._leaves: dict[TypeDesc, list[tuple[int, TypeDesc]] | None] = {}

    def leaves(self, type_desc: TypeDesc) -> list[tuple[int, TypeDesc]] | None:
        """``(byte offset, scalar type)`` in order, or None for a memory value."""
        if type_desc in self._leaves:
            return self._leaves[type_desc]
        result: list[tuple[int, TypeDesc]] | None = None
        if _leaf_count(type_desc) <= MAX_LEAVES:
            result = []
            _append_leaves(type_desc, 0, result)
        self._leaves[type_desc] = result
        return result

    def in_memory(self, type_desc: TypeDesc) -> bool:
        return is_aggregate(type_desc) and self.leaves(type_desc) is None

    def signature(
        self, ret_type: TypeDesc, arg_types: list[TypeDesc], variadic: bool,
    ) -> tuple[tuple[int, ...], tuple[int, ...]]:
        params: list[int] = []
        results: list[int] = []
        if not ret_type.is_void:
            leaves = self.leaves(ret_type)
            if leaves is None:
                params.append(I64)
            else:
                for _offset, leaf in leaves:
                    results.append(scalar_code(leaf))
        for arg_type in arg_types:
            leaves = self.leaves(arg_type)
            if leaves is None:
                params.append(I64)
            else:
                for _offset, leaf in leaves:
                    params.append(scalar_code(leaf))
        if variadic:
            params.append(I64)
        return tuple(params), tuple(results)
