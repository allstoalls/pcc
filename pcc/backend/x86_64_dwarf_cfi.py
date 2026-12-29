"""Encode explicit SysV x86-64 unwind rows for the owned ELF assembler.

The finite dialect has no personality or language data yet.  These rows
let a platform unwinder cross a frame that has no cleanup or handler.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import struct

from .dwarf_leb128 import _uleb
from .x86_64_encode import X86EncodeError


# Version 1 CIE; augmentation zR, code alignment 1, data alignment -8,
# return register RIP (16), pcrel/sdata4 addresses (0x1b).
# Initial CFA is RSP + 8, and the return address is at CFA - 8.
_CIE = bytes.fromhex("14 00 00 00 00 00 00 00 01 7a 52 00 01 78 10 01 1b 0c 07 08 90 01 00 00")


def _advance(delta: int) -> bytes:
    if delta < 0 or delta >= 1 << 32:
        raise X86EncodeError("DWARF CFI PC delta is out of range")
    if delta == 0:
        return b""
    if delta < 64:
        return bytes((0x40 | delta,))
    if delta < 256:
        return bytes((2, delta))
    if delta < 65536:
        return struct.pack("<BH", 3, delta)
    return struct.pack("<BI", 4, delta)


def _reg(value: int) -> int:
    # 0..15 integer registers plus RIP. No FP/vector unwind rules.
    if not 0 <= value <= 16:
        raise X86EncodeError("DWARF CFI requires a SysV integer register number")
    return value


def _cfa_offset(value: int) -> bytes:
    if not 0 <= value < 1 << 31:
        raise X86EncodeError("DWARF CFI CFA offset is out of range")
    return _uleb(value)


@dataclass
class X86CfiProcedure:
    symbol: str
    state_depth: int = 0
    # Each row's place in the text, [position, paddings before it], and what
    # it says. The last place is the end. Places move when jumps get shorter.
    places: list = field(default_factory=list)
    codes: list = field(default_factory=list)

    def row(self, place: list, op: str, args: list[int]) -> None:
        if op == ".cfi_def_cfa" and len(args) == 2:
            code = bytes((0x0C, _reg(args[0]))) + _cfa_offset(args[1])
        elif op == ".cfi_def_cfa_register" and len(args) == 1:
            code = bytes((0x0D, _reg(args[0])))
        elif op == ".cfi_def_cfa_offset" and len(args) == 1:
            code = b"\x0e" + _cfa_offset(args[0])
        elif op == ".cfi_offset" and len(args) == 2:
            offset = args[1]
            if offset > 0 or offset <= -(1 << 31) or offset % 8:
                raise X86EncodeError("DWARF CFI save offset must be a nonpositive multiple of eight")
            code = bytes((0x80 | _reg(args[0]),)) + _uleb(-offset // 8)
        elif op == ".cfi_restore" and len(args) == 1:
            code = bytes((0xC0 | _reg(args[0]),))
        elif op == ".cfi_remember_state" and not args:
            self.state_depth += 1
            code = b"\x0a"
        elif op == ".cfi_restore_state" and not args:
            if not self.state_depth:
                raise X86EncodeError("DWARF CFI restore without a saved state")
            self.state_depth -= 1
            code = b"\x0b"
        else:
            raise X86EncodeError(f"DWARF CFI directive outside the finite dialect: {op!r}")
        self.places.append(place)
        self.codes.append(code)

    def close(self, end: list) -> None:
        self.places.append(end)

    def finish(self, start: int, fde_offset: int) -> bytes:
        rows = bytearray()
        last = start
        for place, code in zip(self.places, self.codes):
            rows.extend(_advance(place[0] - last))
            rows.extend(code)
            last = place[0]
        end = self.places[-1][0]
        size = end - start
        if self.state_depth or not 0 < size < 1 << 31 or end < last:
            raise X86EncodeError("unbalanced or invalid DWARF CFI procedure")
        # In .eh_frame the CIE pointer is the positive backward delta from
        # the CIE-pointer field. The link owner fills the pcrel PC at +8.
        length = 13 + len(rows)  # CIE ptr, start, range, augmentation length
        padding = (-length - 4) % 8
        return (
            struct.pack("<IIIIB", length + padding, fde_offset + 4, 0, size, 0)
            + rows
            + b"\0" * padding
        )


_PUSHED = {"  push rbx": 3, "  push r12": 12, "  push r13": 13, "  push r14": 14, "  push r15": 15}


def _annotate_pushed_frame(lines: list[str], start: int) -> list[str]:
    """Annotate a function that keeps its caller's registers with PUSH below RBP.

    ``leave`` or the pops in reverse end it, before RET or the jump of a tail call.
    """
    rows = [*lines[:start + 1], ".cfi_startproc", lines[start + 1], ".cfi_def_cfa_offset 16", ".cfi_offset 6, -16",
            lines[start + 2], ".cfi_def_cfa_register 6"]
    i = start + 3
    pushed = []
    while lines[i] in _PUSHED:
        pushed.append(lines[i])
        rows += [lines[i], f".cfi_offset {_PUSHED[lines[i]]}, {-16 - 8 * len(pushed)}"]
        i += 1
    pops = ["  pop " + line[7:] for line in reversed(pushed)] + ["  pop rbp"]
    while i < len(lines) - 1:
        line = lines[i]
        ending = pops if lines[i:i + len(pops)] == pops else ["  leave"] if line == "  leave" and not pushed else None
        if ending is not None:
            last = lines[i + len(ending)]
            if last != "  ret" and not last.startswith("  jmp "):
                raise X86EncodeError("DWARF CFI requires the canonical PCC epilogue")
            rows.append(".cfi_remember_state")
            for pop, push in zip(ending, reversed(pushed)):
                rows += [pop, f".cfi_restore {_PUSHED[push]}"]
            rows += [ending[-1], ".cfi_def_cfa 7, 8", ".cfi_restore 6", last, ".cfi_restore_state"]
            i += len(ending) + 1
            continue
        if line in ("  ret", "  leave") or line.startswith(("  pop ", "  push ", "  mov rbp,", "  enter ")):
            raise X86EncodeError("DWARF CFI does not recognize PCC's frame teardown")
        rows.append(line)
        i += 1
    return [*rows, ".cfi_endproc", lines[-1]]


def annotate_pcc_frame(lines: list[str], symbol: str, frame_size: int,
                       saved_rbx: int, saved_area: int) -> list[str]:
    """Annotate an already optimized legacy PCC frame without changing code."""
    # Match the ABI owners' final emitted anchors, not source-level guesses.
    # A changed layout must decline this opt-in path instead of mis-unwinding.
    label = symbol + ":"
    push_frame, set_frame = "  push rbp", "  mov rbp, rsp"
    allocate = f"  sub rsp, {frame_size}"
    save_rbx = f"  mov QWORD PTR [rsp + {saved_rbx}], rbx"
    start = next((i for i, line in enumerate(lines) if line == label), -1)
    if start >= 0 and lines[-1] == f".size {symbol}, .-{symbol}" and not any(
            line.startswith(("  push ", "  pop ", "  call ", "  leave", "  enter ")) or "rsp," in line
            for line in lines[start:]):
        # Without a frame the return address stays where the caller put it.
        return [*lines[:start + 1], ".cfi_startproc", *lines[start + 1:-1], ".cfi_endproc", lines[-1]]
    if (start >= 0 and lines[-1] == f".size {symbol}, .-{symbol}" and lines[start + 1:start + 3] == [push_frame, set_frame]
            and (lines[start + 3:start + 4] != [allocate] or save_rbx not in lines)):
        return _annotate_pushed_frame(lines, start)
    if start < 0 or lines[start + 1:start + 4] != [push_frame, set_frame, allocate]:
        raise X86EncodeError("DWARF CFI requires the canonical PCC frame prologue")
    save = next((i for i in range(start + 4, len(lines)) if lines[i] == save_rbx), -1)
    # Frame-zeroing before the save (if present) may not execute any call or
    # lead control elsewhere before the required saved-register row.
    if save < 0 or any(
        not line.startswith("  mov QWORD PTR [rbp - ") or not line.endswith("], 0")
        for line in lines[start + 4:save]
    ):
        raise X86EncodeError("DWARF CFI cannot find PCC's RBX save")
    rows = [*lines[:start + 1], ".cfi_startproc",
            push_frame, ".cfi_def_cfa_offset 16", ".cfi_offset 6, -16",
            set_frame, ".cfi_def_cfa_register 6", *lines[start + 3:save]]
    saved = [("rbx", 3, saved_rbx)]
    save_at = save + 1
    for reg_number in range(12, 16):
        displacement = saved_area + 8 * (len(saved) - 1)
        name = "r" + str(reg_number)
        if lines[save_at:save_at + 1] == [f"  mov QWORD PTR [rsp + {displacement}], {name}"]:
            saved.append((name, reg_number, displacement))
            save_at += 1
    for name, reg_number, displacement in saved:
        rows.append(f"  mov QWORD PTR [rsp + {displacement}], {name}")
        rows.append(f".cfi_offset {reg_number}, {displacement - frame_size - 16}")

    restores = [f"  mov {reg}, QWORD PTR [rsp + {delta}]" for reg, _, delta in saved]
    epilogue = [*restores, f"  add rsp, {frame_size}", "  pop rbp", "  ret"]
    size = f".size {symbol}, .-{symbol}"
    if not lines or lines[-1] != size:
        raise X86EncodeError("DWARF CFI requires the canonical PCC function boundary")
    i = save_at
    while i < len(lines) - 1:
        line = lines[i]
        if line == restores[0]:
            last = lines[i + len(epilogue) - 1:i + len(epilogue)]
            if (lines[i:i + len(epilogue) - 1] != epilogue[:-1]
                    or not last or last[0] != "  ret" and not last[0].startswith("  jmp ")):
                raise X86EncodeError("DWARF CFI requires the canonical PCC epilogue")
            rows.append(".cfi_remember_state")
            for restore, (_, reg_number, _) in zip(restores, saved):
                rows.extend((restore, f".cfi_restore {reg_number}"))
            rows.extend((epilogue[-3], epilogue[-2], ".cfi_def_cfa 7, 8",
                         ".cfi_restore 6", last[0], ".cfi_restore_state"))
            i += len(epilogue)
            continue
        # Suppress certification for an unknown frame teardown. RSP-only
        # call setup in the body does not affect the RBP-relative CFA.
        if line in ("  ret", "  leave") or line.startswith(("  pop rbp", "  mov rbp,", "  enter ")):
            raise X86EncodeError("DWARF CFI does not recognize PCC's frame teardown")
        rows.append(line)
        i += 1
    return rows + [".cfi_endproc", size]
