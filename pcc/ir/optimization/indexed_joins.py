"""Branch where a condition is known, not where its ways come together.

``if a == b:`` compares two numbers itself and asks the runtime for the rest.
Both ways bring their answer to one block, which has nothing to do but branch
on it. This pass gives each way that branch, on its own answer: the answer is
then not made a value first, and a constant one is a plain jump.
pcc/proof/threaded_join.py.
"""
from __future__ import annotations

from pcc.backend.self_backend_ir import (
    PARSED_INSTRUCTION_KIND_BR,
    PARSED_INSTRUCTION_KIND_BR_COND,
)
from pcc.backend.self_backend_literals import const_int_from_value
from pcc.backend.self_backend_kernel import IndexedFunctionSeed
from pcc.backend.self_backend_value_arena import CompilerInt2, CompilerInt4
from pcc.ir.direct_indexed_kernel import DirectIndexedFunctionBuilder


def _joins(function, builder: DirectIndexedFunctionBuilder, live, ends, phi_kind: int) -> dict[int, int]:
    """The blocks that only branch on their one phi, by that value."""
    found: dict[int, int] = {}
    for block_id in live:
        if ends[block_id] != 1:
            continue
        records = function.blocks[block_id]._instrs
        first: CompilerInt4 = builder.record_metadata.get4_unchecked(records[0]._direct_record_id)
        if first.first != phi_kind:
            continue
        last: CompilerInt4 = builder.record_metadata.get4_unchecked(records[1]._direct_record_id)
        if (last.first == PARSED_INSTRUCTION_KIND_BR_COND
                and builder.terminator_scalars.get_unchecked(last.second * 8 + 2) == first.third):
            found[first.third] = block_id
    if not found:
        return found
    # The value has no other reader.
    for index in range(0, len(builder.phi_incoming_scalars), 2):
        found.pop(builder.phi_incoming_scalars.get_unchecked(index), None)
    for index in range(1, len(builder.error_landing_scalars), 2):
        found.pop(builder.error_landing_scalars.get_unchecked(index), None)
    for block_id in live:
        records = function.blocks[block_id]._instrs
        for position in range(ends[block_id] + 1):
            span: CompilerInt2 = builder.record_use_spans.get2_unchecked(records[position]._direct_record_id)
            for index in range(span.first, span.first + span.second):
                operand = builder.record_use_ids.get_unchecked(index)
                if operand in found and found[operand] != block_id:
                    del found[operand]
    return found


def _ways_in(function, builder: DirectIndexedFunctionBuilder, ends, name_to_old, edges, block_id: int, phi_id: int):
    """The blocks that go to a join, with the answer of each; None if one
    does not only go there, or has no answer that is known when it runs."""
    phi: CompilerInt4 = builder.phi_scalars.get4_unchecked(phi_id)
    ways: list[tuple[int, int]] = []
    for index in range(phi.third, phi.third + phi.fourth):
        incoming: CompilerInt2 = builder.phi_incoming_scalars.get2_unchecked(index)
        source = name_to_old[builder.target_names[incoming.second]]
        if edges[source] is None or block_id not in edges[source]:
            continue
        kind = builder.record_metadata.get_unchecked(
            function.blocks[source]._instrs[ends[source]]._direct_record_id * 4)
        if kind != PARSED_INSTRUCTION_KIND_BR or (
                incoming.first < 0
                and const_int_from_value(builder.seed.texts[-incoming.first - 1]) is None):
            return None
        ways.append((source, incoming.first))
    return ways


def _phis(function, builder: DirectIndexedFunctionBuilder, block_id: int, phi_kind: int) -> list[int]:
    found: list[int] = []
    for record in function.blocks[block_id]._instrs:
        meta: CompilerInt4 = builder.record_metadata.get4_unchecked(record._direct_record_id)
        if meta.first != phi_kind:
            break
        found.append(meta.second)
    return found


def _incoming_from(builder: DirectIndexedFunctionBuilder, phi_id: int, name_id: int) -> int:
    phi: CompilerInt4 = builder.phi_scalars.get4_unchecked(phi_id)
    for index in range(phi.third, phi.third + phi.fourth):
        incoming: CompilerInt2 = builder.phi_incoming_scalars.get2_unchecked(index)
        if incoming.second == name_id:
            return index
    return -1


def _come_from(builder: DirectIndexedFunctionBuilder, phi_id: int, value: int, name_id: int) -> None:
    from pcc.ir.direct_indexed_kernel import _open_pair_span

    phi: CompilerInt4 = builder.phi_scalars.get4_unchecked(phi_id)
    start = _open_pair_span(builder.phi_incoming_scalars, phi.third, phi.fourth)
    builder.phi_incoming_scalars.append2(value, name_id)
    builder.phi_scalars.set_unchecked(phi_id * 4 + 2, start)
    builder.phi_scalars.set_unchecked(phi_id * 4 + 3, phi.fourth + 1)


def thread_joins(function, builder: DirectIndexedFunctionBuilder, live, ends, name_to_old, edges, phi_kind: int) -> bool:
    """Let each way to a join branch itself; whether a join was left out."""
    changed = False
    seed: IndexedFunctionSeed = builder.seed
    scalars = builder.terminator_scalars
    for value, block_id in _joins(function, builder, live, ends, phi_kind).items():
        records = function.blocks[block_id]._instrs
        phi_id = builder.record_metadata.get_unchecked(records[0]._direct_record_id * 4 + 1)
        ways = _ways_in(function, builder, ends, name_to_old, edges, block_id, phi_id)
        if not ways:
            continue
        payload = builder.record_metadata.get_unchecked(records[1]._direct_record_id * 4 + 1) * 8
        value_type = scalars.get_unchecked(payload + 1)
        targets = (scalars.get_unchecked(payload + 3), scalars.get_unchecked(payload + 4))
        blocks = [name_to_old[builder.target_names[target]] for target in targets]
        if blocks[0] == blocks[1] or block_id in blocks:
            continue
        own_name = builder.target_name_ids[str(function.blocks[block_id].name)]
        # What each phi behind the branch gets from the join, it gets from the ways now.
        passed: list[list[tuple[int, int]]] = [[], []]
        for side in (0, 1):
            for phi in _phis(function, builder, blocks[side], phi_kind):
                index = _incoming_from(builder, phi, own_name)
                if index < 0:
                    passed = []
                    break
                passed[side].append((phi, builder.phi_incoming_scalars.get_unchecked(index * 2)))
            if not passed:
                break
        if not passed:
            continue
        for source, answer in ways:
            record = function.blocks[source]._instrs[ends[source]]
            known = const_int_from_value(seed.texts[-answer - 1]) if answer < 0 else None
            sides: tuple[int, ...] = (0, 1)
            if known is not None:
                sides = (0,) if known else (1,)
                old = builder.record_metadata.get_unchecked(record._direct_record_id * 4 + 1) * 8
                scalars.set_unchecked(old + 3, targets[sides[0]])
                scalars.set_unchecked(old + 4, -1)
            else:
                terminator = len(scalars) // 8
                scalars.append4(PARSED_INSTRUCTION_KIND_BR_COND, value_type, answer, targets[0])
                scalars.append4(targets[1], len(builder.terminator_case_scalars) // 2, 0, 0)
                record._direct_record_id = builder._append_metadata("br_cond", terminator, -1, 0, answer)
            source_name = builder.target_name_ids[str(function.blocks[source].name)]
            for side in sides:
                for phi, brought in passed[side]:
                    _come_from(builder, phi, brought, source_name)
            edges[source] = [blocks[side] for side in sides]
        edges[block_id] = []
        changed = True
    return changed
