"""An x86 frame-slot reload right after its store becomes a register move.

Every SSA value lives in a stack slot, so a definition's store is usually
followed by a reload of the same slot. The store must stay (the slot is the
value's home for stack maps and later uses); only an adjacent reload of the
same slot and width is forwarded.
"""
from __future__ import annotations

import pytest

from pcc.backend.self_backend_x86_64_linux import (
    _forward_adjacent_frame_store_load,
    _parse_frame_transfer,
)


# What is checked here belongs to that route.
pytestmark = pytest.mark.usefixtures("slot_route")


def test_parse_frame_transfer_reads_store_and_load():
    assert _parse_frame_transfer("  mov QWORD PTR [rbp - 24], rax") == (True, 8, 24, "rax")
    assert _parse_frame_transfer("  mov ecx, DWORD PTR [rbp - 8]") == (False, 4, 8, "ecx")
    assert _parse_frame_transfer("  mov r9b, BYTE PTR [rbp - 1]") == (False, 1, 1, "r9b")
    # Width and register size must agree; other bases, immediates and SSE
    # moves are not frame transfers.
    assert _parse_frame_transfer("  mov QWORD PTR [rbp - 8], eax") is None
    assert _parse_frame_transfer("  mov QWORD PTR [rsp + 8], rax") is None
    assert _parse_frame_transfer("  mov QWORD PTR [rbp - 8], 0") is None
    assert _parse_frame_transfer("  movsd QWORD PTR [rbp - 8], xmm0") is None
    assert _parse_frame_transfer("  mov rbx, QWORD PTR [rbp - 8]") is None


def test_adjacent_reload_becomes_register_move_or_disappears():
    assert _forward_adjacent_frame_store_load([
        "  mov QWORD PTR [rbp - 16], rax",
        "  mov rcx, QWORD PTR [rbp - 16]",
        "  mov DWORD PTR [rbp - 20], edx",
        "  mov edx, DWORD PTR [rbp - 20]",
    ]) == [
        "  mov QWORD PTR [rbp - 16], rax",
        "  mov rcx, rax",
        "  mov DWORD PTR [rbp - 20], edx",
        "  mov edx, edx",
    ]


@pytest.mark.parametrize("before, move", (
    ("  mov rdx, rax", ["  mov edx, edx"]),
    ("  mov ecx, eax", ["  mov edx, edx"]),
    ("  cmp edx, eax", ["  mov edx, edx"]),
    ("  shl edx, cl", ["  mov edx, edx"]),
    ("  imul edx", ["  mov edx, edx"]),
    ("  imul edx, eax", []),
    ("  mov edx, eax", []),
    ("  add edx, eax", []),
    ("  movzx edx, al", []),
))
def test_forwarded_32_bit_reload_still_clears_the_upper_half(before, move):
    store, load = "  mov DWORD PTR [rbp - 20], edx", "  mov edx, DWORD PTR [rbp - 20]"
    assert _forward_adjacent_frame_store_load([before, store, load]) == [before, store, *move]


def test_zero_extension_of_a_truncated_argument_clears_the_upper_half():
    from pcc.backend.self_backend_x86_64_linux import emit_x86_64_linux_asm

    assembly = emit_x86_64_linux_asm('''target triple = "x86_64-unknown-linux-gnu"
define i64 @low(i64 %a, i64 %b, i64 %c, i64 %d, i64 %e, i64 %f, i64 %g) {
entry:
  %low = trunc i64 %g to i32
  %wide = zext i32 %low to i64
  ret i64 %wide
}
''')
    assert any(line.startswith("  mov r10d, e") for line in assembly.splitlines()), assembly


def test_reload_is_kept_unless_adjacent_same_slot_and_width():
    lines = [
        "  mov QWORD PTR [rbp - 16], rax",
        "  mov rcx, QWORD PTR [rbp - 24]",
        "  mov QWORD PTR [rbp - 32], rax",
        "  mov ecx, DWORD PTR [rbp - 32]",
        "  mov QWORD PTR [rbp - 40], rax",
        ".Lblock_7:",
        "  mov rcx, QWORD PTR [rbp - 40]",
        "  mov QWORD PTR [rbp - 48], rax",
        "  call pcc_helper",
        "  mov rcx, QWORD PTR [rbp - 48]",
    ]
    assert _forward_adjacent_frame_store_load(lines) == lines


