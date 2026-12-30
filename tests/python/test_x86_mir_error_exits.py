"""Register allocation of the typed x86-64 route across inline error edges.

The allocator states what is live; this module checks what is read. It follows
every path of the machine records, keeps the value that each register holds,
and demands at each use that the register still holds the value coloured to it.
A path that leaves a block at an error edge starts from what the registers held
at that edge, not at the end of the block.
"""
from __future__ import annotations

import random

import pytest

from pcc.backend import self_backend_x86_64_linux as x86
from pcc.backend import self_backend_x86_mir_emit as emit
from pcc.backend.self_backend_x86_mir import (
    X86MIRBlock, X86MIRExit, X86MIRFunction, X86MIRInstruction, X86MIRValue, allocate_x86_mir,
)
from pcc.proof.error_exits import Define, Leave, before
from tests.python.test_x86_inline_error_edges import _direct_module
from tests.python.x86_mir_support import assert_colours_exactly

_SOURCE = """
def pick(items, key, other):
    total = 0
    for name in items:
        try:
            value = items[name]
            total += int(value) * len(name)
        except ValueError:
            total -= other[key]
        finally:
            key = name
    return total, key


def parse(text, base, pairs):
    left, right = text.split(':')
    first = int(left, base)
    second = int(right, base)
    for a, b in pairs:
        first, second = second + int(a), first - int(b)
        if first > second:
            continue
        text = left + right
    return [first, second, text, base, len(pairs)]


def unwind(open_file, names):
    done = []
    for name in names:
        with open_file(name) as file:
            done.append(file.read().strip().upper())
    return done


def mix(names, a, b, c, d, e):
    for name in names:
        a, b, c = b + c, c - d, d * e
        d, e = names[a] + b, names[b] - a
        names[c] = [a, b, c, d, e, name]
        a, b, c, d, e = e % 7, d & a, a | b, b ^ c, c + d
    return a + b + c + d + e
"""


def _allocation_errors(mir, registers):
    """The uses that some path reaches with another value in the register."""
    entry = {}
    for argument in mir.arguments:
        if registers[argument] >= 0:
            entry.setdefault(registers[argument], set()).add(argument)
    states = {0: {register: frozenset(values) for register, values in entry.items()}}
    pending = [0]
    errors = set()

    def flow(target, state):
        known = states.get(target)
        merged = state if known is None else {
            register: values & state[register] for register, values in known.items() if register in state}
        if merged != known:
            states[target] = merged
            pending.append(target)

    def read(state, value, place):
        if value >= 0 and registers[value] >= 0 and value not in state.get(registers[value], ()):
            errors.add((place, value))

    while pending:
        block = mir.blocks[pending.pop()]
        state = dict(states[block.block_id])
        for position, operation in enumerate(block.instructions):
            place = block.block_id, position
            for value in operation.inputs:
                read(state, value, place)
            for register in range(16):
                if operation.clobbers >> register & 1:
                    state.pop(register, None)
            if operation.result >= 0 and registers[operation.result] >= 0:
                state[registers[operation.result]] = frozenset((operation.result,))
            for leave in block.exits:
                if leave.position == position:
                    read(state, leave.condition, place)
                    flow(leave.target, dict(state))
        for value in block.terminator_inputs:
            read(state, value, (block.block_id, "end"))
        for successor in block.successors:
            moved = dict(state)
            for phi, _type, incoming in mir.edge_copies.get((block.block_id, successor), ()):
                read(state, incoming, (block.block_id, successor))
                if registers[phi] >= 0:
                    moved[registers[phi]] = frozenset((phi,))
            flow(successor, moved)
    return errors


def _machine_functions(tmp_path, monkeypatch, triple):
    """The machine records of each function as the emitter builds them."""
    module = _direct_module(tmp_path, monkeypatch, triple, _SOURCE)
    built = []
    build = emit.build_x86_mir

    def observed(function, *args):
        mir = build(function, *args)
        assert mir is not None, function.name
        built.append(mir)
        return mir

    monkeypatch.setattr(emit, "build_x86_mir", observed)
    x86._emit_x86_64_module("", windows="windows" in triple, module=module)
    return built


def _without_exits(mir):
    """The records an allocator sees that does not know the edges."""
    blocks = tuple(X86MIRBlock(
        block.block_id, block.instructions, block.phi_defs, block.terminator_kind,
        block.terminator_inputs, block.successors) for block in mir.blocks)
    return X86MIRFunction(
        mir.values, blocks, mir.arguments, mir.edge_uses, mir.edge_copies, mir.pinned, mir.pair_extracts,
        mir.pair_values, mir.root_offsets, mir.selection, mir.returned, mir.abi)


@pytest.mark.parametrize("triple", ["x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc"])
def test_every_register_read_finds_its_value(tmp_path, monkeypatch, triple):
    built = _machine_functions(tmp_path, monkeypatch, triple)
    assert sum(len(block.exits) for mir in built for block in mir.blocks) > 20
    for mir in built:
        assert not _allocation_errors(mir, allocate_x86_mir(mir).registers)


def _steps(mir, live_in, block):
    """The block as ``pcc.proof.error_exits`` states it, with each step's position."""
    exits = {leave.position: leave for leave in block.exits}
    steps = []
    for position, operation in enumerate(block.instructions):
        reads = [value for value in operation.inputs if value >= 0]
        # A value ID that no record has stands for an instruction without a result.
        value = operation.result if operation.result >= 0 else len(mir.values)
        steps.append((position, Define(value, reads, None, None, None)))
        if position in exits:
            leave = exits[position]
            needs = live_in[leave.target]
            steps.append((None, Leave(lambda v, needs=needs: bool(needs >> v & 1), leave.condition)))
    return steps


