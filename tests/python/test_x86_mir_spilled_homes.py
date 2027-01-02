"""Spilled values of the typed x86-64 route that are live together have separate homes.

The frame plan lets values of one block share a home in the order of the
source. Selection then moves work: a load does the extension that reads it, and
a memory operand takes in the address that was computed before. Both change
where a value is live. tests/c/test_gnu_vector_types.py runs such a function.
"""

import pytest

from pcc.backend import self_backend_x86_64_linux as x64
from pcc.backend.self_backend_parse import parse_self_backend_module
from pcc.backend.self_backend_precise_stackmaps import build_function_stack_map_plan
from pcc.backend.self_backend_prepare import prepare_parsed_module_for_target
from pcc.backend.self_backend_x86_mir import SYSV_ABI, WIN64_ABI, allocate_x86_mir, build_x86_mir
from pcc.backend.self_backend_x86_mir_frame import homes_apart, plan_x86_mir_frame, remapped_mir_values
from tests.python.x86_mir_support import interference

COUNT = 24
HEADER = 'target triple = "x86_64-unknown-linux-gnu"\n'


def _widened_numbers():
    """Every number is loaded first; the source widens each where it is used."""
    lines = []
    for index in range(COUNT):
        lines += [f"  %p{index} = getelementptr i16, ptr %a, i64 {index}",
                  f"  %n{index} = load i16, ptr %p{index}, align 2"]
    for index in range(COUNT):
        lines += [f"  %w{index} = sext i16 %n{index} to i32", f"  %s{index} = add i32 %w{index}, {index}",
                  f"  %t{index} = trunc i32 %s{index} to i16"]
    for index in range(COUNT):
        lines += [f"  %q{index} = getelementptr i16, ptr %o, i64 {index}",
                  f"  store i16 %t{index}, ptr %q{index}, align 2"]
    return "define void @work(ptr %a, ptr %o) {\nentry:\n" + "\n".join(lines) + "\n  ret void\n}\n"


def _addresses_read_late():
    """Every address is computed first; the items are read after other values took the homes of their bases."""
    lines = []
    for index in range(COUNT):
        lines += [f"  %x{index} = mul i64 %i, {index + 3}", f"  %b{index} = getelementptr i8, ptr %a, i64 %x{index}",
                  f"  %f{index} = getelementptr i8, ptr %b{index}, i64 16"]
    for index in range(COUNT):
        lines += [f"  %y{index} = mul i64 %i, {index + 40}", f"  %c{index} = getelementptr i8, ptr %a, i64 %y{index}"]
    total = "0"
    for index in range(COUNT):
        lines += [f"  %l{index} = load i64, ptr %f{index}, align 8", f"  %m{index} = load i64, ptr %c{index}, align 8",
                  f"  %u{index} = xor i64 %l{index}, %m{index}", f"  %v{index} = add i64 {total}, %u{index}"]
        total = f"%v{index}"
    lines += [f"  store i64 {total}, ptr %o, align 8"]
    return "define void @work(ptr %a, ptr %o, i64 %i) {\nentry:\n" + "\n".join(lines) + "\n  ret void\n}\n"


SOURCES = pytest.mark.parametrize("source", (_widened_numbers(), _addresses_read_late()), ids=("widened", "addresses"))


def _machine_function(source, abi=SYSV_ABI):
    module = prepare_parsed_module_for_target(
        parse_self_backend_module(HEADER + source), aggregate_returned_indirect=x64._aggregate_returned_indirect)
    func = module.functions[0]
    func.platform_frame_extra = 16 + x64.CALLEE_SAVED_AREA_SIZE
    plan = build_function_stack_map_plan(func, module.globals_, target="x86_64-linux")
    mir = build_x86_mir(func, plan, abi)
    assert mir is not None
    return func, plan, mir


def _shared(mir, registers, rows):
    """The pairs of values that are live together and lie in the same bytes of the frame."""
    spilled = [value for value in mir.values
               if value.used and registers[value.value_id] < 0 and not value.addressable and value.home >= value.width]
    return [(value.value_id, other.value_id) for value in spilled for other in spilled
            if other.value_id in rows[value.value_id]
            and value.home - value.width < other.home and other.home - other.width < value.home]


@pytest.mark.parametrize("abi", (SYSV_ABI, WIN64_ABI), ids=("linux", "windows"))
@SOURCES
def test_no_two_values_that_are_live_together_share_a_home(source, abi):
    func, plan, mir = _machine_function(source, abi)
    rows, _allowed = interference(mir)
    allocation = allocate_x86_mir(mir)
    assert _shared(mir, allocation.registers, rows), "the source keeps every home apart: it tests nothing"
    size = func.frame_size
    separate, nominal = homes_apart(func, mir, allocation)
    assert nominal > size == func.frame_size
    assert not _shared(separate, allocation.registers, rows)
    # Nor does the compact frame, where the homes have their final places.
    layout = plan_x86_mir_frame(func, plan, separate, allocation)
    assert not _shared(remapped_mir_values(separate, layout, allocation), allocation.registers, rows)
    assert all(value.home <= layout.new_size for value in remapped_mir_values(separate, layout, allocation).values
               if allocation.registers[value.value_id] < 0)


def test_a_pinned_value_keeps_its_home_or_the_function_keeps_its_order():
    """What a stack map names cannot move: another value does, and of two that it names neither."""
    func, _plan, mir = _machine_function(_widened_numbers())
    allocation = allocate_x86_mir(mir)
    value, number = allocation.apart[0]
    home = mir.values[value].home
    first = next(other.value_id for other in mir.values
                 if other.home == home and other.value_id != value and allocation.registers[other.value_id] < 0)
    mir.pinned = (value,)
    moved = allocate_x86_mir(mir)
    assert value not in dict(moved.apart)
    assert homes_apart(func, mir, moved)[0].values[value].home == home
    mir.pinned = (value, first)
    assert allocate_x86_mir(mir).apart is None