def test_sparse_forward_keeps_non_frame_rows_out_of_projection(monkeypatch):
    from pcc.backend import self_backend_x86_64_linux as owner

    seen = []
    original = owner._parse_frame_transfer

    def record(line):
        seen.append(line)
        return original(line)

    monkeypatch.setattr(owner, "_parse_frame_transfer", record)
    lines = ["", ".Lentry:", "  call helper", "  mov rax, rcx",
             "\t mov QWORD PTR [rbp - 8], rax  ",
             "\t mov rcx, QWORD PTR [rbp - 8]  ", "  ret"]
    assert owner._forward_adjacent_frame_store_load(lines) == lines[:5] + [
        "  mov rcx, rax", "  ret"]
    assert seen == lines[4:6]


def test_frame_transfer_parser_has_no_temporary_pair_tuples():
    # The actual native class_gen census attributed 1,749,946 tuple
    # allocations to this parser. Keep its returned four-field tuple API,
    # but not the two directional candidates' temporary tuple-of-tuples.
    import ast
    import inspect
    parser = ast.parse(inspect.getsource(_parse_frame_transfer))
    assert not any(isinstance(node, ast.For) and isinstance(node.iter, ast.Tuple)
                   for node in ast.walk(parser))


def test_frame_transfer_directions_agree_with_previous_parser():
    from pcc.backend import self_backend_x86_64_linux as owner

    def previous(line):
        text = line.strip()
        if not text.startswith("mov "):
            return None
        operands = text[4:]
        comma = operands.find(", ")
        if comma < 0:
            return None
        first, second = operands[:comma], operands[comma + 2:]
        for is_store, memory, register in ((True, first, second), (False, second, first)):
            marker = memory.find(" PTR [rbp - ")
            if marker <= 0 or not memory.endswith("]"):
                continue
            width = owner._FRAME_TRANSFER_WIDTHS.get(memory[:marker], 0)
            offset = memory[marker + 12:-1]
            if width and offset.isdecimal() and owner._FRAME_TRANSFER_REG_SIZES.get(register, 0) == width:
                return is_store, width, int(offset), register
        return None

    lines = ["", "mov", "not a move", "mov rax, rcx", "movsd xmm0, xmm1"]
    for width in ("QWORD", "DWORD", "WORD", "BYTE", "XMMWORD"):
        for register in ("rax", "ecx", "dx", "r9b", "0", "xmm0", "rbx"):
            for offset in ("0", "8", "0008", "１２", "123456789012345678901", "xyz"):
                mem = f"{width} PTR [rbp - {offset}]"
                lines.extend((f"  mov {mem}, {register}  ", f"\t mov {register}, {mem}",
                              f"  mov {mem}, {register}", f"  mov {register}, {mem}"))
    assert [_parse_frame_transfer(line) for line in lines] == [previous(line) for line in lines]


def test_canonical_frame_transfer_never_strips_generated_lines():
    import sys

    calls = []
    previous = sys.getprofile()
    def profile(frame, event, arg):
        if event == "c_call" and getattr(arg, "__name__", "") == "strip":
            calls.append(arg)
    sys.setprofile(profile)
    try:
        assert _parse_frame_transfer("  mov QWORD PTR [rbp - 24], rax") == (True, 8, 24, "rax")
        assert _parse_frame_transfer("  mov ecx, DWORD PTR [rbp - 8]") == (False, 4, 8, "ecx")
        assert _parse_frame_transfer("  mov QWORD PTR [rbp - 8], 0") is None
    finally:
        sys.setprofile(previous)
    assert not calls


