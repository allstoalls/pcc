"""Fail-closed source bridge for real described-layout operations.

The default translate() remains a deliberately narrow FIXED specialization,
not a general translation of all GC operations. translate_repeated() separately
projects the validated repeated visitor and geometry. Both recognize the
actual descriptor validator, private
binding and visitor, then projects the validator, private metadata writes and
callback trace within the FIXED domain (zero stride, repeat count and
element-reference count). The specialization is not a rejection theorem for
otherwise valid repeated descriptors. Header and offset reads are signed i64;
the caller must provide readable immutable descriptor storage of the stated
size and a readable private owner of the allocated extent. Signed comparisons
are normalized to nonnegative naturals only after their actual reject guards.
A successful validator supplies the exact aligned ordered fixed table; binding
requires that result equal the allocated extent and fresh owner metadata.
The missing flag is the nullness test of the very descriptor being bound;
header fields and table reads are from that descriptor. The accepted binding
uses the computed extent (not a caller-provided successful extent).
For the visitor total == fixed_refs and cursor < total excludes the repeated
branch. A positive remaining budget corresponds to examined < limit.
The V1 validator excludes the counted V2 and the deferred V3 version; both
dispatch guards are projected from the actual visitor and their false results
on the same immutable validated version are proved separately. The repeat-count word is the very
owner+24 value written by the private binder; it is not a descriptor field.
The projection does not admit V2 or V3 objects or prove their helpers.

Read is the immutable descriptor's aligned word read, not an arbitrary
mutable memory operation. The binding trace has ordered writes only; its
caller must provide a private owner, and the trace does not prove memory
accessibility, perpetual metadata immutability or publication. The callback
must preserve descriptor metadata. The visitor trace models address and role
only; graph barriers, callback execution, interior pointers, registered roots
and lifetime are NOT proved here.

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
# Shared full operational lock for both specializations. Callback effects
# and lifetime remain outside them; their source is still locked to reject
# unknown changes.
EXPECTED = r"""from pcc import i64
from pcc.extern import c_abi_export, c_int64, c_ptr, extern
from pcc.unsafe import call_void_ptr_i64_ptr, load_i64, load_ptr, ptr_add, ptr_is_null, store_i64, store_ptr
__pcc_freestanding__ = True
_DESC_VERSION = 1
_COUNTED_VERSION = 2
_COUNTED_START = 24
_COUNTED_SLOTS = 32
_COUNTED_ELEMENT_SLOTS = 40
_DEFERRED_VERSION = 3
_DESC_HEADER_BYTES = 40
_OBJECT_DESCRIPTOR_OFFSET = 16
_OBJECT_REPEAT_COUNT_OFFSET = 24
_OBJECT_FIELDS_OFFSET = 32
_MAX_I64 = 9223372036854775807
pcc_gc_deferred_visit_slots_slice = extern("pcc_gc_deferred_visit_slots_slice", (c_ptr, c_int64, c_int64, c_ptr, c_ptr, c_ptr), c_int64)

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

@c_abi_export('pcc_gc_counted_visit_slots_slice')
def _visit_counted_slots(owner, descriptor, cursor: i64, limit: i64, visitor, context, state_out) -> i64:
    slots = ptr_add(owner, load_i64(descriptor, _COUNTED_START))
    total: i64 = load_i64(descriptor, _COUNTED_SLOTS) + load_i64(descriptor, _COUNTED_ELEMENT_SLOTS) * load_i64(owner, _OBJECT_REPEAT_COUNT_OFFSET)
    examined: i64 = 0
    while cursor < total and examined < limit:
        value: i64 = load_i64(slots, cursor * 8)
        if value != 0 and value & 3 == 0:
            call_void_ptr_i64_ptr(visitor, ptr_add(slots, cursor * 8), 1, context)
        cursor = cursor + 1
        examined = examined + 1
    if cursor < total:
        store_i64(state_out, 0, cursor)
    store_i64(state_out, 8, examined)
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
    if load_i64(descriptor, 0) == _COUNTED_VERSION:
        return _visit_counted_slots(owner, descriptor, cursor, limit, visitor, context, state_out)
    if load_i64(descriptor, 0) == _DEFERRED_VERSION:
        return pcc_gc_deferred_visit_slots_slice(owner, cursor, limit, visitor, context, state_out)
    prefix: i64 = load_i64(descriptor, 8)
    stride: i64 = load_i64(descriptor, 16)
    fixed_refs: i64 = load_i64(descriptor, 24)
    element_refs: i64 = load_i64(descriptor, 32)
    total: i64 = fixed_refs + element_refs * load_i64(owner, _OBJECT_REPEAT_COUNT_OFFSET)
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


