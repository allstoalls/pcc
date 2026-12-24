"""Fail-closed specialization of the real described-layout visitor.

This is a deliberately narrow source bridge, not a general translation of
all GC operations. It recognizes the actual descriptor validator, private
binding and visitor, then projects the callback trace for validated immutable
FIXED geometry (zero stride, repeat count and element-reference count). Under
those premises total == fixed_refs and cursor < total excludes the repeated
branch. A positive remaining budget corresponds to examined < limit.

Read is the immutable descriptor's aligned word read; offset values are
nonnegative and within the owner by the validator premise. The callback
must preserve descriptor metadata. The trace models address and role only;
return/status, allocator publication, graph barriers, callback execution,
interior-pointer representation and lifetime are NOT proved here.

Changing any executable statement or ABI constant fails extraction until the
specialization is reviewed anew. Docstrings and formatting have no effect.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

SOURCE = Path(__file__).resolve().parents[1] / "runtime/py/freestanding_gc_described_layout.py"
CONSTANTS = {
    "_DESC_VERSION": 1, "_DESC_HEADER_BYTES": 40,
    "_OBJECT_DESCRIPTOR_OFFSET": 16, "_OBJECT_REPEAT_COUNT_OFFSET": 24,
    "_OBJECT_FIELDS_OFFSET": 32, "_MAX_I64": 9223372036854775807,
}

# Audited exact operational shape of the entire descriptor module.
# Repeated geometry and the callback's effects are explicitly outside the
# specialization; their source is still locked to reject unknown changes.
EXPECTED = r"""from pcc import i64
from pcc.extern import c_abi_export
from pcc.unsafe import call_void_ptr_i64_ptr, load_i64, load_ptr, ptr_add, ptr_is_null, store_i64, store_ptr
__pcc_freestanding__ = True
_DESC_VERSION = 1
_DESC_HEADER_BYTES = 40
_OBJECT_DESCRIPTOR_OFFSET = 16
_OBJECT_REPEAT_COUNT_OFFSET = 24
_OBJECT_FIELDS_OFFSET = 32
_MAX_I64 = 9223372036854775807

@c_abi_export('pcc_gc_described_extent')
def pcc_gc_described_extent(descriptor, descriptor_bytes: i64, repeat_count: i64) -> i64:
    if ptr_is_null(descriptor) != 0 or descriptor_bytes < _DESC_HEADER_BYTES:
        return -1
    if descriptor_bytes % 8 != 0 or repeat_count < 0:
        return -1
    if load_i64(descriptor, 0) != _DESC_VERSION:
        return -1
    prefix: i64 = load_i64(descriptor, 8)
    stride: i64 = load_i64(descriptor, 16)
    fixed_refs: i64 = load_i64(descriptor, 24)
    element_refs: i64 = load_i64(descriptor, 32)
    if prefix < _OBJECT_FIELDS_OFFSET or stride < 0 or fixed_refs < 0 or (element_refs < 0):
        return -1
    available: i64 = (descriptor_bytes - _DESC_HEADER_BYTES) // 8
    if fixed_refs > available or element_refs != available - fixed_refs:
        return -1
    if stride == 0:
        if repeat_count != 0 or element_refs != 0:
            return -1
    elif repeat_count > (_MAX_I64 - prefix) // stride:
        return -1
    if element_refs != 0 and (prefix % 8 != 0 or stride % 8 != 0):
        return -1
    if fixed_refs > (prefix - _OBJECT_FIELDS_OFFSET) // 8 or element_refs > stride // 8:
        return -1
    previous: i64 = _OBJECT_FIELDS_OFFSET - 8
    index: i64 = 0
    while index < fixed_refs:
        offset: i64 = load_i64(descriptor, _DESC_HEADER_BYTES + index * 8)
        if offset < _OBJECT_FIELDS_OFFSET or offset > prefix - 8 or offset % 8 != 0 or (offset <= previous):
            return -1
        previous = offset
        index = index + 1
    previous = -8
    index = 0
    while index < element_refs:
        offset = load_i64(descriptor, _DESC_HEADER_BYTES + (fixed_refs + index) * 8)
        if offset < 0 or offset > stride - 8 or offset % 8 != 0 or (offset <= previous):
            return -1
        previous = offset
        index = index + 1
    return prefix + stride * repeat_count

@c_abi_export('pcc_gc_described_slot_count')
def pcc_gc_described_slot_count(descriptor, descriptor_bytes: i64, repeat_count: i64) -> i64:
    if pcc_gc_described_extent(descriptor, descriptor_bytes, repeat_count) < 0:
        return -1
    return load_i64(descriptor, 24) + load_i64(descriptor, 32) * repeat_count

@c_abi_export('pcc_gc_described_slot_offset')
def pcc_gc_described_slot_offset(descriptor, descriptor_bytes: i64, repeat_count: i64, ordinal: i64) -> i64:
    count: i64 = pcc_gc_described_slot_count(descriptor, descriptor_bytes, repeat_count)
    if ordinal < 0 or ordinal >= count:
        return -1
    fixed_refs: i64 = load_i64(descriptor, 24)
    if ordinal < fixed_refs:
        return load_i64(descriptor, _DESC_HEADER_BYTES + ordinal * 8)
    element_refs: i64 = load_i64(descriptor, 32)
    remaining: i64 = ordinal - fixed_refs
    element: i64 = remaining // element_refs
    ref: i64 = remaining % element_refs
    return load_i64(descriptor, 8) + element * load_i64(descriptor, 16) + load_i64(descriptor, _DESC_HEADER_BYTES + (fixed_refs + ref) * 8)

