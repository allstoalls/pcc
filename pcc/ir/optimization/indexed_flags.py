"""Settle the flags of a function whose value is known where they are read.

A name of a function has a flag that says whether it owns its value. Most code
that reads one runs where only one value can have been written: the name was
never assigned before, or it always was. This pass follows what each flag can
be along the ways that can be taken, also out of the middle of a block to an
error's landing. It answers the reads that have one answer, takes the way that
they choose, and leaves out the stores that nobody reads any more. Unlike the
promotion of indexed_slots.py it needs no value where a way out of a block
begins, so it serves the flags that an error's landing reads too.
"""
from __future__ import annotations

from pcc.backend.self_backend_ir import (
    PARSED_INSTRUCTION_KIND_ALLOCA,
    PARSED_INSTRUCTION_KIND_BR,
    PARSED_INSTRUCTION_KIND_BR_COND,
    PARSED_INSTRUCTION_KIND_LOAD,
    PARSED_INSTRUCTION_KIND_STORE,
)
from pcc.backend.self_backend_kernel import INLINE_ERROR_EDGE_WIDTH
from pcc.backend.self_backend_literals import const_int_from_value
from pcc.backend.self_backend_value_arena import CompilerInt2, CompilerInt4

# What a block does with the flags, in order: (kind, position, flag's bit, detail).
# The detail of a read is the value that it makes, that of a write the value
# written, and that of a way out of the middle of the block where it goes.
_READ = 0
_WRITE = 1
_LEAVE = 2


class _Facts:
    """What the blocks of a function do with its flags, and what the flags can be."""

    def __init__(self, seed, bits: dict[int, int]) -> None:
        self.seed = seed
        self.bits: dict[int, int] = bits
        self.escaped: int = 0
        # Where each flag has its place: (block, position).
        self.places: dict[int, tuple[int, int]] = {}
        # Values that a cold record or a way out of a block holds by name.
        self.fixed: set[int] = set()
        self.events: dict[int, list] = {}
        self.uses: list[int] = [0] * len(seed.value_names)
        # At the start of a block that is reached: the flags that can be 0,
        # and those that can be 1.
        self.zero: dict[int, int] = {}
        self.one: dict[int, int] = {}

    def written(self, ref: int) -> int:
        """0 or 1 if a store writes that, and -1 for any other value."""
        if ref >= 0:
            return -1
        value = const_int_from_value(self.seed.texts[-ref - 1])
        return -1 if value is None else value & 1


def _flags_of(seed) -> dict[int, int]:
    """A bit for each slot of one bit in the frame, by the slot's value id."""
    bits: dict[int, int] = {}
    for value, type_id in enumerate(seed.alloca_type_ids):
        if type_id >= 0:
            ty = seed.types[type_id]
            if ty.is_int and ty.width == 1:
                bits[value] = 1 << len(bits)
    return bits


def _ways_out(builder, name_to_old) -> dict[int, list[int]]:
    """Where a block goes in its middle once a condition is known, by the condition."""
    ways: dict[int, list[int]] = {}
    for offset in range(2, len(builder.error_edge_scalars), INLINE_ERROR_EDGE_WIDTH):
        condition = builder.error_edge_scalars.get_unchecked(offset)
        target = name_to_old[builder.target_names[builder.error_edge_scalars.get_unchecked(offset + 1)]]
        if condition in ways:
            ways[condition].append(target)
        else:
            ways[condition] = [target]
    return ways


