"""The registers of the x86-64 allocator against the proof about its points."""

from __future__ import annotations

from pcc.backend.self_backend_x86_mir import _first_free, allocate_x86_mir
from pcc.proof.live_points import Defined, Left, Needed, Passed, fits, held, number, rows, within
from pcc.proof.session import Session
from tests.python.test_x86_mir_error_exits import _random_machine_function

#: The theorems as they are to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.live_points import Step, fits, held, never_two, number, rows, rows_hold, within
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Nat


def the_walk_finds_each_point(steps: list[Step], point: Nat) -> Eq[within(point, rows(steps, False, 0, 0)), held(steps, False, 0, point)]:
    return rows_hold(steps, False, 0, 0, point, Refl())


def a_point_of_a_register_has_one_value(taken: Bool, values: list[Bool], fit: Eq[fits(taken, values), True]) -> Eq[number(taken, values) <= 1, True]:
    return never_two(taken, values, fit)
'''


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


def _steps(mir, allocation, value):
    """The allocator's walk over the whole function, seen from one value."""
    steps, live = [], False
    for block in mir.blocks:
        number_ = block.block_id
        below = bool(allocation.live_out[number_] >> value & 1) or value in block.terminator_inputs
        if below != live:
            steps.append(Needed() if below else Left())
        live = below
        for position in range(len(block.instructions) - 1, -1, -1):
            operation = block.instructions[position]
            after = bool(allocation.instruction_live_after[number_][position] >> value & 1)
            if after and not live:
                steps.append(Needed())
            live = after
            if operation.result >= 0:
                steps.append(Defined() if operation.result == value else Passed())
                live = live and operation.result != value
            if operation.clobbers:
                steps.append(Passed())
            if value in operation.inputs and not live:
                steps.append(Needed())
                live = True
        if block.phi_defs:
            steps.append(Defined() if value in block.phi_defs else Passed())
            live = live and value not in block.phi_defs
    return steps


def test_no_point_of_a_register_is_held_twice():
    shared = 0
    for seed in range(60):
        mir = _random_machine_function(seed)
        allocation = allocate_x86_mir(mir)
        runs = [rows(_steps(mir, allocation, value), False, 0, 0) for value in range(len(mir.values))]
        points = max(end for run in runs for _begin, end in run)
        for value, run in enumerate(runs):
            steps = _steps(mir, allocation, value)
            assert [within(point, run) for point in range(points)] == [held(steps, False, 0, point) for point in range(points)]
        for register in range(16):
            holders = [run for value, run in enumerate(runs) if allocation.registers[value] == register]
            shared += len(holders) > 1
            for point in range(points):
                here = [within(point, run) for run in holders]
                assert fits(False, here) and number(False, here) <= 1
    assert shared > 100


def test_a_run_of_points_is_that_run_of_bits():
    for begin in range(6):
        for end in range(begin, 9):
            points = ((1 << (end - begin)) - 1) << begin
            assert [bool(points >> point & 1) for point in range(12)] == [
                within(point, [(begin, end)]) for point in range(12)]


def test_the_first_register_that_is_free_there():
    held_ = [0b0110, 0b1000, 0b0001, 0]
    assert _first_free((0, 1, 2), 0b1111, held_, 0b0010) == 1
    assert _first_free((-1, 0, 2), 0b1111, held_, 0b0100) == 2
    assert _first_free((0, 1), 0b1101, held_, 0b0010) == -1
    assert _first_free((), 0b1111, held_, 0) == -1
