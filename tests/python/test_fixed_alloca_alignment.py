"""Explicit alignment belongs to a fixed allocation, including after frame packing."""
import re
import subprocess

import pytest

from pcc.backend import BackendUnavailable
from pcc.backend.self_backend_indexed_codec import decode_indexed_module_file, encode_indexed_module_file
from pcc.backend.self_backend_parse import parse_self_backend_module
from pcc.backend.target_objects import emit_indexed_assembly, encode_assembly_object


DARWIN = "arm64-apple-darwin"
LINUX = "x86_64-unknown-linux-gnu"
WINDOWS = "x86_64-pc-windows-msvc"
TARGETS = (LINUX, WINDOWS, DARWIN, "aarch64-unknown-linux-gnu")
MIXED = """declare void @take(ptr, ptr, ptr, ptr)
define void @flags() {
entry:
  %a = alloca i8, align 8
  %b = alloca i8
  %c = alloca i8, align 16
  %d = alloca [3 x i8], align 4
  call void @take(ptr %a, ptr %b, ptr %c, ptr %d)
  ret void
}
"""


def _ir(target, source):
    return f'target triple = "{target}"\n' + source


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("compact", ("0", "1"))
def test_distinct_allocations_keep_their_own_alignment(tmp_path, monkeypatch, target, compact):
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR", "1")
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR_COMPACT", compact)
    module = parse_self_backend_module(_ir(target, MIXED))
    path = str(tmp_path / "slots.pidx")
    encode_indexed_module_file(path, module)
    loaded = decode_indexed_module_file(path)
    text = emit_indexed_assembly(loaded)
    assert text == emit_indexed_assembly(module)
    assert encode_assembly_object(text, target)
    if target in (LINUX, WINDOWS):
        registers = ("rdi", "rsi", "rdx", "rcx") if target == LINUX else ("rcx", "rdx", "r8", "r9")
        places = dict(re.findall(r"lea (\w+), \[rbp - (\d+)\]", text))
    else:
        registers = ("x0", "x1", "x2", "x3")
        places = dict(re.findall(r"sub (x\d+), x29, #(\d+)", text))
    offsets = [int(places[name]) for name in registers]
    occupied = set()
    for offset, width, alignment in zip(offsets, (1, 1, 1, 3), (8, 1, 16, 4), strict=True):
        assert offset >= width and offset % alignment == 0, text
        extent = range(offset - width, offset)
        assert occupied.isdisjoint(extent), text
        occupied.update(extent)
    if compact == "1" and target in (LINUX, WINDOWS):
        # The other i8 did not inherit its neighbours' alignment.
        assert max(offsets) <= 16 and offsets[1] % 8 != 0


@pytest.mark.parametrize("target", (LINUX, WINDOWS))
def test_three_escaping_bytes_do_not_lose_word_alignment(target):
    source = """declare void @take(ptr, ptr, ptr)
define void @flags() {
entry:
  %a = alloca i8, align 8
  %b = alloca i8, align 8
  %c = alloca i8, align 8
  call void @take(ptr %a, ptr %b, ptr %c)
  ret void
}
"""
    text = emit_indexed_assembly(parse_self_backend_module(_ir(target, source)))
    offsets = [int(s) for s in re.findall(r"lea \w+, \[rbp - (\d+)\]", text)]
    assert len(offsets) == 3 and len(set(offsets)) == 3
    assert all(place % 8 == 0 for place in offsets), text


@pytest.mark.parametrize("bad", ("0", "3", "24", "8, align 4", "%n"))
def test_invalid_alignment_is_diagnosed_instead_of_discarded(bad):
    with pytest.raises(BackendUnavailable, match="align"):
        parse_self_backend_module(_ir(LINUX, MIXED.replace("align 8", "align " + bad)))


OVERALIGNED = """define i32 @main() {
entry:
  %a = alloca i8, align 16
  %b = alloca i8, align 32
  %c = alloca i8, i64 2, align 64
  %end = getelementptr i8, ptr %c, i64 1
  store i8 11, ptr %a, align 16
  store i8 13, ptr %b, align 32
  store i8 18, ptr %end
  %pa = ptrtoint ptr %a to i64
  %pb = ptrtoint ptr %b to i64
  %pc = ptrtoint ptr %c to i64
  %lo = and i64 %pa, 15
  %mid = and i64 %pb, 31
  %hi = and i64 %pc, 63
  %mask = or i64 %lo, %mid
  %bad = or i64 %mask, %hi
  %av = load i8, ptr %a, align 16
  %bv = load i8, ptr %b, align 32
  %cv = load i8, ptr %end
  %ab = add i8 %av, %bv
  %sum = add i8 %ab, %cv
  %value = zext i8 %sum to i32
  %ok = icmp eq i64 %bad, 0
  %result = select i1 %ok, i32 %value, i32 99
  ret i32 %result
}
"""


@pytest.mark.parametrize("target", TARGETS)
def test_fixed_alignment_beyond_the_frame_keeps_a_fixed_frame(target):
    module = parse_self_backend_module(_ir(target, OVERALIGNED))
    text = emit_indexed_assembly(module)
    assert "llvm.pcc.dynamic" not in text and "llvm.pcc.x86.dynamic" not in text
    assert encode_assembly_object(text, target)


@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_owned_program_observes_aligned_and_disjoint_addresses(tmp_path):
    from pcc.backend.macho_exec import link_executable
    from pcc.backend.owned_object_emit import emit_owned_object

    program = tmp_path / "alignment"
    obj = emit_owned_object(_ir(DARWIN, OVERALIGNED), DARWIN)
    program.write_bytes(link_executable([obj], entry="_main"))
    program.chmod(0o755)
    result = subprocess.run([str(program)], capture_output=True, timeout=15)
    assert (result.returncode, result.stdout, result.stderr) == (42, b"", b"")