def _nat_expression(node):
    """Translate bounded, recognized nonnegative arithmetic expressions."""
    if isinstance(node, ast.Constant) and isinstance(node.value, int):
        return str(node.value)
    if isinstance(node, ast.Name):
        return str(CONSTANTS.get(node.id, node.id))
    if isinstance(node, ast.BinOp):
        left, right = _nat_expression(node.left), _nat_expression(node.right)
        if isinstance(node.op, (ast.Sub, ast.FloorDiv, ast.Mod)):
            op = {ast.Sub: "monus", ast.FloorDiv: "div", ast.Mod: "mod"}[type(node.op)]
            return f"{op}({left}, {right})"
        if isinstance(node.op, (ast.Add, ast.Mult)):
            return f"{left} {'+' if isinstance(node.op, ast.Add) else '*'} {right}"
    raise ValueError("unsupported nonnegative expression")


def _accepted_word_guard(guard):
    # Each OR term rejects the slot; reverse each comparison and retain the
    # evaluation order. The source lock is checked before this projection.
    if not isinstance(guard, ast.BoolOp) or not isinstance(guard.op, ast.Or):
        raise ValueError("unsupported fixed slot reject guard")
    accepted = []
    for clause in guard.values:
        if not isinstance(clause, ast.Compare) or len(clause.ops) != 1:
            raise ValueError("unsupported fixed slot comparison")
        left, right = _nat_expression(clause.left), _nat_expression(clause.comparators[0])
        op = clause.ops[0]
        if isinstance(op, ast.Lt):
            accepted.append(f"{right} <= {left}")
        elif isinstance(op, ast.Gt):
            accepted.append(f"{left} <= {right}")
        elif isinstance(op, ast.NotEq):
            accepted.append(f"{left} == {right}")
        elif isinstance(op, ast.LtE):
            accepted.append(f"{right} < {left}")
        else:
            raise ValueError("unsupported fixed slot comparison")
    return accepted[0] + " and (" + accepted[1] + " and (" + " and ".join(accepted[2:]) + "))"


def _recognized(source):
    tree = _normalized(ast.parse(Path(source).read_text(encoding="utf-8")))
    expected = _normalized(ast.parse(EXPECTED))
    if ast.dump(tree, include_attributes=False) != ast.dump(expected, include_attributes=False):
        raise ValueError("unsupported described-layout source; review the specialization")
    return tree


def _v1_visitor_inputs(tree, visitor):
    """Read the version dispatch and repeat word from the locked runtime."""
    tests = [node.test for node in visitor.body if isinstance(node, ast.If)]
    guards = [test for test in tests if ast.unparse(test).startswith("load_i64(descriptor, 0) == ")]
    if [guard.comparators[0].id for guard in guards] != ["_COUNTED_VERSION", "_DEFERRED_VERSION"]:
        raise ValueError("unsupported described version dispatch")
    total = next(n.value for n in visitor.body if isinstance(n, ast.AnnAssign)
                 and n.target.id == "total")
    repeat = total.right.right
    binder = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                  and n.name == "pcc_gc_described_initialize_private")
    repeat_store = binder.body[-3].value
    if (ast.unparse(repeat) != "load_i64(owner, _OBJECT_REPEAT_COUNT_OFFSET)"
            or ast.unparse(repeat_store) != "store_i64(owner, _OBJECT_REPEAT_COUNT_OFFSET, repeat_count)"):
        raise ValueError("unsupported described repeat word binding")
    expression = ast.unparse(total).replace(ast.unparse(repeat), "repeats")
    versions = []
    for guard in guards:
        version, = [n.value for n in tree.body if isinstance(n, ast.Assign)
                    and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
                    and n.targets[0].id == guard.comparators[0].id]
        if not isinstance(version, ast.Constant) or type(version.value) is not int or version.value < 0:
            raise ValueError("unsupported described version")
        versions.append(version.value)
    return versions, expression