def _collect(function, builder, live, ends, ways, facts: _Facts) -> None:
    """Read what each live block does with the flags. One that is used otherwise has escaped."""
    seed = builder.seed
    bits = facts.bits
    uses = facts.uses
    for index in range(1, len(builder.error_landing_scalars), 2):
        facts.escaped |= bits.get(builder.error_landing_scalars.get_unchecked(index), 0)
    for index in range(0, len(builder.phi_incoming_scalars), 2):
        operand = builder.phi_incoming_scalars.get_unchecked(index)
        if operand >= 0:
            facts.escaped |= bits.get(operand, 0)
            uses[operand] += 1
    facts.fixed.update(ways)
    for block_id in live:
        records = function.blocks[block_id]._instrs
        events: list = []
        for position in range(ends[block_id] + 1):
            record_id = records[position]._direct_record_id
            meta: CompilerInt4 = builder.record_metadata.get4_unchecked(record_id)
            kind = meta.first
            if kind == PARSED_INSTRUCTION_KIND_ALLOCA:
                if meta.third in bits:
                    facts.places[bits[meta.third]] = (block_id, position)
                continue
            span: CompilerInt2 = builder.record_use_spans.get2_unchecked(record_id)
            for index in range(span.first, span.first + span.second):
                operand = builder.record_use_ids.get_unchecked(index)
                uses[operand] += 1
                if meta.second < 0:
                    facts.fixed.add(operand)
                if operand not in bits:
                    continue
                bit = bits[operand]
                if meta.second >= 0 and not meta.fourth and (
                        kind == PARSED_INSTRUCTION_KIND_LOAD or kind == PARSED_INSTRUCTION_KIND_STORE):
                    raw: CompilerInt4 = seed.instruction_record(meta.second)
                    ty = seed.types[raw.first]
                    if ty.is_int and ty.width == 1:
                        if kind == PARSED_INSTRUCTION_KIND_LOAD:
                            events.append((_READ, position, bit, meta.third))
                            continue
                        if raw.fourth == operand and raw.second != operand:
                            events.append((_WRITE, position, bit, raw.second))
                            continue
                facts.escaped |= bit
            if meta.third in ways:
                for target in ways[meta.third]:
                    events.append((_LEAVE, position, 0, target))
        facts.events[block_id] = events


def _follow(function, builder, ends, edges, facts: _Facts) -> dict[int, int]:
    """The reads that have one answer in every run, with it.

    A block is reached only by a way that its last branch can take. The facts
    only grow, so they hold for every run once nothing changes any more.
    """
    every = (1 << len(facts.bits)) - 1
    # Nothing is known of a flag before its first write.
    facts.zero[0] = every
    facts.one[0] = every
    answers: dict[int, int] = {}
    waiting = [0]
    queued = {0}
    while waiting:
        block_id = waiting.pop()
        queued.discard(block_id)
        zero = facts.zero[block_id]
        one = facts.one[block_id]
        # Only what this block read itself: it is read anew when more is known.
        here: dict[int, int] = {}
        for kind, _position, bit, detail in facts.events[block_id]:
            if kind == _WRITE:
                value = here.get(detail, -1) if detail >= 0 else facts.written(detail)
                zero = zero & ~bit if value == 1 else zero | bit
                one = one & ~bit if value == 0 else one | bit
            elif kind == _READ:
                here[detail] = -1 if facts.escaped & bit or zero & one & bit else 0 if zero & bit else 1
            else:
                _reach(facts, detail, zero, one, waiting, queued)
        answers.update(here)
        targets = edges[block_id]
        choice = _choice(function, builder, ends, here, block_id)
        if choice >= 0:
            targets = [targets[1 - choice]]
        for target in targets:
            _reach(facts, target, zero, one, waiting, queued)
    return {value: answer for value, answer in answers.items() if answer >= 0}


def _reach(facts: _Facts, block_id: int, zero: int, one: int, waiting: list, queued: set) -> None:
    if block_id in facts.zero:
        zero |= facts.zero[block_id]
        one |= facts.one[block_id]
        if zero == facts.zero[block_id] and one == facts.one[block_id]:
            return
    facts.zero[block_id] = zero
    facts.one[block_id] = one
    if block_id not in queued:
        queued.add(block_id)
        waiting.append(block_id)


def _choice(function, builder, ends, answers, block_id: int) -> int:
    """0 or 1 if the last branch of a block always goes the same way, or -1."""
    record_id = function.blocks[block_id]._instrs[ends[block_id]]._direct_record_id
    meta: CompilerInt4 = builder.record_metadata.get4_unchecked(record_id)
    if meta.first != PARSED_INSTRUCTION_KIND_BR_COND:
        return -1
    return answers.get(builder.terminator_scalars.get_unchecked(meta.second * 8 + 2), -1)


def _close_ways(function, builder, ends, edges, facts: _Facts, answers) -> bool:
    """Let each branch whose condition has an answer go there and nowhere else."""
    closed = False
    for block_id in facts.zero:
        choice = _choice(function, builder, ends, answers, block_id)
        if choice < 0:
            continue
        record_id = function.blocks[block_id]._instrs[ends[block_id]]._direct_record_id
        payload = builder.record_metadata.get_unchecked(record_id * 4 + 1) * 8
        scalars = builder.terminator_scalars
        facts.uses[scalars.get_unchecked(payload + 2)] -= 1
        taken = scalars.get_unchecked(payload + (3 if choice == 1 else 4))
        other = scalars.get_unchecked(payload + (4 if choice == 1 else 3))
        builder.record_metadata.set_unchecked(record_id * 4, PARSED_INSTRUCTION_KIND_BR)
        builder.record_use_spans.set_unchecked(record_id * 2 + 1, 0)
        # The second place of a plain branch names the way that was closed.
        scalars.set2_unchecked(payload, PARSED_INSTRUCTION_KIND_BR, -1)
        scalars.set2_unchecked(payload + 2, -1, taken)
        scalars.set_unchecked(payload + 4, other)
        edges[block_id] = [edges[block_id][1 - choice]]
        closed = True
    return closed


