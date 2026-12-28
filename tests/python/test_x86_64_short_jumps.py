"""Jumps to a near target take two bytes, and all that has a place moves with them."""

from __future__ import annotations

import random
import struct

import pytest

from pcc.backend.elf_x86_64 import R_X86_64_PC32
from pcc.backend.x86_64_asm_driver import assemble_file, assemble_file_keeping_labels
from pcc.backend.x86_64_short_jumps import near_jumps

HEAD = ".intel_syntax noprefix\n.text\n"
#: Instructions of 1 to 7 bytes, with their bytes.
FILL = {
    "  nop": b"\x90", "  push r12": b"\x41\x54", "  mov rax, rdi": b"\x48\x89\xf8", "  mov rax, QWORD PTR [rdi + 8]": b"\x48\x8b\x47\x08",
    "  mov QWORD PTR [rdi], 0": b"\x48\xc7\x07\0\0\0\0",
}
CONDITIONS = {"je": 4, "jne": 5, "jl": 12, "jge": 13, "jb": 2}


def module(rng, functions, length):
    """Lines of some functions, and the same as items to walk along the bytes."""
    lines, items, labels = [], [], []
    count = 0
    for number in range(functions):
        name = f"f{number}"
        lines += [f".globl {name}", ".p2align 4, 0x90", f".type {name}, @function", f"{name}:"]
        items += [("align", 16), ("label", name)]
        own = [f".L{name}_{k}" for k in range(rng.randrange(1, 9))]
        places = sorted(rng.randrange(length) for _ in own)
        for at in range(length):
            while places and places[0] == at:
                places.pop(0)
                label = own[len(own) - len(places) - 1]
                lines.append(label + ":")
                items.append(("label", label))
            kind = rng.random()
            if kind < 0.35:
                mnemonic = rng.choice(("jmp", *CONDITIONS))
                target = rng.choice(own)
                lines.append(f"  {mnemonic} {target}")
                items.append(("jump", mnemonic, target))
                count += 1
            elif kind < 0.4:
                target = rng.choice(("f0", f"f{functions - 1}", "outside"))
                mnemonic = rng.choice(("call", "jmp"))
                lines.append(f"  {mnemonic} {target}")
                items.append(("far", mnemonic, target))
            else:
                line = rng.choice(tuple(FILL))
                lines.append(line)
                items.append(("bytes", FILL[line]))
        lines += ["  ret", f".size {name}, .-{name}"]
        items += [("bytes", b"\xc3"), ("end", name)]
        labels += own
    return HEAD + "\n".join(lines) + "\n", items, labels, count