# The production module, rather than a copied parser, is compiled and run.


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_canonical_frame_transfer_native_matches_reference(tmp_path, pcc_runtime_archive):
    import os
    import subprocess
    import sys
    from pcc.frontends.python.pipeline import compile_python

    # Compiler internals are deliberately not importable in an ordinary
    # compiled program; extract the exact production function and constants
    # at test construction, not a manually rewritten simulation.
    import inspect
    from pcc.backend import self_backend_x86_64_linux as owner
    import ast
    constants = ("_GP_REG_ALIASES", "_FRAME_TRANSFER_WIDTHS", "_FRAME_TRANSFER_REG_SIZES",
                 "_FRAME_TRANSFER_CODE_REGS", "_FRAME_TRANSFER_CODE_BY_REG",
                 "_FRAME_TRANSFER_CODE_WIDTHS")
    module_source = inspect.getsource(owner)
    definitions = {}
    for node in ast.parse(module_source).body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in constants:
                    definitions[target.id] = ast.get_source_segment(module_source, node)
    assert set(definitions) == set(constants)
    prefix = "\n".join(definitions[name] for name in constants) + "\n"
    prefix += "\n".join(inspect.getsource(function) for function in (
        owner._parse_frame_transfer_code, owner._parse_frame_transfer_legacy,
        owner._parse_frame_transfer, owner._forward_adjacent_frame_store_load,
    ))
    source = tmp_path / "frame_transfer.py"
    source.write_text(prefix + '''
lines = (
    "  mov QWORD PTR [rbp - 24], rax",
    "  mov ecx, DWORD PTR [rbp - 8]",
    "  mov QWORD PTR [rbp - 8], 0",
    "  mov r9b, BYTE PTR [rbp - 12]",
    "\\t mov rax, QWORD PTR [rbp - 24]  ",
    "  mov QWORD PTR [rsp + 8], rax",
    "  mov QWORD PTR [rbp - 8], eax",
)
for line in lines:
    print(_parse_frame_transfer(line))
for row in _forward_adjacent_frame_store_load(list(lines)):
    print(row)
''')
    executable = tmp_path / "frame_transfer"
    reference = subprocess.run([sys.executable, str(source)], capture_output=True,
                               text=True, timeout=120)
    assert reference.returncode == 0, reference.stderr
    compile_python(str(source), str(executable), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    native = subprocess.run([str(executable)], capture_output=True, text=True,
                            timeout=120, env=dict(os.environ, PATH="/nonexistent"))
    assert (native.returncode, native.stdout, native.stderr) == (0, reference.stdout, "")

def test_scalar_frame_transfer_exact_all_aliases_and_boundaries():
    from pcc.backend import self_backend_x86_64_linux as owner
    for reg,width in owner._FRAME_TRANSFER_REG_SIZES.items():
        size = {1:"BYTE",2:"WORD",4:"DWORD",8:"QWORD"}[width]
        for offset in (0,1,24,2**50-1,2**50,2**60,2**100):
            memory = f"{size} PTR [rbp - {offset}]"
            for is_store,line in ((True,f"  mov {memory}, {reg}"),(False,f"  mov {reg}, {memory}")):
                packed=owner._parse_frame_transfer_code(line)
                assert packed > 0 if offset < 2**50 else packed == -1
                assert owner._parse_frame_transfer(line) == (is_store,width,offset,reg)
            lines=[f"  mov {memory}, {reg}",f"  mov {reg}, {memory}"]
            # A 32-bit reload also clears the upper half of its register.
            clear=[f"  mov {reg}, {reg}"] if width==4 else []
            assert owner._forward_adjacent_frame_store_load(lines)==lines[:1]+clear


def test_owned_forward_never_constructs_diagnostic_tuples(monkeypatch):
    from pcc.backend import self_backend_x86_64_linux as owner
    def unexpected(line):
        raise AssertionError("canonical parser projected a temporary tuple")
    monkeypatch.setattr(owner,"_parse_frame_transfer",unexpected)
    lines=["  mov QWORD PTR [rbp - 16], rax",
           "  mov rcx, QWORD PTR [rbp - 16]",
           "  mov DWORD PTR [rbp - 20], edx",
           "  mov edx, DWORD PTR [rbp - 20]"]
    assert owner._forward_adjacent_frame_store_load(lines)==[lines[0],"  mov rcx, rax",lines[2],"  mov edx, edx"]
