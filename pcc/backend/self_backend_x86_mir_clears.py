from __future__ import annotations

"""Clearing several words of a frame at once.

A function starts with its roots empty and empties again what an error leaves
behind, one word after another. Two words that lie side by side take one store
of a vector register, in under a third of the bytes. The functions selected here
hold nothing in a vector register, so ``xmm0`` is free in all of them, and no
stop reads one.
"""

_BEFORE = "  mov QWORD PTR [rbp - "
_AFTER = "], 0"
_WORD = 8


def _cleared_word(line: str) -> int:
    """How far below the frame pointer the word is that ``line`` clears, or 0."""
    if not line.startswith(_BEFORE) or not line.endswith(_AFTER):
        return 0
    digits = line[len(_BEFORE):len(line) - len(_AFTER)]
    return int(digits) if digits.isdecimal() else 0


def _clears_register(line: str) -> bool:
    if line.startswith("  xor "):
        register, _separator, other = line[len("  xor "):].partition(", ")
        return register == other
    return line.startswith("  mov ") and line.endswith(", 0") and "[" not in line


def cleared_at_once(lines: list[str]) -> list[str]:
    """``lines`` with each run of clears written as few stores as it takes.

    A register that is cleared in between is cleared before them.
    """
    out: list[str] = []
    index = 0
    count = len(lines)
    while index < count:
        line = lines[index]
        place = _cleared_word(line)
        if place == 0:
            out.append(line)
            index += 1
            continue
        places = [place]
        registers: list[str] = []
        end = index + 1
        while end < count:
            place = _cleared_word(lines[end])
            if place != 0:
                places.append(place)
            elif _clears_register(lines[end]):
                registers.append(lines[end])
            else:
                break
            end += 1
        out.extend(registers)
        if len(places) == 1:
            out.append(line)
        else:
            out.extend(_stores(places))
        index = end
    return out


def _stores(places: list[int]) -> list[str]:
    """The stores that clear the words at ``places``, from the lowest address."""
    places.sort(reverse=True)
    stores: list[str] = ["  xorps xmm0, xmm0"]
    index = 0
    count = len(places)
    while index < count:
        place = places[index]
        following = index + 1
        while following < count and places[following] == places[following - 1] - _WORD:
            following += 1
        words = following - index
        if words == 1:
            stores.append(f"  movlps QWORD PTR [rbp - {place}], xmm0")
        else:
            while words > 1:
                stores.append(f"  movups XMMWORD PTR [rbp - {place}], xmm0")
                place -= 2 * _WORD
                words -= 2
            if words == 1:
                # The last word together with the one before it, once more.
                stores.append(f"  movups XMMWORD PTR [rbp - {place + _WORD}], xmm0")
        index = following
    return stores
