"""Registers hold what an error block reads, whichever way out of a block leads to it."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import error_exits
from pcc.proof.session import CheckError, Session

CLAIMS = """
from __future__ import annotations

from pcc.proof.error_exits import Agree, Apart, Leave, Step, after, before, carried_out, in_registers, leaves_alike
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Fn, Nat


def branches_alike(
    steps: list[Step], needs: Fn[Nat, Bool], condition: Nat, later: list[Step], out: Fn[Nat, Bool], colour: Fn[Nat, Nat],
    values: Fn[Nat, Nat], registers: Fn[Nat, Nat], apart: Apart(steps + [Leave(needs, condition), *later], out, colour),
    same: Agree(lambda v: before(steps + [Leave(needs, condition), *later], out, v), colour, values, registers),
) -> Eq[after(values, steps)(condition), in_registers(colour, registers, steps)(colour(condition))]:
    return leaves_alike(steps, needs, condition, later, out, colour, values, registers, apart, same)


def finds_its_values(
    steps: list[Step], needs: Fn[Nat, Bool], condition: Nat, later: list[Step], out: Fn[Nat, Bool], colour: Fn[Nat, Nat],
    values: Fn[Nat, Nat], registers: Fn[Nat, Nat], apart: Apart(steps + [Leave(needs, condition), *later], out, colour),
    same: Agree(lambda v: before(steps + [Leave(needs, condition), *later], out, v), colour, values, registers),
) -> Agree(needs, colour, after(values, steps), in_registers(colour, registers, steps)):
    return carried_out(steps, needs, condition, later, out, colour, values, registers, apart, same)
"""


def test_the_theorems_are_about_the_run_and_its_registers():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize("kept, forgotten", (
    # A walk that adds nothing for a way out, and one that forgets what a call changes.
    ("return condition == v or (needs(v) or before(later, out, v))", "return condition == v or before(later, out, v)"),
    ("return lambda r: rest(r) if changes(r) else registers(r)", "return lambda r: rest(r)"),
))
def test_the_checker_refuses_a_walk_that_forgets(kept, forgotten):
    source = Path(error_exits.__file__).read_text(encoding="utf-8")
    assert source.count(kept) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<forgets>", "forgets", source.replace(kept, forgotten))
