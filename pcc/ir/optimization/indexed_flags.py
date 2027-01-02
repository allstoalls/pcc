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

from pcc.backend.self_backend_analysis import is_local_value_ref
from pcc.backend.self_backend_call_flags import (
    CALL_FLAG_FRAME_ENTER,
    CALL_FLAG_FRAME_LEAVE,
    CALL_FLAG_INDIRECT,
)
from pcc.backend.self_backend_ir import (
    PARSED_INSTRUCTION_KIND_ALLOCA,
    PARSED_INSTRUCTION_KIND_BINOP,
    PARSED_INSTRUCTION_KIND_BR,
    PARSED_INSTRUCTION_KIND_BR_COND,
    PARSED_INSTRUCTION_KIND_CALL,
    PARSED_INSTRUCTION_KIND_CAST,
    PARSED_INSTRUCTION_KIND_GEP,
    PARSED_INSTRUCTION_KIND_LOAD,
    PARSED_INSTRUCTION_KIND_STORE,
)
from pcc.backend.self_backend_kernel import INLINE_ERROR_EDGE_WIDTH, IndexedFunctionSeed
from pcc.backend.self_backend_literals import const_int_from_value
from pcc.backend.self_backend_value_arena import CompilerInt2, CompilerInt4
from pcc.ir.direct_indexed_kernel import DirectIndexedFunctionBuilder

# What a block does with the flags, in order: (kind, position, flag's bit, detail).
# The detail of a read is the value that it makes, that of a write the value
# written, and that of a way out of the middle of the block where it goes.
_READ = 0
_WRITE = 1
_LEAVE = 2


class _Facts:
    """What the blocks of a function do with its flags, and what the flags can be."""

    def __init__(self, seed: IndexedFunctionSeed, bits: dict[int, int]) -> None:
        self.seed: IndexedFunctionSeed = seed
        self.bits: dict[int, int] = bits
        self.escaped: int = 0
        # Flags that may as well be 1 where they can be 0 (_implied).
        self.implied: int = 0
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


def _flags_of(seed: IndexedFunctionSeed) -> dict[int, int]:
    """A bit for each slot of one bit in the frame, by the slot's value id."""
    bits: dict[int, int] = {}
    for value, type_id in enumerate(seed.alloca_type_ids):
        if type_id >= 0:
            ty = seed.types[type_id]
            if ty.is_int and ty.width == 1:
                bits[value] = 1 << len(bits)
    return bits


def _ways_out(builder: DirectIndexedFunctionBuilder, name_to_old) -> dict[int, list[int]]:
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


def _collect(function, builder: DirectIndexedFunctionBuilder, live, ends, ways, facts: _Facts) -> None:
    """Read what each live block does with the flags. One that is used otherwise has escaped."""
    seed: IndexedFunctionSeed = builder.seed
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


_CLEARS = ("pcc_gc_store_root", "pcc_gc_clear_root")
# These get, in the bits of a word, whether each of their roots owns the
# value that they replace. For an empty root that is all one.
_UNPACKS = ("py_unpack_into_roots", "py_unpack_names")
_TAKES_OWNED_WORD = (*_UNPACKS, "py_obj_private_for_unpack")


