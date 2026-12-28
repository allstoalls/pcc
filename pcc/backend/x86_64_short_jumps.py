"""Give the jumps of a text section their two-byte form where the target is near.

A module is placed in one pass with every jump at its full length, 5 bytes for
``jmp`` and 6 for a condition, because the target may come later. This pass
runs once all labels are known. ``near_jumps`` answers which jumps reach their
target with one signed byte, and ``shorten`` moves everything that has a place
in the section: labels, sizes, relocations, unwind rows and the padding of
aligned functions.

A jump is judged in a layout where some others are still long. Each of those
that turns short later takes bytes out between two places or outside them, so
a target that is near stays near: pcc/proof/short_jumps.py.
"""
from __future__ import annotations

from bisect import bisect_left

from .x86_64_encode import X86EncodeError

SHORT_LENGTH = 2


def near_jumps(starts: list[int], ends: list[int], targets: list[int]) -> list[int]:
    """1 for each jump that takes the short form, by positions with all long.

    The jumps come in order and do not overlap. A jump is asked again after
    others got shorter, until no more are found.
    """
    count = len(starts)
    # given[i]: the bytes that the first i jumps give up.
    given = [0] * (count + 1)
    short = [0] * count
    waiting: list[tuple[int, int]] = []
    index = 0
    while index < count:
        # Shorter jumps between bring a target nearer by two thirds at most.
        if -400 < targets[index] - ends[index] < 400:
            waiting.append((index, bisect_left(starts, targets[index])))
        index += 1
    while waiting:
        left: list[tuple[int, int]] = []
        for index, reach in waiting:
            # Its own bytes go between it and a target behind it.
            own = ends[index] - starts[index] - SHORT_LENGTH if reach <= index else 0
            away = targets[index] - ends[index] - (given[reach] - given[index + 1]) + own
            if -128 <= away <= 127:
                short[index] = 1
            else:
                left.append((index, reach))
        if len(left) == len(waiting):
            break
        waiting = left
        total = 0
        index = 0
        while index < count:
            if short[index]:
                total += ends[index] - starts[index] - SHORT_LENGTH
            index += 1
            given[index] = total
    return short


class Layout:
    """Where each position of a section with long jumps is after some got short.

    ``pads``: start, size, alignment (as a power of two), fill and the number of
    labels before it of each padding in the section, in order. A position is asked for with the number of paddings
    before it, since an empty one does not show in the position.
    """

    def __init__(self, starts: list[int], given: list[int], pads) -> None:
        self.starts = starts
        self.given = given
        self.pad_sizes: list[int] = []
        # The bytes that the paddings before the i-th give up, or take if negative.
        self.pad_given = [0]
        for start, size, log2, _fill, _labels in pads:
            place = self.at(start, len(self.pad_sizes))
            new = -place % (1 << log2)
            self.pad_sizes.append(new)
            self.pad_given.append(self.pad_given[-1] + size - new)

    def at(self, position: int, pads: int) -> int:
        return position - self.given[bisect_left(self.starts, position)] - self.pad_given[pads]