def translate(source=SOURCE):
    tree = _recognized(source)
    visitor, = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                and node.name == "pcc_gc_described_visit_slots_slice"]
    loop, = [node for node in visitor.body if isinstance(node, ast.While)]
    (counted_version, deferred_version), _ = _v1_visitor_inputs(tree, visitor)
    # Read the fixed-branch offset expression, callback role, loop guard and
    # cursor advance from the recognized source rather than a second formula.
    fixed_read = loop.body[1].body[0].value.args[1]
    address = ast.unparse(fixed_read).replace("_DESC_HEADER_BYTES", str(CONSTANTS["_DESC_HEADER_BYTES"]))
    role = loop.body[2].value.args[2].value
    bound = ast.unparse(loop.test.values[0])
    next_cursor = ast.unparse(loop.body[3].value)
    validator, = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                  and node.name == "pcc_gc_described_extent"]
    binder, = [node for node in tree.body if isinstance(node, ast.FunctionDef)
               and node.name == "pcc_gc_described_initialize_private"]
    fixed_loop = next(node for node in validator.body if isinstance(node, ast.While))
    available = next(node.value for node in validator.body if isinstance(node, ast.AnnAssign)
                     and node.target.id == "available")
    available_expr = _nat_expression(available)
    validator_address = _nat_expression(fixed_loop.body[0].value.args[1])
    validator_next = _nat_expression(fixed_loop.body[-1].value)
    word_guard = _accepted_word_guard(fixed_loop.body[1].test)
    previous_expr = next(node.value for node in validator.body if isinstance(node, ast.AnnAssign)
                         and node.target.id == "previous")
    # The recognized initial previous is _OBJECT_FIELDS_OFFSET - 8.
    fixed_previous = CONSTANTS[previous_expr.left.id] - previous_expr.right.value
    header = CONSTANTS["_DESC_HEADER_BYTES"]
    payload = CONSTANTS["_OBJECT_FIELDS_OFFSET"]
    version = CONSTANTS["_DESC_VERSION"]
    repeat_offset = _nat_expression(binder.body[-3].value.args[1])
    descriptor_offset = _nat_expression(binder.body[-2].value.args[1])
    # Exact source recognition, plus the FIXED arithmetic specialization:
    # the repeated branch has zero element count and zero repeat count.
    # The resulting binder writes the validated repeat count before the link.
    return f'''\
"""FIXED validator, private binding and callback trace from the described-layout source.

Written by ``python -m pcc.proof.extract_described_fixed``. Do not edit.
Premises and limits are in that extractor; this is not a GC lifetime proof.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.memory import At, Cell, Count, Field, Link, Ptr, Slot, is_null
from pcc.proof.division import div, mod
from pcc.proof.integer import pos
from pcc.proof.prelude import Cons, List, Nil, monus
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, nonneg, negsuc


def described_counted_branch(version: Nat) -> Bool:
    return version == {counted_version}


def described_deferred_branch(version: Nat) -> Bool:
    return version == {deferred_version}


def fixed_visit(read: Fn[Nat, Nat], owner: Nat, total: Nat, cursor: Nat, budget: Nat) -> List[Slot]:
    match budget:
        case 0:
            return Nil()
        case _:
            return Cons(Field(At(owner, read({address})), nonneg({role})), fixed_visit(read, owner, total, {next_cursor}, budget - 1)) if {bound} else Nil()


def fixed_header_sizes(descriptor_bytes: Nat, prefix: Nat, fixed_refs: Nat) -> Bool:
    available = {available_expr}
    return {header} <= descriptor_bytes and (mod(descriptor_bytes, 8) == 0 and (
        {payload} <= prefix and (fixed_refs <= available and (monus(available, fixed_refs) == 0 and
            fixed_refs <= div(monus(prefix, {payload}), 8)))))


def fixed_header_ok(missing: Bool, descriptor_bytes: Nat, version: Nat, prefix: Nat, stride: Nat,
                    fixed_refs: Nat, element_refs: Nat, repeats: Nat) -> Bool:
    return (not missing) and (version == {version} and (stride == 0 and (element_refs == 0 and (repeats == 0 and
        fixed_header_sizes(descriptor_bytes, prefix, fixed_refs)))))


def fixed_inputs_nonnegative(descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                            fixed_refs: Int, element_refs: Int, repeats: Int) -> Bool:
    return nonneg(0) <= descriptor_bytes and (nonneg(0) <= version and (nonneg(0) <= prefix and (
        nonneg(0) <= stride and (nonneg(0) <= fixed_refs and (nonneg(0) <= element_refs and nonneg(0) <= repeats)))))


def fixed_word_nat_ok(prefix: Nat, previous: Nat, offset: Nat) -> Bool:
    return {word_guard}


def fixed_word_ok(prefix: Nat, previous: Nat, offset: Int) -> Bool:
    return nonneg(0) <= offset and fixed_word_nat_ok(prefix, previous, pos(offset))


def fixed_table_ok(read: Fn[Nat, Int], prefix: Nat, previous: Nat, index: Nat, count: Nat) -> Bool:
    match count:
        case 0:
            return True
        case _:
            offset = read({validator_address})
            return fixed_word_ok(prefix, previous, offset) and fixed_table_ok(read, prefix, pos(offset), {validator_next}, count - 1)


def fixed_descriptor_ok(missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                        fixed_refs: Int, element_refs: Int, repeats: Int, read: Fn[Nat, Int]) -> Bool:
    return fixed_inputs_nonnegative(descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats) and (
        fixed_header_ok(missing, pos(descriptor_bytes), pos(version), pos(prefix), pos(stride), pos(fixed_refs), pos(element_refs), pos(repeats)) and
        fixed_table_ok(read, pos(prefix), {fixed_previous}, 0, pos(fixed_refs)))


def fixed_extent_projection(missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                            fixed_refs: Int, element_refs: Int, repeats: Int, read: Fn[Nat, Int]) -> Int:
    return prefix if fixed_descriptor_ok(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read) else negsuc(0)


class MetadataWrite(Data):
    pass


@dataclass(frozen=True)
class Write(MetadataWrite):
    offset: Nat
    value: Cell


def fixed_bind_ok(owner: Ptr, allocated: Int, validated: Int, current_descriptor: Ptr, current_repeats: Int) -> Bool:
    return (not is_null(owner)) and (nonneg({payload}) <= allocated and (validated == allocated and
        (is_null(current_descriptor) and current_repeats == nonneg(0))))


def fixed_bind_trace(owner: Ptr, allocated: Int, validated: Int, current_descriptor: Ptr, current_repeats: Int,
                     descriptor: Ptr) -> List[MetadataWrite]:
    return Cons(Write({repeat_offset}, Count(nonneg(0))), Cons(Write({descriptor_offset}, Link(descriptor)), Nil())) if fixed_bind_ok(owner, allocated, validated, current_descriptor, current_repeats) else Nil()
'''

