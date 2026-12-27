"""The places of a compacted frame: none shares a byte with another, and what is used most lies near."""

from __future__ import annotations

import pytest

from pcc.backend import self_backend_x86_64_linux as x86
from pcc.backend import self_backend_x86_mir_frame as frame
from tests.python.test_x86_inline_error_edges import _direct_module

NAMES = [f"name{number}" for number in range(40)]
SOURCE = (
    "def many(source, other):\n"
    + "".join(f"    {name} = source[{number}]\n" for number, name in enumerate(NAMES))
    + "".join("    name7 = name7 + other[name7]\n" for _ in range(12))
    + "    return [" + ", ".join(NAMES) + "]\n\n\n"
    "def few(source):\n    first = source[0]\n    return first + source[1]\n"
)


@pytest.mark.parametrize("triple", ["x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc"])
def test_what_a_normal_run_uses_most_is_within_a_byte_of_the_frame_pointer(tmp_path, monkeypatch, triple):
    module = _direct_module(tmp_path, monkeypatch, triple, SOURCE)
    seen = {}
    plan = frame.plan_x86_mir_frame

    def observed(func, stack_map, mir, allocation, **options):
        layout = plan(func, stack_map, mir, allocation, **options)
        kernel = frame.get_indexed_function_kernel(func)
        groups = [(low, high, 1) for low, high, _shift in layout.remaps]
        seen[func.name] = (layout, frame._uses_by_place(kernel, mir, allocation, groups))
        return layout

    monkeypatch.setattr(frame, "plan_x86_mir_frame", observed)
    x86._emit_x86_64_module("", windows="windows" in triple, module=module)
    assert {"user_edges_many", "user_edges_few"} <= set(seen)
    for name, (layout, uses) in seen.items():
        places = sorted((low - shift, high - shift) for low, high, shift in layout.remaps)
        assert all(before[1] <= after[0] for before, after in zip(places, places[1:])), name
        assert not places or 0 <= places[0][0] and places[-1][1] <= layout.new_size, name
        # A whole word stays at a whole word.
        assert all(shift % 8 == 0 for low, high, shift in layout.remaps if high - low >= 8), name

    layout, uses = seen["user_edges_many"]
    assert layout.new_size > 256
    near = [count for (low, high, shift), count in zip(layout.remaps, uses) if high - shift <= 128 and high - low == 8]
    far = [count for (low, high, shift), count in zip(layout.remaps, uses) if high - shift > 128 and high - low == 8]
    assert near and far and min(near) >= max(far)
