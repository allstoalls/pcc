"""When can a planner rule out every match without visiting instructions?

A successful match must read a row satisfying a predicate from a particular
function's table. The table can contain unused rows. Instruction order,
repeated references and block shape do not matter. Each reference must be
in range and the planner must read the same table and predicate it probed.

This proves the exclusion step. The backend tests bind the table projections
to packed call flags and binary opcode texts on both IR paths.
"""

from __future__ import annotations

from pcc.proof.arithmetic import bor_left, bor_right
from pcc.proof.lists import item, length
from pcc.proof.prelude import Eq, absurd, bor
from pcc.proof.runtime import Bool, Fn, Level, Nat, Type, linear


def present[u: Level, A: Type[u]](rows: list[A], matches: Fn[A, Bool]) -> Bool:
    match rows:
        case []:
            return False
        case [row, *rest]:
            return bor(matches(row), present(rest, matches))


def excluded[u: Level, A: Type[u]](
    rows: list[A], matches: Fn[A, Bool], index: Nat,
    inside: Eq[index < length(rows), True],
    absent: Eq[present(rows, matches), False],
) -> Eq[matches(item(rows, index, inside)), False]:
    match rows, index:
        case ([], _):
            return absurd(linear(inside))
        case ([row, *rest], 0):
            return bor_left(matches(row), present(rest, matches), absent)
        case ([row, *rest], _):
            return excluded(
                rest, matches, index - 1, linear(inside),
                bor_right(matches(row), present(rest, matches), absent),
            )
