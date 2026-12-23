"""Win64 global and thread-local addresses, and the platform frame area.

Exercise real lowering helpers and the owned encoder/COFF writer. These
checks do not execute native instructions or qualify the Windows ABI.
"""

from __future__ import annotations

import re

import pytest

from pcc.backend import coff_x86_64 as coff
from pcc.backend import self_backend_win64_abi as win64
from pcc.backend import self_backend_x86_64_linux as emitter
from pcc.backend.self_backend_ir import TypeDesc
from pcc.backend.self_backend_parse import parse_self_backend_module
from pcc.backend.x86_64_frame_registers import saved_area_offset


CASES = (
    ("r10", "int", 64, "QWORD PTR", "mov"),
    ("r10d", "int", 32, "DWORD PTR", "mov"),
    ("r10w", "int", 16, "WORD PTR", "mov"),
    ("r10b", "int", 8, "BYTE PTR", "mov"),
    ("r11", "int", 64, "QWORD PTR", "mov"),
    ("r11d", "int", 32, "DWORD PTR", "mov"),
    ("r11w", "int", 16, "WORD PTR", "mov"),
    ("r11b", "int", 8, "BYTE PTR", "mov"),
    ("xmm0", "fp", 32, "DWORD PTR", "movss"),
    ("xmm1", "fp", 64, "QWORD PTR", "movsd"),
    ("xmm10", "fp", 32, "DWORD PTR", "movss"),
    ("xmm11", "fp", 64, "QWORD PTR", "movsd"),
)


@pytest.fixture(autouse=True)
def _win64_context(monkeypatch):
    # Select the actual target/helper state; do not replace any implementation.
    monkeypatch.setattr(emitter, "_WINDOWS_ABI", True)
    monkeypatch.setattr(emitter, "_TLS_GLOBALS", {})
    monkeypatch.setattr(emitter, "_MODULE_SYMBOLS", type(emitter._MODULE_SYMBOLS)(
        internal_prefix="", defined_symbols=frozenset(),
        internal_symbols=frozenset(), thread_local_symbols=frozenset(),
    ))


def _frame(local_bytes, arguments):
    declaration = ""
    call = ""
    if arguments:
        types = ", ".join(["i64"] * arguments)
        values = ", ".join(f"i64 {index + 1}" for index in range(arguments))
        declaration = f"declare void @callee({types})\n"
        call = f"  call void @callee({values})\n"
    module = parse_self_backend_module(
        'target triple = "x86_64-pc-windows-msvc"\n'
        + declaration
        + "define void @probe() {\nentry:\n"
        + call + "  ret void\n}\n"
    )
    function = module.functions[0]
    # This is prepare_frame's existing target-neutral stack-size input.
    function.frame_size = local_bytes
    win64.prepare_frame(function)
    return function


def _text_section(lines, extra=""):
    source = (
        ".intel_syntax noprefix\n.text\n.globl probe\n"
        ".type probe, @function\nprobe:\n"
        + "\n".join(lines)
        + "\nret\n.size probe, .-probe\n"
        ".data\n.p2align 3\n.globl global_value\n"
        ".type global_value, @object\nglobal_value:\n.quad 7\n" + extra
    )
    obj = coff.parse_object(coff.assemble_object(source))
    return obj, next(section for section in obj.sections if section.name == ".text")


@pytest.mark.parametrize("store", (False, True), ids=("load", "store"))
@pytest.mark.parametrize("register, kind, width, memory, opcode", CASES)
def test_global_access_is_one_rip_relative_instruction(register, kind, width, memory, opcode, store):
    type_desc = TypeDesc(kind, width)
    entry = emitter._store_reg_to_global if store else emitter._load_global_to_reg
    lines = entry("@global_value", register, type_desc)
    place = f"{memory} global_value[rip]"
    assert lines == [
        f"  {opcode} {place}, {register}" if store else f"  {opcode} {register}, {place}"
    ]
    obj, text = _text_section(lines)
    assert text.data[-1:] == b"\xc3"
    assert len(text.relocations) == 1
    relocation = text.relocations[0]
    assert relocation.kind == coff.REL32
    assert obj.symbols[relocation.symbol].name == "global_value"
    # The displacement ends the instruction, right before the return.
    assert relocation.offset + 4 == len(text.data) - 1


@pytest.mark.parametrize("register, low", (("rax", "eax"), ("rbx", "ebx"), ("rsi", "esi"), ("r11", "r11d"), ("r15", "r15d")))
def test_thread_local_address_uses_only_its_result_register(register, low):
    lines = win64.tls_address("tls_value", register)
    assert lines == [
        f"  mov {low}, DWORD PTR _tls_index[rip]",
        f"  shl {register}, 3",
        f"  add {register}, QWORD PTR gs:88",
        f"  mov {register}, QWORD PTR [{register}]",
        f"  add {register}, OFFSET FLAT:tls_value@TPOFF",
    ]
    obj, text = _text_section(
        lines,
        '.section .tbss,"awT",@nobits\n.p2align 3\n.globl tls_value\n'
        ".type tls_value, @object\n.size tls_value, 8\ntls_value:\n.zero 8\n",
    )
    kinds = {obj.symbols[row.symbol].name: row.kind for row in text.relocations}
    assert kinds == {"_tls_index": coff.REL32, "tls_value": coff.SECREL}


@pytest.mark.parametrize("local_bytes, arguments, expected_outgoing", (
    (0, 0, 32),
    (0, 9, 80),
    (160, 9, 160),
))
def test_platform_area_keeps_saved_registers_apart(
    local_bytes, arguments, expected_outgoing,
):
    function = _frame(local_bytes, arguments)
    base = win64.outgoing_size(function)
    total = win64.frame_size(function)
    area = win64.PLATFORM_AREA_SIZE
    assert base == expected_outgoing
    assert function.platform_frame_extra == base + area
    assert total == local_bytes + base + area

    prologue = win64.prologue(function)
    epilogue = win64.epilogue(function)
    saved = []
    for line in prologue:
        match = re.fullmatch(
            r"  (mov|movdqu) (QWORD|XMMWORD) PTR \[rsp \+ ([0-9]+)\], (rbx|rsi|rdi|xmm10|xmm11)",
            line,
        )
        if match:
            saved.append((match[4], int(match[3]), 16 if match[2] == "XMMWORD" else 8))
    assert saved == [
        ("rbx", base, 8), ("rsi", base + 8, 8), ("rdi", base + 16, 8),
        ("xmm10", base + 32, 16), ("xmm11", base + 48, 16),
    ]
    for register, offset, width in saved:
        opcode, size = ("movdqu", "XMMWORD") if width == 16 else ("mov", "QWORD")
        assert f"  {opcode} {register}, {size} PTR [rsp + {offset}]" in epilogue

    # Outgoing arguments, locals, the saved registers, the nearbyint MXCSR pair
    # and the r12-r15 save area share no byte.
    occupied = list(range(base)) + list(range(total - local_bytes, total))
    for _register, offset, width in saved:
        occupied.extend(range(offset, offset + width))
    occupied.extend(range(base + win64.MXCSR_OFFSET, base + win64.MXCSR_OFFSET + 8))
    occupied.extend(range(saved_area_offset(function.platform_frame_extra), base + area))
    assert len(occupied) == len(set(occupied))
    assert set(occupied) == set(range(total))