def _slot_names(seed: IndexedFunctionSeed):
    """The canonical slot and the containing array of each constant frame address."""
    first: dict[tuple[int, int], int] = {}
    names: dict[int, int] = {}
    groups: dict[int, int] = {}
    for index in range(len(seed.gep_scalars) // 8):
        head: CompilerInt4 = seed.gep_header(index)
        root = head.third
        if root < 0 or seed.alloca_type_ids[root] < 0:
            continue
        span: CompilerInt4 = seed.gep_span(index)
        ty = seed.types[seed.alloca_type_ids[root]]
        if (span.first != 2 or not ty.is_array or ty.elem is None or not ty.elem.is_ptr
                or seed.types[head.first] != ty):
            continue
        outer: CompilerInt2 = seed.gep_index(head.fourth)
        inner: CompilerInt2 = seed.gep_index(head.fourth + 1)
        if outer.second >= 0 or inner.second >= 0:
            continue
        if const_int_from_value(seed.texts[-outer.second - 1]) != 0:
            continue
        place = const_int_from_value(seed.texts[-inner.second - 1])
        if place is None or place < 0 or place >= ty.count:
            continue
        key = (root, place)
        if key not in first:
            first[key] = span.third
        names[span.third] = first[key]
        groups[span.third] = root
    return names, groups


def _call_values(seed: IndexedFunctionSeed, payload: int) -> list[int]:
    """The operands of a call: a value, or -1 for a constant."""
    header: CompilerInt4 = seed.header(payload)
    span: CompilerInt4 = seed.span(payload)
    values: list[int] = []
    for arg in range(header.fourth, header.fourth + span.first):
        raw: CompilerInt4 = seed.args.get4_unchecked(arg)
        value = raw.second
        if value < 0 and is_local_value_ref(seed.texts[raw.third]):
            value = seed.value_id(seed.texts[raw.third])
        values.append(value)
    return values


def _cleared(seed: IndexedFunctionSeed, payload: int, names) -> int:
    """The slot that a call empties, or -1."""
    header: CompilerInt4 = seed.header(payload)
    callee = seed.texts[header.second]
    if header.third or callee not in _CLEARS:
        return -1
    values = _call_values(seed, payload)
    if len(values) != (2 if callee == "pcc_gc_store_root" else 1):
        return -1
    if callee == "pcc_gc_store_root":
        value: CompilerInt4 = seed.args.get4_unchecked(header.fourth + 1)
        if values[1] >= 0 or seed.texts[value.third] != "null":
            return -1
    return names.get(values[0], values[0])


class _Uses:
    """What a function does with its flags and with the slots of its frame."""

    def __init__(self, names: dict[int, int], groups: dict[int, int], facts: _Facts) -> None:
        self.names: dict[int, int] = names
        self.groups: dict[int, int] = groups
        # Charge each use of an address to a known operation. A use left
        # over can write through an alias, even in a different block.
        self.left: list[int] = facts.uses.copy()
        self.vectors: set[int] = set()
        self.spills: dict[int, dict[int, int]] = {}
        # The slot that a flag speaks of: the way out of a function after an
        # error passes both to pcc_gc_clear_owned_root.
        self.slots: dict[int, int] = {}
        # Single-use flag reads and their extensions awaiting a local consumer.
        self.words: dict[int, int] = {}
        self.branches: dict[int, tuple[int, int]] = {}
        # Flags that something else depends on.
        self.refused: int = 0
        # What each block does, in order: (kind, slot or flag's bit, detail).
        self.events: dict[int, list] = {}

    def word(self, facts: _Facts, value: int, bits: int) -> None:
        if facts.uses[value] == 1 and value not in facts.fixed:
            self.words[value] = bits
        elif facts.uses[value] or value in facts.fixed:
            self.refused |= bits

    def end_words(self) -> None:
        """Do not carry a decision across a slot change or a block boundary."""
        if self.words:
            for bits in self.words.values():
                self.refused |= bits
            self.words.clear()

    def check_addresses(self, facts: _Facts) -> None:
        """Reject unaccounted uses of a slot, a sibling or the frame itself."""
        # unpack_root_arguments stores addresses in an array. Each element
        # address has exactly one use, its store. The array has just those
        # GEPs and one unpack call, so nobody can load the addresses back.
        for vector, sources in self.spills.items():
            if (vector in self.vectors and self.left[vector] == 0
                    and facts.uses[vector] == len(sources) + 1
                    and facts.seed.types[facts.seed.alloca_type_ids[vector]].count == len(sources)):
                for source in sources.values():
                    self.left[source] -= 1
        for address, group in self.groups.items():
            if self.left[address]:
                self.left[group] = 1
        for bit, slot in self.slots.items():
            if self.left[self.groups.get(slot, slot)]:
                self.refused |= bit


_FILLED = 0     # a value other than null goes to a slot
_EMPTIED = 1    # a slot gets null
_PASSED = 2     # a call gets the address of a slot
_WRITTEN = 3    # a flag gets 0, 1 or, for -1, what is not known
_ASKED = 4      # a flag is read, or the block is left
_OTHER = 5      # anything else that can be seen


def _root_argument(callee: str, flags: int, index: int, size: int) -> bool:
    """Only the runtime's root operands have the ownership contract."""
    if flags & CALL_FLAG_FRAME_ENTER:
        return size == 2 and index == 1
    if flags & CALL_FLAG_FRAME_LEAVE:
        return size == 1 and index == 0
    if flags:
        return False
    if callee == "py_obj_private_for_unpack":
        return size == 5 and index == 0
    if size != 2:
        return False
    if callee == "pcc_gc_root_move":
        return True
    return index == 0 and callee in (
        "pcc_gc_clear_owned_root", "pcc_gc_store_root", "pcc_gc_store_root_take",
        "pcc_gc_store_root_known", "pcc_gc_store_root_take_known", "py_obj_private_for_next",
    )


def _use_in_call(seed: IndexedFunctionSeed, payload: int, uses: _Uses, slots, events: list) -> None:
    header: CompilerInt4 = seed.header(payload)
    callee = "" if header.third & CALL_FLAG_INDIRECT else seed.texts[header.second]
    values = _call_values(seed, payload)
    emptied = _cleared(seed, payload, uses.names)
    if emptied >= 0:
        uses.left[values[0]] -= 1
        events.append((_EMPTIED, emptied, 0))
        return
    for index, value in enumerate(values):
        if value < 0:
            continue
        if _root_argument(callee, header.third, index, len(values)):
            uses.left[value] -= 1
        elif (not header.third and seed.alloca_type_ids[value] >= 0 and index == len(values) - 3
                and ((callee in _UNPACKS and index == 1)
                     or (callee == "py_obj_private_for_unpack" and index == 2))):
            ty = seed.types[seed.alloca_type_ids[value]]
            count: CompilerInt4 = seed.args.get4_unchecked(header.fourth + index + 1)
            if ty.is_array and values[index + 1] < 0 and const_int_from_value(seed.texts[count.third]) == ty.count:
                uses.vectors.add(value)
                uses.left[value] -= 1
        slot = uses.names.get(value, value)
        if slot in slots:
            events.append((_PASSED, slot, 0))
        elif value in uses.words:
            bits = uses.words.pop(value)
            if callee == "pcc_gc_clear_owned_root" and len(values) == 2 and index == 1 and not bits & (bits - 1):
                owned = uses.names.get(values[0], values[0])
                if owned not in slots or uses.slots.get(bits, owned) != owned:
                    uses.refused |= bits
                uses.slots[bits] = owned
            elif callee not in _TAKES_OWNED_WORD or index != len(values) - 1:
                uses.refused |= bits
    events.append((_OTHER, -1, 0))


def _use_in_record(builder: DirectIndexedFunctionBuilder, meta: CompilerInt4, facts: _Facts, uses: _Uses, slots, events: list) -> None:
    """One instruction that is no call."""
    seed: IndexedFunctionSeed = builder.seed
    kind = meta.first
    if kind == PARSED_INSTRUCTION_KIND_GEP and meta.third in uses.groups:
        uses.left[uses.groups[meta.third]] -= 1
        return
    if meta.second >= 0 and not meta.fourth and kind in (
        PARSED_INSTRUCTION_KIND_LOAD, PARSED_INSTRUCTION_KIND_STORE,
        PARSED_INSTRUCTION_KIND_CAST, PARSED_INSTRUCTION_KIND_BINOP,
    ):
        raw: CompilerInt4 = seed.instruction_record(meta.second)
        if kind == PARSED_INSTRUCTION_KIND_LOAD:
            if raw.third >= 0 and seed.types[raw.first].is_ptr:
                uses.left[raw.third] -= 1
            if raw.third in facts.bits:
                uses.word(facts, meta.third, facts.bits[raw.third])
                events.append((_ASKED, facts.bits[raw.third], meta.third))
                return
        elif kind == PARSED_INSTRUCTION_KIND_STORE:
            if raw.fourth in facts.bits:
                uses.end_words()
                events.append((_WRITTEN, facts.bits[raw.fourth], facts.written(raw.second)))
                return
            slot = uses.names.get(raw.fourth, raw.fourth)
            if slot in slots:
                if seed.types[raw.first].is_ptr:
                    uses.left[raw.fourth] -= 1
                # Writing a root address into the unpack vector prepares its
                # mask. A store into a root itself invalidates a saved mask.
                if (raw.fourth in uses.groups and facts.uses[raw.fourth] == 1
                        and uses.names.get(raw.second, raw.second) in slots):
                    group = uses.groups[raw.fourth]
                    if group not in uses.spills:
                        uses.spills[group] = {}
                    uses.spills[group][slot] = raw.second
                else:
                    uses.end_words()
                empty = raw.second < 0 and seed.texts[-raw.second - 1] == "null"
                events.append((_EMPTIED if empty else _FILLED, slot, 0))
            return
        elif kind == PARSED_INSTRUCTION_KIND_CAST:
            if raw.third in uses.words and seed.texts[raw.first] == "zext":
                uses.word(facts, meta.third, uses.words.pop(raw.third))
                return
        elif kind == PARSED_INSTRUCTION_KIND_BINOP:
            # The amount of a shift says nothing about a flag.
            if seed.texts[raw.first] == "shl" and raw.third in uses.words and raw.fourth < 0:
                uses.word(facts, meta.third, uses.words.pop(raw.third))
                return
            if (seed.texts[raw.first] == "or" and raw.third != raw.fourth
                    and raw.third in uses.words and raw.fourth in uses.words):
                uses.word(facts, meta.third, uses.words.pop(raw.third) | uses.words.pop(raw.fourth))
                return


def _uses_of(function, builder: DirectIndexedFunctionBuilder, live, ends, ways, facts: _Facts) -> _Uses:
    seed: IndexedFunctionSeed = builder.seed
    names, groups = _slot_names(seed)
    uses = _Uses(names, groups, facts)
    for index in range(1, len(builder.error_landing_scalars), 2):
        landing = builder.error_landing_scalars.get_unchecked(index)
        if landing >= 0:
            uses.left[landing] += 1
    slots = set(uses.names.values())
    for value, type_id in enumerate(seed.alloca_type_ids):
        if type_id >= 0 and seed.types[type_id].is_ptr:
            slots.add(value)
    for block_id in live:
        events: list = []
        uses.events[block_id] = events
        records = function.blocks[block_id]._instrs
        for position in range(ends[block_id]):
            record_id = records[position]._direct_record_id
            meta: CompilerInt4 = builder.record_metadata.get4_unchecked(record_id)
            if meta.first == PARSED_INSTRUCTION_KIND_CALL and meta.second >= 0:
                _use_in_call(seed, meta.second, uses, slots, events)
                uses.end_words()
            elif meta.first != PARSED_INSTRUCTION_KIND_ALLOCA:
                _use_in_record(builder, meta, facts, uses, slots, events)
            if meta.third in ways:
                uses.end_words()
                events.append((_ASKED, -1, 0))
        if uses.words:
            end = ends[block_id]
            term: CompilerInt4 = builder.record_metadata.get4_unchecked(records[end]._direct_record_id)
            if term.first == PARSED_INSTRUCTION_KIND_BR_COND and end:
                condition = builder.terminator_scalars.get_unchecked(term.second * 8 + 2)
                last: CompilerInt4 = builder.record_metadata.get4_unchecked(records[end - 1]._direct_record_id)
                if last.first == PARSED_INSTRUCTION_KIND_LOAD and last.third == condition and condition in uses.words:
                    uses.branches[block_id] = (condition, uses.words.pop(condition))
            # A return, PHI, unrecognised consumer or cross-block use is
            # observable. This also works when a use precedes its definition
            # in the function's block list.
            uses.end_words()
    uses.check_addresses(facts)
    return uses


def _only_empties(uses: _Uses, function, builder: DirectIndexedFunctionBuilder, ends, block_id: int, bit: int, after: int) -> bool:
    """Match the whole release arm, not just its projection onto local slots."""
    from pcc.ir.direct_indexed_kernel import _DIRECT_RECORD_KIND_PHI

    if after < 0 or ends[block_id] != 2:
        return False
    records = function.blocks[block_id]._instrs
    metadata = builder.record_metadata
    store: CompilerInt4 = metadata.get4_unchecked(records[0]._direct_record_id)
    call: CompilerInt4 = metadata.get4_unchecked(records[1]._direct_record_id)
    branch: CompilerInt4 = metadata.get4_unchecked(records[2]._direct_record_id)
    first: CompilerInt4 = metadata.get4_unchecked(function.blocks[after]._instrs[0]._direct_record_id)
    # A PHI can distinguish the skipped edge even when the clear is a no-op.
    if (store.first != PARSED_INSTRUCTION_KIND_STORE or call.first != PARSED_INSTRUCTION_KIND_CALL
            or branch.first != PARSED_INSTRUCTION_KIND_BR or first.first == _DIRECT_RECORD_KIND_PHI):
        return False
    return uses.events[block_id] == [(_WRITTEN, bit, 0), (_EMPTIED, uses.slots[bit], 0)]


def _implied(function, builder: DirectIndexedFunctionBuilder, live, ends, edges, ways, facts: _Facts, answers) -> int:
    """The flags that say no more than their slots do.

    Such a flag is 0 only where its slot is empty. It decides only whether the
    slot is emptied, and to empty an empty slot does nothing. So the flag may
    as well be 1 all the time (pcc/proof/implied_flags.py). Each block has to
    show it by itself: a value goes to the slot with a 1 to the flag, and a 0
    to the flag with an empty slot, before a flag is read or the block is
    left. What the runtime puts in a root is owned. A read that has one of
    ``answers`` keeps it.
    """
    uses = _uses_of(function, builder, live, ends, ways, facts)
    if not uses.slots:
        return 0
    flag_of: dict[int, int] = {}
    paired = 0
    for bit, slot in uses.slots.items():
        if slot in flag_of:
            uses.refused |= bit | flag_of[slot]
        flag_of[slot] = bit
        paired |= bit
    for block_id in live:
        # Flags that a value has gone to the slot of, and flags that are 0
        # while the slot can still have a value.
        filled = 0
        open_ = 0
        empty = 0
        for kind, what, detail in uses.events[block_id]:
            if kind == _WRITTEN:
                if not what & paired:
                    continue
                if detail == 1:
                    filled &= ~what
                    open_ &= ~what
                elif detail == 0:
                    if not empty & what:
                        open_ |= what
                    filled &= ~what
                else:
                    uses.refused |= what
            elif kind == _EMPTIED:
                bit = flag_of.get(what, 0)
                empty |= bit
                filled &= ~bit
                open_ &= ~bit
            elif kind == _FILLED:
                bit = flag_of.get(what, 0)
                empty &= ~bit
                filled |= bit
            elif kind == _PASSED:
                empty &= ~flag_of.get(what, 0)
            else:
                uses.refused |= filled | open_
        uses.refused |= filled | open_
        if block_id not in uses.branches:
            continue
        condition, choice = uses.branches[block_id]
        if condition in answers:
            continue
        if choice in uses.slots and len(edges[block_id]) == 2:
            taken, other = edges[block_id]
            if not _only_empties(uses, function, builder, ends, taken, choice, other) or edges[taken] != [other]:
                uses.refused |= choice
        else:
            uses.refused |= choice
    return paired & ~uses.refused & ~facts.escaped


def _ways_first(edges, facts: _Facts) -> list[int]:
    """The blocks that can be reached, each before those that it leads to but around a loop."""
    seen: set[int] = set()
    left: list[int] = []
    # A block that is under way waits below its ways, as a negative number.
    stack = [0]
    while stack:
        block_id = stack.pop()
        if block_id < 0:
            left.append(-1 - block_id)
            continue
        if block_id in seen:
            continue
        seen.add(block_id)
        stack.append(-1 - block_id)
        for target in edges[block_id]:
            if target not in seen:
                stack.append(target)
        for kind, _position, _bit, detail in facts.events[block_id]:
            if kind == _LEAVE and detail not in seen:
                stack.append(detail)
    left.reverse()
    return left


def _follow(function, builder: DirectIndexedFunctionBuilder, ends, edges, facts: _Facts) -> dict[int, int]:
    """The reads that have one answer in every run, with it.

    A block is reached only by a way that its last branch can take. The facts
    only grow, so they hold for every run once nothing changes any more. The
    order of the blocks decides how soon that is, not what they are: a block
    comes after those that lead to it, or an exit that many ways share would
    be followed again for each of them.
    """
    every = (1 << len(facts.bits)) - 1
    # Nothing is known of a flag before its first write.
    facts.zero[0] = every
    facts.one[0] = every
    answers: dict[int, int] = {}
    order = _ways_first(edges, facts)
    waiting = {0}
    while waiting:
        for block_id in order:
            if block_id not in waiting:
                continue
            waiting.discard(block_id)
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
                    if facts.escaped & bit or zero & one & ~facts.implied & bit:
                        here[detail] = -1
                    else:
                        here[detail] = 1 if one & bit else 0
                else:
                    _reach(facts, detail, zero, one, waiting)
            answers.update(here)
            targets = edges[block_id]
            choice = _choice(function, builder, ends, here, block_id)
            if choice >= 0:
                targets = [targets[1 - choice]]
            for target in targets:
                _reach(facts, target, zero, one, waiting)
    return {value: answer for value, answer in answers.items() if answer >= 0}


def _reach(facts: _Facts, block_id: int, zero: int, one: int, waiting: set) -> None:
    if block_id in facts.zero:
        zero |= facts.zero[block_id]
        one |= facts.one[block_id]
        if zero == facts.zero[block_id] and one == facts.one[block_id]:
            return
    facts.zero[block_id] = zero
    facts.one[block_id] = one
    waiting.add(block_id)


def _choice(function, builder: DirectIndexedFunctionBuilder, ends, answers, block_id: int) -> int:
    """0 or 1 if the last branch of a block always goes the same way, or -1."""
    record_id = function.blocks[block_id]._instrs[ends[block_id]]._direct_record_id
    meta: CompilerInt4 = builder.record_metadata.get4_unchecked(record_id)
    if meta.first != PARSED_INSTRUCTION_KIND_BR_COND:
        return -1
    return answers.get(builder.terminator_scalars.get_unchecked(meta.second * 8 + 2), -1)


def _close_ways(function, builder: DirectIndexedFunctionBuilder, ends, edges, facts: _Facts, answers) -> bool:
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


def _answer_reads(function, builder: DirectIndexedFunctionBuilder, ends, facts: _Facts, answers) -> set[int]:
    """Put the answers where the reads were used; the reads that are left out then."""
    from .indexed_slots import _patch_operands, _patch_word

    seed: IndexedFunctionSeed = builder.seed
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


def _leave_out(function, builder: DirectIndexedFunctionBuilder, ends, facts: _Facts, gone) -> None:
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


def settle_flags(function, builder: DirectIndexedFunctionBuilder, live, ends, name_to_old, edges) -> bool:
    """Settle the flags of ``function`` in its records; whether a way was closed."""
    bits = _flags_of(builder.seed)
    if not bits:
        return False
    facts = _Facts(builder.seed, bits)
    ways = _ways_out(builder, name_to_old)
    _collect(function, builder, live, ends, ways, facts)
    answers = _follow(function, builder, ends, edges, facts)
    facts.implied = _implied(function, builder, live, ends, edges, ways, facts, answers)
    if facts.implied:
        facts.zero.clear()
        facts.one.clear()
        answers = _follow(function, builder, ends, edges, facts)
    closed = _close_ways(function, builder, ends, edges, facts, answers)
    answered = _answer_reads(function, builder, ends, facts, answers)
    _leave_out(function, builder, ends, facts, _unread_writes(facts, edges, answered))
    return closed