@c_abi_export('pcc_gc_described_initialize_private')
def pcc_gc_described_initialize_private(owner, allocation_extent: i64, descriptor, descriptor_bytes: i64, repeat_count: i64) -> i64:
    if ptr_is_null(owner) != 0 or allocation_extent < _OBJECT_FIELDS_OFFSET:
        return 0
    if pcc_gc_described_extent(descriptor, descriptor_bytes, repeat_count) != allocation_extent:
        return 0
    if ptr_is_null(load_ptr(owner, _OBJECT_DESCRIPTOR_OFFSET)) == 0 or load_i64(owner, _OBJECT_REPEAT_COUNT_OFFSET) != 0:
        return 0
    store_i64(owner, _OBJECT_REPEAT_COUNT_OFFSET, repeat_count)
    store_ptr(owner, _OBJECT_DESCRIPTOR_OFFSET, descriptor)
    return 1

@c_abi_export('pcc_gc_described_visit_slots_slice')
def pcc_gc_described_visit_slots_slice(owner, cursor: i64, limit: i64, visitor, context, state_out) -> i64:
    if ptr_is_null(state_out) != 0:
        return 0
    store_i64(state_out, 0, -1)
    store_i64(state_out, 8, 0)
    if ptr_is_null(owner) != 0 or ptr_is_null(visitor) != 0 or cursor < 0 or (limit <= 0):
        return 0
    descriptor = load_ptr(owner, _OBJECT_DESCRIPTOR_OFFSET)
    if ptr_is_null(descriptor) != 0:
        return 0
    repeats: i64 = load_i64(owner, _OBJECT_REPEAT_COUNT_OFFSET)
    prefix: i64 = load_i64(descriptor, 8)
    stride: i64 = load_i64(descriptor, 16)
    fixed_refs: i64 = load_i64(descriptor, 24)
    element_refs: i64 = load_i64(descriptor, 32)
    total: i64 = fixed_refs + element_refs * repeats
    examined: i64 = 0
    while cursor < total and examined < limit:
        offset: i64 = 0
        if cursor < fixed_refs:
            offset = load_i64(descriptor, _DESC_HEADER_BYTES + cursor * 8)
        else:
            remaining: i64 = cursor - fixed_refs
            element: i64 = remaining // element_refs
            ref: i64 = remaining % element_refs
            offset = prefix + element * stride + load_i64(descriptor, _DESC_HEADER_BYTES + (fixed_refs + ref) * 8)
        call_void_ptr_i64_ptr(visitor, ptr_add(owner, offset), 1, context)
        cursor = cursor + 1
        examined = examined + 1
    if cursor < total:
        store_i64(state_out, 0, cursor)
    store_i64(state_out, 8, examined)
    return 1"""


def _normalized(tree):
    # Only inert docstrings/comments/formatting are ignored. In particular no
    # unexpected top-level import, assignment or callback can enter the model.
    for node in [tree, *[item for item in tree.body if isinstance(item, ast.FunctionDef)]]:
        if ast.get_docstring(node) is not None:
            node.body = node.body[1:]
    return tree


def translate(source=SOURCE):
    tree = _normalized(ast.parse(Path(source).read_text(encoding="utf-8")))
    expected = _normalized(ast.parse(EXPECTED))
    if ast.dump(tree, include_attributes=False) != ast.dump(expected, include_attributes=False):
        raise ValueError("unsupported described-layout source; review the fixed visitor specialization")
    visitor, = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                and node.name == "pcc_gc_described_visit_slots_slice"]
    loop, = [node for node in visitor.body if isinstance(node, ast.While)]
    # Read the fixed-branch offset expression, callback role, loop guard and
    # cursor advance from the recognized source rather than a second formula.
    fixed_read = loop.body[1].body[0].value.args[1]
    address = ast.unparse(fixed_read).replace("_DESC_HEADER_BYTES", str(CONSTANTS["_DESC_HEADER_BYTES"]))
    role = loop.body[2].value.args[2].value
    bound = ast.unparse(loop.test.values[0])
    next_cursor = ast.unparse(loop.body[3].value)
    return f'''\
"""Fixed-only callback trace, extracted from the described-layout visitor.

Written by ``python -m pcc.proof.extract_described_fixed``. Do not edit.
Premises and limits are in that extractor; this is not a GC lifetime proof.
"""
from __future__ import annotations
from pcc.proof.memory import At, Field, Slot
from pcc.proof.prelude import Cons, List, Nil
from pcc.proof.runtime import Fn, Nat, nonneg


def fixed_visit(read: Fn[Nat, Nat], owner: Nat, total: Nat, cursor: Nat, budget: Nat) -> List[Slot]:
    match budget:
        case 0:
            return Nil()
        case _:
            return Cons(Field(At(owner, read({address})), nonneg({role})), fixed_visit(read, owner, total, {next_cursor}, budget - 1)) if {bound} else Nil()
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