def translate_repeated(source=SOURCE):
    """Project the same recognized visitor's FIXED and repeated branches.

    This is the successful trusted-owner path. The actual validator must have
    accepted a readable immutable descriptor, a checked signed-i64 extent,
    count and aligned ordered tables; owner and descriptor must remain live
    and private metadata immutable, and the callback must preserve them.
    The recognized validator's signed rejects are normalized only after
    nonnegative input guards; each table word is also checked before natural
    projection. A true header guard supplies checked capacities, exact bytes
    and repeat/stride alignment. A true table guard supplies ordered words.
    No claim of pointer-type correctness follows from geometry alone: the
    compiler still supplies the correspondence between descriptor slots and
    real managed fields. Zero-repeat and zero-element-reference layouts remain
    in scope. The model never divides by zero on an in-range ordinal.
    """
    tree = _recognized(source)
    visitor, = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                and n.name == "pcc_gc_described_visit_slots_slice"]
    validator, = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                  and n.name == "pcc_gc_described_extent"]
    loop, = [n for n in visitor.body if isinstance(n, ast.While)]
    branch = loop.body[1]
    def replace_constants(node):
        result = ast.unparse(node)
        for name, value in CONSTANTS.items():
            result = result.replace(name, str(value))
        return result
    fixed_addr = replace_constants(branch.body[0].value.args[1])
    remaining = _nat_expression(branch.orelse[0].value)
    element = _nat_expression(branch.orelse[1].value)
    ref = _nat_expression(branch.orelse[2].value)
    offset = replace_constants(branch.orelse[3].value).replace("load_i64(descriptor, ", "read(")
    first = replace_constants(branch.test)
    bound = replace_constants(loop.test.values[0])
    role = loop.body[2].value.args[2].value
    next_cursor = replace_constants(loop.body[3].value)
    next_examined = replace_constants(loop.body[4].value)
    _, total_expr = _v1_visitor_inputs(tree, visitor)
    extent_expr = replace_constants(validator.body[-1].value).replace("repeat_count", "repeats")
    element_loop = [n for n in validator.body if isinstance(n, ast.While)][1]
    element_addr = replace_constants(element_loop.body[0].value.args[1])
    element_next = replace_constants(element_loop.body[-1].value)
    available = next(n.value for n in validator.body if isinstance(n, ast.AnnAssign)
                     and n.target.id == "available")
    available_expr = _nat_expression(available)
    max_i64 = CONSTANTS["_MAX_I64"]
    header = CONSTANTS["_DESC_HEADER_BYTES"]
    payload = CONSTANTS["_OBJECT_FIELDS_OFFSET"]
    version = CONSTANTS["_DESC_VERSION"]
    if next_examined != "examined + 1":
        raise ValueError("unsupported described-layout examined advance")
    return f'''\
"""Bounded described callback trace, extracted from the actual visitor.

Written by python -m pcc.proof.extract_described_fixed repeated. Do not edit.
See that extractor for trusted-owner and immutable validated-geometry premises.
"""
from __future__ import annotations
from pcc.proof.memory import At, Field, Slot
from pcc.proof.prelude import Cons, List, Nil, monus
from pcc.proof.runtime import Bool, Fn, Int, Nat, nonneg, negsuc
from pcc.proof.division import div, mod
from pcc.proof.integer import pos
from pcc.proof.described_fixed_slots_source import fixed_inputs_nonnegative, fixed_table_ok


def described_extent(prefix: Nat, stride: Nat, repeats: Nat) -> Nat:
    return {extent_expr}


def described_total(fixed_refs: Nat, element_refs: Nat, repeats: Nat) -> Nat:
    return {total_expr}


def described_offset(read: Fn[Nat, Nat], prefix: Nat, stride: Nat, fixed_refs: Nat,
                     element_refs: Nat, cursor: Nat) -> Nat:
    if {first}:
        return read({fixed_addr})
    remaining = {remaining}
    element = {element}
    ref = {ref}
    return {offset}


def described_visit(read: Fn[Nat, Nat], owner: Nat, prefix: Nat, stride: Nat, fixed_refs: Nat,
                    element_refs: Nat, repeats: Nat, cursor: Nat, budget: Nat) -> List[Slot]:
    total = described_total(fixed_refs, element_refs, repeats)
    match budget:
        case 0:
            return Nil()
        case _:
            return Cons(Field(At(owner, described_offset(read, prefix, stride, fixed_refs, element_refs, cursor)),
                nonneg({role})), described_visit(read, owner, prefix, stride, fixed_refs, element_refs,
                repeats, {next_cursor}, budget - 1)) if {bound} else Nil()


def described_examined(total: Nat, cursor: Nat, budget: Nat) -> Nat:
    match budget:
        case 0:
            return 0
        case _:
            return 1 + described_examined(total, {next_cursor}, budget - 1) if {bound} else 0


def described_next(total: Nat, cursor: Nat, budget: Nat) -> Int:
    next_cursor = cursor + described_examined(total, cursor, budget)
    return nonneg(next_cursor) if next_cursor < total else negsuc(0)


# The exact recognized header tests, with signed nonnegative inputs
# projected to naturals. prefix <= MAX_I64 follows from the i64 premise.
def described_header_sizes(descriptor_bytes: Nat, prefix: Nat, stride: Nat,
                           fixed_refs: Nat, element_refs: Nat) -> Bool:
    available = {available_expr}
    return {header} <= descriptor_bytes and (mod(descriptor_bytes, 8) == 0 and (
        {payload} <= prefix and (fixed_refs <= available and (element_refs == monus(available, fixed_refs) and
            (fixed_refs <= div(monus(prefix, {payload}), 8) and element_refs <= div(stride, 8))))))


def described_repeat_guard(prefix: Nat, stride: Nat, element_refs: Nat, repeats: Nat) -> Bool:
    if stride == 0:
        return repeats == 0 and element_refs == 0
    return repeats <= div(monus({max_i64}, prefix), stride)


def described_alignment_guard(prefix: Nat, stride: Nat, element_refs: Nat) -> Bool:
    return True if element_refs == 0 else mod(prefix, 8) == 0 and mod(stride, 8) == 0


def described_header_ok(missing: Bool, descriptor_bytes: Nat, version: Nat, prefix: Nat, stride: Nat,
                        fixed_refs: Nat, element_refs: Nat, repeats: Nat) -> Bool:
    return (not missing) and (version == {version} and (described_header_sizes(descriptor_bytes, prefix, stride, fixed_refs, element_refs) and
        (described_repeat_guard(prefix, stride, element_refs, repeats) and described_alignment_guard(prefix, stride, element_refs))))


def element_word_ok(stride: Nat, previous: Int, offset: Int) -> Bool:
    return nonneg(0) <= offset and (8 <= stride and (pos(offset) <= monus(stride, 8) and
        (mod(pos(offset), 8) == 0 and previous < offset)))


def element_table_ok(read: Fn[Nat, Int], stride: Nat, fixed_refs: Nat, previous: Int, index: Nat, count: Nat) -> Bool:
    match count:
        case 0:
            return True
        case _:
            offset = read({element_addr})
            return element_word_ok(stride, previous, offset) and element_table_ok(read, stride, fixed_refs, offset, {element_next}, count - 1)


def described_descriptor_ok(missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                            fixed_refs: Int, element_refs: Int, repeats: Int, read: Fn[Nat, Int]) -> Bool:
    return fixed_inputs_nonnegative(descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats) and (
        described_header_ok(missing, pos(descriptor_bytes), pos(version), pos(prefix), pos(stride), pos(fixed_refs), pos(element_refs), pos(repeats)) and
        (fixed_table_ok(read, pos(prefix), 24, 0, pos(fixed_refs)) and element_table_ok(read, pos(stride), pos(fixed_refs), negsuc(7), 0, pos(element_refs))))


def described_extent_projection(missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                                fixed_refs: Int, element_refs: Int, repeats: Int, read: Fn[Nat, Int]) -> Int:
    return nonneg(described_extent(pos(prefix), pos(stride), pos(repeats))) if described_descriptor_ok(
        missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read) else negsuc(0)
'''


if __name__ == "__main__":
    sys.stdout.write(translate_repeated() if sys.argv[1:] == ["repeated"] else translate())