def _check_walk(mir):
    """The allocator's sets are those of ``before``, the walk that is proved."""
    allocation = allocate_x86_mir(mir)
    for block in mir.blocks:
        needed = {value for value in block.terminator_inputs if value >= 0}
        needed.update(value for value in range(len(mir.values)) if allocation.live_out[block.block_id] >> value & 1)
        steps = _steps(mir, allocation.live_in, block)
        for index, (position, _step) in enumerate(steps):
            if position is None:
                continue
            rest = [step for _position, step in steps[index + 1:]]
            live = allocation.instruction_live_after[block.block_id][position]
            assert [bool(live >> value & 1) for value in range(len(mir.values))] == [
                before(rest, needed.__contains__, value) for value in range(len(mir.values))]
        whole = [step for _position, step in steps]
        assert [bool(allocation.live_in[block.block_id] >> value & 1) for value in range(len(mir.values))] == [
            value not in block.phi_defs and before(whole, needed.__contains__, value) for value in range(len(mir.values))]


def test_the_allocator_walks_as_the_proof_does(tmp_path, monkeypatch):
    for seed in range(120):
        _check_walk(_random_machine_function(seed))
    small = [mir for mir in _machine_functions(tmp_path, monkeypatch, "x86_64-unknown-linux-gnu") if len(mir.values) < 120]
    assert any(block.exits for mir in small for block in mir.blocks)
    for mir in small:
        _check_walk(mir)


def test_every_block_is_placed_once_and_runs_on(tmp_path, monkeypatch):
    orders = []
    order_blocks = emit.ordered_blocks

    def observed(kernel, blocks):
        order = order_blocks(kernel, blocks)
        orders.append((blocks, order))
        return order

    monkeypatch.setattr(emit, "ordered_blocks", observed)
    _machine_functions(tmp_path, monkeypatch, "x86_64-unknown-linux-gnu")
    joined = kept = 0
    for blocks, order in orders:
        assert sorted(block.block_id for block in order) == list(range(len(blocks))) and order[0].block_id == 0
        joined += sum(second.block_id in first.successors for first, second in zip(order, order[1:]))
        kept += sum(second.block_id in first.successors for first, second in zip(blocks, blocks[1:]))
    # Far fewer ways through a function need a jump than in source order.
    assert joined > kept * 1.2, (joined, kept)


def _random_machine_function(seed):
    """A run of blocks that defines values, reads earlier ones, and leaves at
    random places for blocks that read what the rest of the run may not."""
    source = random.Random(seed)
    values, blocks, copies, uses = 0, [], {}, {}
    known = []
    run = source.randrange(2, 5)
    cold = [[] for _ in range(source.randrange(1, 4))]
    call = (1 << 0 | 1 << 1 | 1 << 2 | 1 << 6 | 1 << 7 | 1 << 8 | 1 << 9)
    for number in range(run):
        operations, exits, phis = [], [], ()
        if number:
            phis, incoming = (values,), source.choice(known)
            copies[number - 1, number] = ((values, 0, incoming),)
            uses[number - 1, number] = (incoming,)
            known.append(values)
            values += 1
        for position in range(source.randrange(3, 9)):
            inputs = tuple(source.sample(known, min(len(known), source.randrange(3))))
            clobbers = call if source.random() < 0.3 else 0
            operations.append(X86MIRInstruction(
                len(operations), 0, values, inputs, clobbers, (), 0 if clobbers else -1, False, False))
            if source.random() < 0.4:
                target = source.randrange(len(cold))
                cold[target].append(tuple(known))
                exits.append(X86MIRExit(position, values, run + target, len(exits)))
            known.append(values)
            values += 1
        last = number + 1 == run
        blocks.append(X86MIRBlock(
            number, tuple(operations), phis, 0, (known[-1],) if last else (), () if last else (number + 1,),
            tuple(exits)))
    for number, reached in enumerate(cold):
        # Only what every way in defines may be read there.
        common = sorted(set.intersection(*map(set, reached))) if reached else []
        read = tuple(source.sample(common, min(len(common), 4)))
        blocks.append(X86MIRBlock(run + number, (), (), 0, read, ()))
    read = {value for block in blocks for operation in block.instructions for value in operation.inputs}
    read.update(value for block in blocks for value in block.terminator_inputs)
    read.update(leave.condition for block in blocks for leave in block.exits)
    read.update(value for edge in uses.values() for value in edge)
    records = tuple(X86MIRValue(value, 0, 8, False, -1, False, value in read) for value in range(values))
    return X86MIRFunction(records, tuple(blocks), (), uses, copies, (), {}, (), ())


def test_random_runs_keep_what_a_cold_block_reads():
    unaware = 0
    for seed in range(300):
        mir = _random_machine_function(seed)
        assert not _allocation_errors(mir, allocate_x86_mir(mir).registers), seed
        # The check has to notice an allocator that forgets the edges.
        unaware += bool(_allocation_errors(
            mir, allocate_x86_mir(_without_exits(mir)).registers))
    assert unaware > 100, unaware


def test_a_value_is_without_a_register_only_when_its_neighbours_have_them(tmp_path, monkeypatch):
    without = 0
    for mir in _machine_functions(tmp_path, monkeypatch, "x86_64-unknown-linux-gnu"):
        without += assert_colours_exactly(mir)[2]
    assert without
    for seed in range(300):
        assert_colours_exactly(_random_machine_function(seed))