def shorten(section, labels, symbols, sizes, unwind_rows) -> None:
    """Rewrite ``section`` with short jumps, and what names a place in it.

    ``sizes`` has [start, end, paddings before the end] by symbol, and
    ``unwind_rows`` the [position, paddings before it] pairs of its unwind
    table; both are changed in place, as ``labels`` is.
    """
    relocations = section.relocations
    pads = section.pads
    if not section.jumps or section.segments or section.differences:
        return
    pad_starts = [pad[0] for pad in pads]
    chosen: list[int] = []
    starts: list[int] = []
    ends: list[int] = []
    targets: list[int] = []
    for number, length in section.jumps:
        relocation = relocations[number]
        location = labels.get(relocation.symbol)
        meta = symbols.get(relocation.symbol)
        if location is None or location[0] != section.name or (meta is not None and meta.global_):
            continue
        end = relocation.offset + 4
        start = end - length
        target = location[1] + relocation.addend + 4
        # Padding between the two may grow. Such a jump leaves its function.
        if pads and bisect_left(pad_starts, end) != _pads_before(relocation.symbol, target, section, labels, pad_starts):
            continue
        chosen.append(number)
        starts.append(start)
        ends.append(end)
        targets.append(target)
    short = near_jumps(starts, ends, targets)
    index = 0
    kept = 0
    while index < len(short):
        if short[index]:
            chosen[kept] = chosen[index]
            starts[kept] = starts[index]
            ends[kept] = ends[index]
            targets[kept] = targets[index]
            kept += 1
        index += 1
    if not kept:
        return
    del chosen[kept:], starts[kept:], ends[kept:], targets[kept:]
    given = [0]
    index = 0
    while index < kept:
        given.append(given[-1] + ends[index] - starts[index] - SHORT_LENGTH)
        index += 1
    layout = Layout(starts, given, pads)
    _move_names(section, labels, layout, sizes, unwind_rows)
    _cut_payload(section, starts, ends, targets, layout)
    _move_relocations(section, chosen, layout, pad_starts)
    section.size -= given[-1] + layout.pad_given[-1]


def _pads_before(name: str, position: int, section, labels, pad_starts: list[int]) -> int:
    """The paddings before a label. One that starts at the label's place is
    empty and before it, or after it: the order of the labels tells."""
    before = bisect_left(pad_starts, position)
    while before < len(pad_starts) and pad_starts[before] == position:
        order = section.pads[before][4]
        while order < len(section.labels) and labels[section.labels[order]][1] == position:
            if section.labels[order] == name:
                break
            order += 1
        else:
            return before
        before += 1
    return before


def _move_names(section, labels, layout: Layout, sizes, unwind_rows) -> None:
    pads = section.pads
    before = 0
    for order, name in enumerate(section.labels):
        while before < len(pads) and pads[before][4] <= order:
            before += 1
        labels[name] = (section.name, layout.at(labels[name][1], before))
    for name, place in sizes.items():
        if place[0] == section.name:
            place[1] = layout.at(place[1], place[2])
    for row in unwind_rows:
        row[0] = layout.at(row[0], row[1])


def _cut_payload(section, starts, ends, targets, layout: Layout) -> None:
    data = section.payload.finish()
    pads = section.pads
    pad = 0
    done = 0
    index = 0
    append = section.payload.append
    while index <= len(starts):
        limit = starts[index] if index < len(starts) else len(data)
        while pad < len(pads) and pads[pad][0] <= limit:
            start, size, _log2, fill, _labels = pads[pad]
            append(data[done:start])
            append(bytes((fill,)) * layout.pad_sizes[pad])
            done = start + size
            pad += 1
        append(data[done:limit])
        if index == len(starts):
            break
        away = layout.at(targets[index], pad) - layout.at(ends[index], pad)
        if away < -128 or away > 127:
            raise X86EncodeError("a short jump does not reach its target")
        # 0F 8x becomes 7x, and E9 becomes EB.
        code = data[limit]
        append(bytes((data[limit + 1] - 0x10 if code == 0x0F else 0xEB, away & 0xFF)))
        done = ends[index]
        index += 1


def _move_relocations(section, chosen: list[int], layout: Layout, pad_starts: list[int]) -> None:
    relocations = section.relocations
    branches = section.branches
    kept: list = []
    kept_branches: list[int] = []
    gone = 0
    branch = 0
    pad = 0
    for number, relocation in enumerate(relocations):
        is_branch = branch < len(branches) and branches[branch] == number
        if is_branch:
            branch += 1
        if gone < len(chosen) and chosen[gone] == number:
            gone += 1
            continue
        if is_branch:
            kept_branches.append(len(kept))
        while pad < len(pad_starts) and pad_starts[pad] < relocation.offset:
            pad += 1
        relocation.offset = layout.at(relocation.offset, pad)
        kept.append(relocation)
    section.relocations = kept
    section.branches = kept_branches
