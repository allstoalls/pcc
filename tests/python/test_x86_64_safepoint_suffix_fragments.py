"""Canonical x64 call suffix order without deleting a growing function list."""
import pytest

from pcc.backend import self_backend_emit as emit
from pcc.backend import self_backend_precise_stackmaps as maps
from pcc.backend import self_backend_x86_64_linux as x86
from pcc.backend.self_backend_indexed_codec import (
    decode_indexed_module_file, encode_indexed_module_file,
)
from pcc.backend.self_backend_parse import parse_self_backend_module
from pcc.backend.target_objects import emit_indexed_assembly, emit_x86_64_streamed_module
from tests.python.test_stackmap_global_index import source_text


pytestmark = pytest.mark.usefixtures("precise_stackmap_tables", "slot_route")


class _AppendOnly(list):
    """Independent structural test: function-prefix mutation is prohibited."""

    def __delitem__(self, index):
        raise AssertionError("function prefix deletion")

    def __setitem__(self, index, value):
        raise AssertionError("function prefix rewrite")


@pytest.mark.parametrize("instruction,suffix", [
    ([], []),
    ([], [".Llabel:"]),
    (["  mov rax, rbx"], []),
    (["  mov rax, rbx"], [".Llabel:", "  reload"]),
    (["  call fn"], [".Llabel:", "  reload"]),
    (["  call fn", "  mov rbx, rax"], []),
    (["  call fn", "  mov rbx, rax"], ["  reload"]),
    (["  call fn", "  mov rbx, rax"], [".Llabel:", "  reload"]),
    (["  call fn", "  mov rbx, rax"], ["  reload1", ".L1:", "  reload2", ".L2:"]),
    (["  call first", "  mov rax, rbx", "  call second", "  mov rbx, rax"],
     [".L1:", "  reload", ".L2:"]),
    (["  bl fn", "  mov x0, x1"], [".Llabel:"]),
    (["  blr x0", "  mov x0, x1"], [".Llabel:"]),
])
def test_fragment_publication_matches_original_tail(instruction, suffix):
    # Prefix deliberately ends in a call, to prove it cannot be selected.
    prefix = ["before"] * 128 + ["  call prefix"]
    wanted = prefix + instruction + suffix
    emit._record_call_safepoint_at_return(
        wanted, len(prefix), len(prefix) + len(instruction),
    )
    actual = _AppendOnly(prefix)
    saved_instruction, saved_suffix = list(instruction), list(suffix)
    emit._append_x86_instruction_suffix(actual, instruction, suffix)
    assert actual == wanted
    assert instruction == saved_instruction and suffix == saved_suffix


@pytest.fixture
def sidecar(tmp_path):
    path = tmp_path / "routes.pidx"
    encode_indexed_module_file(
        str(path), parse_self_backend_module(
            source_text(shape="derived", triple="x86_64-linux-gnu", functions=3),
        ),
    )
    return path


@pytest.mark.parametrize("streamed", [False, True])
def test_actual_canonical_x64_route_matches_legacy(sidecar, monkeypatch, streamed):
    def run():
        module = decode_indexed_module_file(str(sidecar))
        if streamed:
            return emit_x86_64_streamed_module(module).encode_object(None)
        return emit_indexed_assembly(module)

    original = x86.emit_function_blocks

    def legacy(func, **kwargs):
        kwargs.pop("_indexed_x86_routes", False)
        return original(func, **kwargs)

    # Original helper remains the full compatibility oracle.
    with monkeypatch.context() as old:
        old.setattr(x86, "emit_function_blocks", legacy)
        expected = run()
    seen = []
    append = emit._append_x86_instruction_suffix

    def observe(lines, instruction, suffix):
        seen.append((len(instruction), len(suffix)))
        return append(lines, instruction, suffix)

    monkeypatch.setattr(emit, "_append_x86_instruction_suffix", observe)
    assert run() == expected
    assert seen and all(suffix > 0 for _, suffix in seen)


def test_custom_plan_keeps_original_tail_owner(sidecar, monkeypatch):
    calls = []
    original = maps.FunctionStackMapPlan.build_line_index

    def custom(self):
        calls.append(self.function_name)
        return original(self)

    def forbidden(*_):
        pytest.fail("custom plan entered private canonical fragment route")

    monkeypatch.setattr(maps.FunctionStackMapPlan, "build_line_index", custom)
    monkeypatch.setattr(emit, "_append_x86_instruction_suffix", forbidden)
    emit_indexed_assembly(decode_indexed_module_file(str(sidecar)))
    assert calls


def test_custom_instruction_list_keeps_full_tail_owner(sidecar, monkeypatch):
    class OtherList(list):
        pass

    original = x86._emit_exact_indexed_instruction_parts
    calls = []

    def custom(*args, **kwargs):
        calls.append(1)
        return OtherList(original(*args, **kwargs))

    def forbidden(*_):
        pytest.fail("non-exact instruction list entered fragment route")

    baseline = emit_indexed_assembly(decode_indexed_module_file(str(sidecar)))
    monkeypatch.setattr(x86, "_emit_exact_indexed_instruction_parts", custom)
    monkeypatch.setattr(emit, "_append_x86_instruction_suffix", forbidden)
    assert emit_indexed_assembly(decode_indexed_module_file(str(sidecar))) == baseline
    assert calls
