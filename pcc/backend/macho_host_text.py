"""Apply a proven text chunk's ordinary fixups in one CPython loop.

The executable linker resolves every relocation through one general loop. Most
rows are a branch, an ADRP page or a page offset naming a symbol defined in the
image, a GOT load of such a symbol, or a call to an import's stub. This
host-only pass patches exactly those and returns every other row to the general
loop, which keeps ownership of GOT slots, thunks and all diagnostics.
"""

from __future__ import annotations

import sys
from bisect import bisect_right
from itertools import count


def apply_defined_text_rows(rows, data, address, targets, pageoff12, link_error, stubs=None):
    """Patch ``data`` in place and return the storage indices left to do.

    ``rows`` must carry the ordered-text proof: every row names an aligned
    four-byte word inside ``data`` and no word is named twice, so patches are
    independent of row order. ``targets`` holds each symbol's address, or None
    when the image does not define it; ``stubs`` holds the stub address of each
    import that has one.
    """
    if sys.byteorder != "little" or type(data) is not bytearray:
        return None
    # Distances from this section are small integers, which CPython adds and
    # shifts several times faster than whole addresses.
    page = address >> 12
    start = address & 0xFFF
    distances = [None if target is None else target - address for target in targets]
    calls = distances
    if stubs is not None:
        calls = [stub - address if target is None and stub is not None else target
                 for target, stub in zip(distances, stubs)]
    pages = [None if target is None else (target >> 12) - page for target in targets]
    lows = [None if target is None else (target & 0xFFF) << 10 for target in targets]
    remaining = []
    with (memoryview(rows) as raw, raw.cast("I") as fields,
          memoryview(data) as view, view[:len(data) & ~3] as whole, whole.cast("I") as words):
        columns = zip(count(), fields[0::3].tolist(), fields[1::3].tolist(), rows[11::12])
        for index, offset, symbol, kind in columns:
            if kind == 2:  # BRANCH26
                delta = calls[symbol]
                if delta is not None:
                    delta -= offset
                    if -0x8000000 <= delta < 0x8000000 and not delta & 3:
                        slot = offset >> 2
                        words[slot] = words[slot] & 0xFC000000 | delta >> 2 & 0x03FFFFFF
                        continue
            elif kind == 3 or kind == 5:  # PAGE21, or a GOT page relaxed to it
                delta = pages[symbol]
                if delta is not None:
                    delta -= start + offset >> 12
                    slot = offset >> 2
                    words[slot] = words[slot] & 0x9F00001F | (delta & 3) << 29 | (delta & 0x1FFFFC) << 3
                    continue
            elif kind == 4:  # PAGEOFF12
                low = lows[symbol]
                if low is not None:
                    slot = offset >> 2
                    word = words[slot]
                    if word & 0x3B000000 != 0x39000000:
                        words[slot] = word & 0xFFC003FF | low
                        continue
                    try:
                        words[slot] = pageoff12(word, low >> 10)
                        continue
                    except link_error:
                        pass  # the general loop reports it in link order
            elif kind == 6:  # GOT load relaxed to add xt, xn, #offset
                low = lows[symbol]
                if low is not None:
                    slot = offset >> 2
                    words[slot] = 0x91000000 | low | words[slot] & 0x3FF
                    continue
            remaining.append(index)
    return remaining


def in_run_order(rows, runs):
    """Ascending storage indices in the general loop's order: last run first."""
    starts = [first for first, _count in runs]
    return sorted(rows, key=lambda row: (-bisect_right(starts, row), row))
