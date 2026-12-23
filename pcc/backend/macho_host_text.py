"""Apply a proven text chunk's ordinary fixups in one CPython loop.

The executable linker resolves every relocation through one general loop. Most
rows are a branch, an ADRP page or a page offset naming a symbol defined in the
image. This host-only pass patches exactly those and returns every other row to
the general loop, which keeps ownership of imports, GOT relaxation, thunks and
all diagnostics.
"""

from __future__ import annotations

import struct
import sys


def apply_defined_text_rows(rows, data, address, targets, pageoff12, link_error):
    """Patch ``data`` in place and return the storage indices left to do.

    ``rows`` must carry the ordered-text proof: every row names an aligned
    four-byte word inside ``data`` and no word is named twice, so patches are
    independent of row order. ``targets`` holds each symbol's address, or None
    when the image does not define it.
    """
    if sys.byteorder != "little" or type(data) is not bytearray:
        return None
    remaining = []
    with memoryview(data) as view, view[:len(data) & ~3] as whole, whole.cast("I") as words:
        for index, (offset, symbol, shape) in enumerate(struct.iter_unpack("<III", rows)):
            target = targets[symbol]
            if target is not None:
                kind = shape >> 24
                if kind == 2:  # BRANCH26
                    delta = target - address - offset
                    if -0x8000000 <= delta < 0x8000000 and not delta & 3:
                        slot = offset >> 2
                        words[slot] = words[slot] & 0xFC000000 | delta >> 2 & 0x03FFFFFF
                        continue
                elif kind == 3:  # PAGE21
                    pages = (target >> 12) - (address + offset >> 12)
                    slot = offset >> 2
                    words[slot] = (words[slot] & 0x9F00001F | (pages & 3) << 29
                                   | (pages >> 2 & 0x7FFFF) << 5)
                    continue
                elif kind == 4:  # PAGEOFF12
                    slot = offset >> 2
                    word = words[slot]
                    if word & 0x3B000000 != 0x39000000:
                        words[slot] = word & 0xFFC003FF | (target & 0xFFF) << 10
                        continue
                    try:
                        words[slot] = pageoff12(word, target & 0xFFF)
                        continue
                    except link_error:
                        pass  # the general loop reports it in link order
            remaining.append(index)
    return remaining