def _answer_reads(function, builder, ends, facts: _Facts, answers) -> set[int]:
    """Put the answers where the reads were used; the reads that are left out then."""
    from .indexed_slots import _patch_operands, _patch_word

    seed = builder.seed
    left: dict[int, int] = {}
    replacements: dict[int, int] = {}
    for value, answer in answers.items():
        if value in facts.fixed:
            continue
        left[value] = answer
        if facts.uses[value] > 0:
            replacements[value] = seed.operand_ref("true" if answer else "false")
    if replacements:
        for offset in range(0, len(builder.phi_incoming_scalars), 2):
            _patch_word(builder.phi_incoming_scalars, offset, replacements)
        for block_id in facts.zero:
            records = function.blocks[block_id]._instrs
            for position in range(ends[block_id] + 1):
                record_id = records[position]._direct_record_id
                span: CompilerInt2 = builder.record_use_spans.get2_unchecked(record_id)
                for index in range(span.first, span.first + span.second):
                    if builder.record_use_ids.get_unchecked(index) in replacements:
                        meta: CompilerInt4 = builder.record_metadata.get4_unchecked(record_id)
                        _patch_operands(builder, record_id, meta, position == ends[block_id], replacements)
                        break
    return set(left)


def _unread_writes(facts: _Facts, edges, answered: set[int]) -> dict[int, set[int]]:
    """The positions, by block, of the writes that nobody reads, and of the reads that are left out."""
    ahead: dict[int, int] = {}
    blocks = sorted(facts.zero, reverse=True)
    changed = True
    while changed:
        changed = False
        for block_id in blocks:
            wanted = _wanted(facts, edges, answered, ahead, block_id, None)
            if wanted != ahead.get(block_id, 0):
                ahead[block_id] = wanted
                changed = True
    gone: dict[int, set[int]] = {}
    for block_id in blocks:
        out: set[int] = set()
        _wanted(facts, edges, answered, ahead, block_id, out)
        if out:
            gone[block_id] = out
    return gone


def _wanted(facts: _Facts, edges, answered, ahead, block_id: int, gone) -> int:
    """The flags that are read from the start of a block on before they are written."""
    wanted = facts.escaped
    for target in edges[block_id]:
        wanted |= ahead.get(target, 0)
    for kind, position, bit, detail in reversed(facts.events[block_id]):
        if kind == _LEAVE:
            wanted |= ahead.get(detail, 0)
        elif kind == _READ:
            if detail not in answered:
                wanted |= bit
            elif gone is not None:
                gone.add(position)
        elif not facts.escaped & bit:
            if not wanted & bit and gone is not None:
                gone.add(position)
            wanted &= ~bit
    return wanted


def _leave_out(function, builder, ends, facts: _Facts, gone) -> None:
    used = facts.escaped
    for block_id in facts.zero:
        out = gone.get(block_id, ())
        for kind, position, bit, _detail in facts.events[block_id]:
            if kind != _LEAVE and position not in out:
                used |= bit
    for value, bit in facts.bits.items():
        if not used & bit and bit in facts.places:
            block_id, position = facts.places[bit]
            builder.seed.alloca_type_ids[value] = -1
            if block_id not in gone:
                gone[block_id] = set()
            gone[block_id].add(position)
    for block_id, out in gone.items():
        block = function.blocks[block_id]
        records = [block._instrs[position] for position in range(ends[block_id] + 1) if position not in out]
        block._instrs = records
        ends[block_id] = len(records) - 1


def settle_flags(function, builder, live, ends, name_to_old, edges) -> bool:
    """Settle the flags of ``function`` in its records; whether a way was closed."""
    bits = _flags_of(builder.seed)
    if not bits:
        return False
    facts = _Facts(builder.seed, bits)
    _collect(function, builder, live, ends, _ways_out(builder, name_to_old), facts)
    answers = _follow(function, builder, ends, edges, facts)
    closed = _close_ways(function, builder, ends, edges, facts, answers)
    answered = _answer_reads(function, builder, ends, facts, answers)
    _leave_out(function, builder, ends, facts, _unread_writes(facts, edges, answered))
    return closed