def walk(items, code, values, sizes, relocations):
    """Read the bytes back: each jump gets to its label. How many are short, and how many could be."""
    at = short = missed = 0
    seen = []
    for item in items:
        if item[0] == "align":
            end = -(-at // item[1]) * item[1]
            assert code[at:end] == b"\x90" * (end - at)
            at = end
        elif item[0] == "label":
            assert values[item[1]] == at, item
        elif item[0] == "end":
            assert sizes[item[1]] == at - values[item[1]]
        elif item[0] == "bytes":
            assert code[at:at + len(item[1])] == item[1], (at, item)
            at += len(item[1])
        elif item[0] == "far":
            assert code[at:at + 5] == (b"\xe8" if item[1] == "call" else b"\xe9") + b"\0\0\0\0"
            seen.append((at + 1, item[2]))
            at += 5
        else:
            _, mnemonic, target = item
            if code[at] == (0xEB if mnemonic == "jmp" else 0x70 + CONDITIONS.get(mnemonic, 0)):
                end, away = at + 2, struct.unpack_from("b", code, at + 1)[0]
                short += 1
            else:
                opcode = b"\xe9" if mnemonic == "jmp" else bytes((0x0F, 0x80 + CONDITIONS[mnemonic]))
                assert code[at:at + len(opcode)] == opcode, (at, item)
                end = at + len(opcode) + 4
                away = struct.unpack_from("<i", code, end - 4)[0]
                missed += -128 <= away + (end - at - 2 if away < 0 else 0) <= 127
            assert end + away == values[target], (at, item)
            at = end
    assert at == len(code)
    assert seen == relocations
    return short, missed


@pytest.mark.parametrize("seed", range(40))
def test_every_jump_reaches_its_label(seed):
    rng = random.Random(seed)
    text, items, labels, jumps = module(rng, rng.randrange(1, 7), rng.choice((5, 40, 90, 200, 400)))
    done = assemble_file_keeping_labels(text, frozenset(labels))
    section = next(section for section in done.sections if section.name == ".text")
    values = {symbol.name: symbol.value for symbol in done.symbols if symbol.section_index}
    sizes = {symbol.name: symbol.size for symbol in done.symbols}
    relocations = [(relocation.offset, done.symbols[relocation.symbol_index].name) for relocation in section.relocations]
    short, missed = walk(items, section.data, values, sizes, relocations)
    assert not missed
    assert short == jumps or len(section.data) > 128


def test_a_jump_gets_near_when_others_between_are_short():
    """Forty jumps of six bytes lie between the first one and its label."""
    lines = ["  je .Lend"] + ["  je .Lnext"] * 40 + [".Lnext:", "  nop", ".Lend:", "  ret"]
    code = next(s for s in assemble_file(HEAD + "f:\n" + "\n".join(lines) + "\n").sections if s.name == ".text").data
    assert code[:2] == b"\x74\x51" and len(code) == 84


@pytest.mark.parametrize(("filler", "length"), [(127, 2), (128, 6)])
def test_a_jump_forward_reaches_127_bytes(filler, length):
    code = next(s for s in assemble_file(HEAD + "f:\n  jne .Lend\n" + "  nop\n" * filler + ".Lend:\n  ret\n").sections).data
    assert len(code) == length + filler + 1


@pytest.mark.parametrize(("filler", "length"), [(126, 2), (127, 5)])
def test_a_jump_back_reaches_128_bytes_from_its_end(filler, length):
    code = next(s for s in assemble_file(HEAD + "f:\n.Ltop:\n" + "  nop\n" * filler + "  jmp .Ltop\n").sections).data
    assert len(code) == length + filler


def test_a_jump_to_a_public_name_stays_a_relocation():
    done = assemble_file(HEAD + ".globl g\nf:\n  jmp g\n  jmp h\ng:\n  ret\n")
    section = next(s for s in done.sections if s.name == ".text")
    assert section.data == b"\xe9\0\0\0\0\xe9\0\0\0\0\xc3" and len(section.relocations) == 2


def test_a_jump_table_names_the_moved_labels():
    text = HEAD + "f:\n  je .La\n  nop\n.La:\n  jne .Lb\n  ret\n.Lb:\n  ret\n.section .rodata\nt:\n  .long .Lb-.La\n  .quad .Lb\n"
    done = assemble_file(text)
    sections = {section.name: section for section in done.sections}
    assert struct.unpack_from("<i", sections[".rodata"].data)[0] == 3
    assert next(symbol.value for symbol in done.symbols if symbol.name.endswith("Lb")) == 6


def test_the_unwind_rows_move():
    text = HEAD + """f:
  .cfi_startproc
  je .Lout
  push rbp
  .cfi_def_cfa_offset 16
  nop
.Lout:
  jne .Lend
  .cfi_def_cfa_offset 8
.Lend:
  ret
  .cfi_endproc
"""
    done = assemble_file(text)
    sections = {section.name: section for section in done.sections}
    frame = sections[".eh_frame"]
    record = frame.relocations[0].offset
    assert frame.relocations[0].type == R_X86_64_PC32
    size = struct.unpack_from("<I", frame.data, record + 4)[0]
    assert size == len(sections[".text"].data) == 7
    rows = frame.data[record + 9:]
    assert rows.startswith(bytes((0x40 | 3, 0x0E, 16, 0x40 | 3, 0x0E, 8)))


def test_the_answer_does_not_leave_a_near_jump_long():
    """Against each jump asked again with all the others as they were decided."""
    rng = random.Random(7)
    for _ in range(300):
        starts, ends, at = [], [], 0
        for _jump in range(rng.randrange(1, 60)):
            at += rng.randrange(0, 12)
            starts.append(at)
            at += rng.choice((5, 6))
            ends.append(at)
        edges = [0, *ends, *starts, at + 9]
        targets = [rng.choice(edges) for _ in starts]
        short = near_jumps(starts, ends, targets)

        def moved(position):
            return position - sum(end - start - 2 for start, end, is_short in zip(starts, ends, short) if is_short and start < position)

        for start, end, target, is_short in zip(starts, ends, targets, short):
            away = moved(target) - moved(end)
            if is_short:
                assert -128 <= away <= 127
            else:
                assert not -128 <= away + (end - start - 2 if target <= start else 0) <= 127
