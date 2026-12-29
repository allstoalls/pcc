"""An async generator can return a value and its origin in separate words.

The low 22 bits hold the resume index and the wait bit. Next are a delegate
cell plus one (zero means none), the line number, then the pass bit. An
ordinary delegated step with the pass bit set always has a positive cell.
An async yield has no delegate. The spare combination distinguishes it
from an await without allocating a marker around the value.

The state magnitude fits signed i64 even when the throw path temporarily
negates it. The value remains the same owned reference. Dispatch and error
handling still belong to the surrounding coroutine and awaitable.
"""

from __future__ import annotations

from pcc.proof.lists import same, same_true
from pcc.proof.numbers import division_unique
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Nat, linear, rewrite, suc


def pack(low: Nat, cell: Nat, line: Nat, high: Nat) -> Nat:
    return low + 4194304 * cell + 4398046511104 * line + 4611686018427387904 * high


def fields(word: Nat) -> list[Nat]:
    return [word % 4194304, word // 4194304 % 1048576, word // 4398046511104 % 1048576,
            word // 4611686018427387904]


def unpack(low: Nat, cell: Nat, line: Nat, high: Nat,
           a: Eq[low < 4194304, True], b: Eq[cell < 1048576, True],
           c: Eq[line < 1048576, True], d: Eq[high < 2, True]) -> And[
    Eq[fields(pack(low, cell, line, high)), [low, cell, line, high]],
    Eq[pack(low, cell, line, high) < 9223372036854775808, True]
]:
    word = pack(low, cell, line, high)
    rows = line + 1048576 * high
    cells = cell + 1048576 * rows
    first = division_unique(word, 4194304, cells, low, linear(), a, Refl())
    second = division_unique(cells, 1048576, rows, cell, linear(), b, Refl())
    third = division_unique(word, 4398046511104, rows, low + 4194304 * cell,
                            linear(), linear(a, b), Refl())
    fourth = division_unique(rows, 1048576, high, line, linear(), c, Refl())
    last = division_unique(word, 4611686018427387904, high,
                           low + 4194304 * cell + 4398046511104 * line, linear(), linear(a, b, c), Refl())
    read: Eq[fields(word), [low, cell, line, high]] = rewrite(
        first.right, rewrite(first.left, rewrite(second.right, rewrite(
            third.left, rewrite(fourth.right, rewrite(last.left, Refl()))))))
    return Both(read, linear(a, b, c, d))


def route(data: list[Nat], value: Nat) -> list[Nat]:
    """The low word, source line and payload on each suspension path."""
    match data:
        case [low, 0, line, 1]:
            return [1, low, line, value]
        case [low, cell, line, 1]:
            return [2, low, cell, line, value]
        case [low, cell, line, 0]:
            return [0, low, cell, line, value]
        case _:
            return []


def accepts(layout: list[Nat]) -> Bool:
    return same(layout, [4194304, 4398046511104, 4611686018427387904])


def emit(layout: list[Nat], low: Nat, line: Nat) -> Nat:
    match layout:
        case [_, stride, tag]:
            return low + stride * line + tag
        case _:
            return 0


def delivered(layout: list[Nat], low: Nat, line: Nat, value: Nat,
              ok: Eq[accepts(layout), True], a: Eq[low < 2097152, True], c: Eq[line < 1048576, True]) -> Eq[
    route(fields(emit(layout, low, line)), value), [1, low, line, value]
]:
    shape = same_true(layout, [4194304, 4398046511104, 4611686018427387904], ok)
    read = unpack(low, 0, line, 1, linear(a), Refl(), c, Refl())
    at: Eq[low + 4398046511104 * line + 4611686018427387904, pack(low, 0, line, 1)] = linear()
    return rewrite(shape, rewrite(at, rewrite(read.left, Refl())))


def delegated(low: Nat, cell: Nat, line: Nat, value: Nat, a: Eq[low < 4194304, True],
              b: Eq[suc(cell) < 1048576, True], c: Eq[line < 1048576, True]) -> Eq[
    route(fields(pack(low, suc(cell), line, 1)), value), [2, low, suc(cell), line, value]
]:
    return rewrite(unpack(low, suc(cell), line, 1, a, b, c, Refl()).left, Refl())


def ordinary(low: Nat, cell: Nat, line: Nat, value: Nat, a: Eq[low < 4194304, True],
             b: Eq[cell < 1048576, True], c: Eq[line < 1048576, True]) -> Eq[
    route(fields(pack(low, cell, line, 0)), value), [0, low, cell, line, value]
]:
    match cell:
        case 0:
            return rewrite(unpack(low, 0, line, 0, a, b, c, Refl()).left, Refl())
        case _:
            return rewrite(unpack(low, cell, line, 0, a, b, c, Refl()).left, Refl())
