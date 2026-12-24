"""Whole columns of relocation rows for CPython.

The final link reads every relocation several times: to prove an input
object's rows, to renumber their symbols and to see which symbols need a stub.
One interpreted loop per row was a third of a program's link. These host-only
passes take a column at a time and hand every input that is not the emitter's
common form back to the general loops, which own the diagnostics.
"""

from __future__ import annotations

from array import array
from itertools import compress, islice
from operator import lt
import sys

from . import macho_spec as spec

# "<QIIBB2xqIIq": offset, symbol, kind, pcrel, length, addend, and three
# fields that a companion record fills.
_ROW_BYTES = 44
_ROW_WORDS = _ROW_BYTES // 4
_ALIGNED = bytes(range(0, 256, 4))
_UNSIGNED = int(spec.ARM64_RELOC_UNSIGNED)
# Each plain kind with its only pcrel and length bytes.
_FORMS = {
    _UNSIGNED: (0, 3),
    int(spec.ARM64_RELOC_BRANCH26): (1, 2),
    int(spec.ARM64_RELOC_PAGE21): (1, 2),
    int(spec.ARM64_RELOC_PAGEOFF12): (0, 2),
    int(spec.ARM64_RELOC_GOT_LOAD_PAGE21): (1, 2),
    int(spec.ARM64_RELOC_GOT_LOAD_PAGEOFF12): (0, 2),
}
_KINDS = bytes(_FORMS)
_PCREL_OF = bytes([_FORMS.get(kind, (0, 0))[0] for kind in range(256)])
_LENGTH_OF = bytes([_FORMS.get(kind, (0, 0))[1] for kind in range(256)])


def ascending_symbol_targets(data: bytes, start: int, count: int, data_size: int, symbol_count: int):
    """``_ascending_symbol_targets`` of ``count`` rows that lie inside ``data``."""
    if sys.byteorder != "little":
        return None
    with memoryview(data) as view, view[start:start + count * _ROW_BYTES] as rows, rows.cast("I") as words:
        kinds = rows[12::_ROW_BYTES].tobytes()
        if (kinds.translate(None, _KINDS)
                or rows[16::_ROW_BYTES] != kinds.translate(_PCREL_OF)
                or rows[17::_ROW_BYTES] != kinds.translate(_LENGTH_OF)):
            return None
        zeros = bytes(count * 4)
        ones = b"\xff" * (count * 4)
        # The offset's high half, the kind's other bytes and the addend.
        if (words[1::_ROW_WORDS].tobytes() != zeros or words[5::_ROW_WORDS].tobytes() != zeros
                or words[6::_ROW_WORDS].tobytes() != zeros or any(rows[13::_ROW_BYTES])
                or any(rows[14::_ROW_BYTES]) or any(rows[15::_ROW_BYTES])):
            return None
        for column in (7, 8, 9, 10):
            if words[column::_ROW_WORDS].tobytes() != ones:
                return None
        if rows[0::_ROW_BYTES].tobytes().translate(None, _ALIGNED):
            return None
        offsets = words[0::_ROW_WORDS].tolist()
        last = offsets[-1]
        # Only the last of increasing aligned offsets can be too near the end
        # for eight bytes and still leave room for four.
        if (last > 0x7FFFFFFF or last > data_size - (8 if kinds[-1] == _UNSIGNED else 4)
                or not all(map(lt, offsets, islice(offsets, 1, None)))):
            return None
        targets = set(words[2::_ROW_WORDS].tolist())
    return targets if max(targets) < symbol_count else None


def project_ordered_text_rows(data: bytes, start: int, count: int, bias: int, names, symbols):
    """``_project_ordered_text_rows`` of proven rows, or None for its loop."""
    if sys.byteorder != "little":
        return None
    out = bytearray(count * 12)
    known = [symbols.get(name) for name in names]
    try:
        with memoryview(data) as view, view[start:start + count * _ROW_BYTES] as rows, rows.cast("I") as words:
            offsets = words[0::_ROW_WORDS].tolist()
            offsets.reverse()
            numbers = [known[source] for source in words[2::_ROW_WORDS].tolist()]
            numbers.reverse()
            for column, source in ((8, 16), (9, 17), (11, 12)):
                out[column::12] = rows[source::_ROW_BYTES].tobytes()[::-1]
        out[10::12] = b"\x01" * count
        with memoryview(out) as target, target.cast("I") as fields:
            fields[0::3] = memoryview(array("I", [offset + bias for offset in offsets]))
            fields[1::3] = memoryview(array("I", numbers))
    except (IndexError, TypeError, OverflowError):
        return None
    return bytes(out)


def symbol_uses(rows: bytes, uses: bytearray, branch: int, got_kinds) -> bool:
    """Add the relocation uses of every symbol: 1 relocated, 2 needs a stub
    or a GOT slot, 4 called. False leaves the rows to the general loop."""
    if sys.byteorder != "little":
        return False
    if not rows or rows[10::12].count(b"\x01") * 12 != len(rows):
        return False
    with memoryview(rows) as view, view.cast("I") as words:
        numbers = words[1::3].tolist()
    if max(numbers) >= len(uses):
        return False
    kinds = rows[11::12]
    for kind in set(kinds):
        value = 7 if kind == branch else 3 if kind in got_kinds else 1
        selected = kinds.translate(bytes(kind) + b"\x01" + bytes(255 - kind))
        for number in set(compress(numbers, selected)):
            uses[number] |= value
    return True
