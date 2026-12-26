"""The operand representation of an indexed instruction.

The inputs are the final nonnegative value IDs after any slot promotion.
The first two fit in the instruction. On the third use, move the second to
the overflow arena and save the negative encoding of the starting offset.
Further instructions may append their own data to the same arena.

This models the producer in ir/direct_indexed_kernel.py and the reader in
backend/self_backend_kernel.py. It assumes in-range machine offsets, a
faithful append-only arena and an already resolved operand stream.
"""

from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import suc_add, zero_add
from pcc.proof.integer import pos
from pcc.proof.lists import append_assoc, append_nil, dropped, taken
from pcc.proof.prelude import And, Both, Eq, Refl, cong, cong2, monus, sym, trans
from pcc.proof.runtime import Data, Int, Nat, linear, nonneg


class Facts(Data):
    """The use count, the two inline words and the current overflow arena."""


@dataclass(frozen=True)
class Row(Facts):
    count: Nat
    first: Int
    second: Int
    arena: list[Nat]


def marker(start: Nat) -> Int:
    return -nonneg(start) - nonneg(2)


def invert(start: Nat) -> Eq[-marker(start) - nonneg(2), nonneg(start)]:
    return linear()


def push(row: Facts, value: Nat) -> Facts:
    match row.count:
        case 0:
            return Row(1, nonneg(value), row.second, row.arena)
        case 1:
            return Row(2, row.first, nonneg(value), row.arena)
        case 2:
            return Row(3, row.first, marker(len(row.arena)), row.arena + [pos(row.second), value])
        case _:
            return Row(row.count + 1, row.first, row.second, row.arena + [value])


def emit(values: list[Nat], row: Facts) -> Facts:
    match values:
        case []:
            return row
        case [value, *rest]:
            return emit(rest, push(row, value))


def publish(values: list[Nat], before: list[Nat]) -> Facts:
    return emit(values, Row(0, -nonneg(1), -nonneg(1), before))


def read(row: Facts, later: list[Nat]) -> list[Nat]:
    match row.count:
        case 0:
            return []
        case 1:
            return [pos(row.first)]
        case 2:
            return [pos(row.first), pos(row.second)]
        case _:
            start = pos(-row.second - nonneg(2))
            return [pos(row.first), *taken(dropped(row.arena + later, start), monus(row.count, 1))]


def spill(values: list[Nat], n: Nat, first: Int, code: Int, arena: list[Nat]) -> Eq[
    emit(values, Row(n + 3, first, code, arena)),
    Row((n + len(values)) + 3, first, code, arena + values)
]:
    match values:
        case []:
            return cong(lambda xs: Row(n + 3, first, code, xs), sym(append_nil(arena)))
        case [value, *rest]:
            return trans(
                spill(rest, n + 1, first, code, arena + [value]),
                cong2(lambda k: lambda xs: Row(k + 3, first, code, xs),
                      suc_add(n, len(rest)), append_assoc(arena, [value], rest)))


def packed(x: Nat, y: Nat, z: Nat, rest: list[Nat], before: list[Nat]) -> Eq[
    publish([x, y, z, *rest], before),
    Row(len(rest) + 3, nonneg(x), marker(len(before)), before + [y, z, *rest])
]:
    return trans(
        spill(rest, 0, nonneg(x), marker(len(before)), before + [y, z]),
        cong2(lambda n: lambda xs: Row(n + 3, nonneg(x), marker(len(before)), xs),
              zero_add(len(rest)), append_assoc(before, [y, z], rest)))


def use_count(row: Facts) -> Nat:
    return row.count


def count_written(values: list[Nat], before: list[Nat]) -> Eq[
    publish(values, before).count, len(values)
]:
    match values:
        case []:
            return Refl()
        case [x]:
            return Refl()
        case [x, y]:
            return Refl()
        case [x, y, z, *rest]:
            return cong(use_count, packed(x, y, z, rest, before))


def spill_bounds(start: Nat, count: Nat, index: Nat,
                 tail: Eq[1 <= index, True], valid: Eq[index < count, True]) -> And[
    Eq[start <= monus(start + index, 1), True],
    Eq[monus(start + index, 1) < start + monus(count, 1), True]
]:
    """Every read past the first use is within this instruction's own slice."""
    return Both(linear(tail), linear(tail, valid))


def prefix(xs: list[Nat], later: list[Nat]) -> Eq[taken(xs + later, len(xs)), xs]:
    match xs:
        case []:
            return Refl()
        case [x, *rest]:
            return cong(lambda tail: [x, *tail], prefix(rest, later))


def window(before: list[Nat], xs: list[Nat], later: list[Nat]) -> Eq[
    taken(dropped((before + xs) + later, len(before)), len(xs)), xs
]:
    match before:
        case []:
            return prefix(xs, later)
        case [_, *rest]:
            return window(rest, xs, later)


def read_written(values: list[Nat], before: list[Nat], later: list[Nat]) -> Eq[
    read(publish(values, before), later), values
]:
    match values:
        case []:
            return Refl()
        case [x]:
            return Refl()
        case [x, y]:
            return Refl()
        case [x, y, z, *rest]:
            return trans(
                cong(lambda row: read(row, later), packed(x, y, z, rest, before)),
                cong(lambda xs: [x, *xs], trans(
                    cong(lambda start: taken(dropped((before + [y, z, *rest]) + later, pos(start)),
                                               len(rest) + 2), invert(len(before))),
                    window(before, [y, z, *rest], later))))
