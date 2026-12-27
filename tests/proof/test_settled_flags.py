"""A function whose flags were settled computes what it did before."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import settled_flags
from pcc.proof.session import CheckError, Session

CLAIMS = """
from __future__ import annotations

from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Fn, Nat, Pi
from pcc.proof.settled_flags import Act, Followed, Last, Wanted, run, run_settled, settled_alike, wants


def from_its_entry(
    blocks: Nat, acts: Fn[Nat, list[Act]], lasts: Fn[Nat, Last], facts: Fn[Nat, Fn[Nat, Fn[Bool, Bool]]],
    ahead: Fn[Nat, Fn[Nat, Bool]],
    followed: Pi[Nat, lambda t: Followed(acts(t), lasts(t), facts(t), lambda r: lambda x: True, facts)],
    wanted: Pi[Nat, lambda t: Wanted(acts(t), lasts(t), ahead)],
    begins: Pi[Nat, lambda t: Pi[Nat, lambda f: Fn[Eq[wants(acts(t), lasts(t), ahead, f), True], Eq[ahead(t)(f), True]]]],
    flags: Fn[Nat, Bool], entry: Pi[Nat, lambda f: Eq[facts(0)(f)(flags(f)), True]],
) -> Eq[run(blocks, acts, lasts, 0, flags, []), run_settled(blocks, acts, lasts, 0, flags, [])]:
    return settled_alike(
        blocks, acts, lasts, facts, ahead, followed, wanted, begins, 0, flags, flags, [], entry, lambda f: lambda yes: Refl(),
    )
"""


def test_every_run_from_the_entry_reads_the_same():
    Session()._check_source("<claims>", "claims", CLAIMS.replace("prelude import Eq", "prelude import Eq, Refl"))


@pytest.mark.parametrize("kept, forgotten", (
    # A read whose other value is not ruled out, or a branch on one.
    ("            return Eq[may(not x), False]\n", "            return Unit\n"),
    ("return And[Eq[heard(read)(not x), False], Within(may, facts(yes if x else no))]", "return Within(may, facts(yes if x else no))"),
    # What an error's landing can find there, and what it reads.
    ("return And[Within(may, facts(target)), Followed(later, last, may, heard, facts)]", "return Followed(later, last, may, heard, facts)"),
    ("return ahead(target)(f) or wants(later, last, ahead, f)", "return wants(later, last, ahead, f)"),
    # A write that is left out although something wants it.
    ("return And[Fn[Eq[kept, False], Eq[wants(later, last, ahead, flag), False]], Wanted(later, last, ahead)]", "return Wanted(later, last, ahead)"),
    # What was read elsewhere is not what the flag has now.
    ("            return heard(read)\n", "            return lambda y: not heard(read)(y)\n"),
))
def test_the_checker_refuses_a_pass_that_forgets(kept, forgotten):
    source = Path(settled_flags.__file__).read_text(encoding="utf-8")
    assert source.count(kept) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<forgets>", "forgets", source.replace(kept, forgotten))
