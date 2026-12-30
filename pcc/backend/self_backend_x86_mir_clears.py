from __future__ import annotations

"""Clearing several words of a frame at once.

A function starts with its roots and flags empty and empties again what an
error leaves behind, one word after another. What lies side by side takes one
store of a vector register, in under a third of the bytes. The functions
selected here hold nothing in a vector register from one instruction to the
next, and no stop reads one, so ``xmm0`` is free in all of them but those that
pass a number to a call or are given one: these name another.

The roots that a function lets go of one after another, as at its end, go to
one call of ``pcc_gc_clear_roots`` instead of one each.
"""

from .self_backend_value_arena import CompilerInt2

_WIDTHS = (("QWORD PTR [rbp - ", 8), ("BYTE PTR [rbp - ", 1), ("DWORD PTR [rbp - ", 4))
_AFTER = "], 0"


def _cleared_bytes(line: str) -> CompilerInt2:
    """How far below the frame pointer the bytes begin that ``line`` clears, and how many; or no bytes."""
    if line.startswith("  mov ") and line.endswith(_AFTER):
        for before, width in _WIDTHS:
            if line.startswith(before, 6):
                digits = line[6 + len(before):len(line) - len(_AFTER)]
                if digits.isdecimal():
                    return CompilerInt2(int(digits), width)
    return CompilerInt2(0, 0)


def _clears_register(line: str) -> bool:
    if line.startswith("  xor "):
        register, _separator, other = line[len("  xor "):].partition(", ")
        return register == other
    return line.startswith("  mov ") and line.endswith(", 0") and "[" not in line


_CLEAR_ROOT = "  call pcc_gc_clear_root"


def _root_place(line: str, before: str) -> int:
    """How far below the frame pointer the root lies whose address ``line`` gives to a call, or 0."""
    if line.startswith(before) and line.endswith("]"):
        digits = line[len(before):-1]
        if digits.isdecimal():
            return int(digits)
    return 0


def roots_cleared_at_once(lines: list[str], first: str = "rdi", second: str = "esi") -> list[str]:
    """``lines`` with one call for each run of roots that lie one above the other.

    ``pcc_gc_clear_roots`` clears the words that the bits of its second argument
    name, from the first word on, so the order stays. ``first`` and ``second``
    are the registers of the arguments. pcc/proof/cleared_roots.py.
    """
    before = "  lea " + first + ", [rbp - "
    out: list[str] = []
    index = 0
    count = len(lines)
    while index < count:
        line = lines[index]
        lowest = _root_place(line, before)
        mask = 1
        end = index + 2
        if lowest and end <= count and lines[index + 1] == _CLEAR_ROOT:
            place = lowest
            while end + 1 < count and lines[end + 1] == _CLEAR_ROOT:
                above = _root_place(lines[end], before)
                if above == 0 or above >= place or (lowest - above) & 7 or lowest - above > 240:
                    break
                mask |= 1 << ((lowest - above) >> 3)
                place = above
                end += 2
        if mask == 1:
            out.append(line)
            index += 1
            continue
        out.append(line)
        out.append(f"  mov {second}, {mask}")
        out.append("  call pcc_gc_clear_roots")
        index = end
    return out


def cleared_at_once(lines: list[str], register: str = "xmm0") -> list[str]:
    """``lines`` with each run of clears written as few stores as it takes.

    A register that is cleared in between is cleared before them.
    """
    out: list[str] = []
    index = 0
    count = len(lines)
    while index < count:
        line = lines[index]
        cleared: CompilerInt2 = _cleared_bytes(line)
        if cleared.second == 0:
            out.append(line)
            index += 1
            continue
        places = [cleared.first]
        ends = {cleared.first: cleared.first - cleared.second}
        registers: list[str] = []
        end = index + 1
        while end < count:
            cleared = _cleared_bytes(lines[end])
            if cleared.second != 0:
                rest = cleared.first - cleared.second
                if cleared.first not in ends:
                    places.append(cleared.first)
                    ends[cleared.first] = rest
                elif rest < ends[cleared.first]:
                    ends[cleared.first] = rest
            elif _clears_register(lines[end]):
                registers.append(lines[end])
            else:
                break
            end += 1
        out.extend(registers)
        if end - index - len(registers) == 1:
            out.append(line)
        else:
            _store_zeros(out, places, ends, register)
        index = end
    return out


def _store_zeros(out: list[str], places: list[int], ends: dict[int, int], register: str) -> None:
    """Clear the bytes from each of ``places`` up to its end, from the lowest address."""
    places.sort(reverse=True)
    stores: list[str] = []
    vector = False
    index = 0
    count = len(places)
    while index < count:
        place = places[index]
        end = ends[place]
        index += 1
        while index < count and places[index] >= end:
            if ends[places[index]] < end:
                end = ends[places[index]]
            index += 1
        size = place - end
        if size < 4:
            while place > end:
                stores.append(f"  mov BYTE PTR [rbp - {place}], 0")
                place -= 1
            continue
        vector = True
        width = 16 if size >= 16 else 8 if size >= 8 else 4
        store = "movups XMMWORD" if width == 16 else "movlps QWORD" if width == 8 else "movss DWORD"
        while place - end >= width:
            stores.append(f"  {store} PTR [rbp - {place}], {register}")
            place -= width
        if place > end:
            # What is left, together with some before it once more.
            stores.append(f"  {store} PTR [rbp - {end + width}], {register}")
    if vector:
        out.append(f"  xorps {register}, {register}")
    out.extend(stores)
