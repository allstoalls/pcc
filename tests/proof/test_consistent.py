"""The kernel's core proves no falsehood."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import rules_consistent as rules
from pcc.proof.session import CheckError, Session


def climb(count):
    """A program that builds ``count`` universes and rules out a proof of everything in them."""
    lines = [
        "from pcc.proof.prelude import Empty, Nil, Refl",
        "from pcc.proof.runtime import Fn, Level, Nat, Type",
        "from pcc.proof.rules_consistent import Stage, height, holds_nothing, next_stage, none_so_high, raised, stage_0",
        "from pcc.proof.rules_fits import Small",
        "from pcc.proof.rules_terms import Prod, Sort, Term, Var",
        "from pcc.proof.rules_typing import Typed",
        "def low_0(i: Nat, a: Term) -> Type:",
        "    return holds_nothing(i, a)",
        "def built_0() -> Stage[0, lambda i: lambda a: low_0(i, a)]:",
        "    return stage_0()",
    ]
    for n in range(count):
        lines += [
            f"def low_{n + 1}(i: Nat, a: Term) -> Type[{n + 1}]:",
            f"    return raised({n}, lambda k: lambda t: low_{n}(k, t), i, a)",
            f"def built_{n + 1}() -> Stage[{n + 1}, lambda i: lambda a: low_{n + 1}(i, a)]:",
            f"    return next_stage({n}, lambda k: lambda t: low_{n}(k, t), built_{n}())",
        ]
    lines += [
        "def no_proof(",
        "    t: Term, d: Typed[Nil(), t, Prod(Sort(0), Var(0))],",
        f"    small: Small[height(Prod(Sort(0), Var(0)), d), {count}],",
        ") -> Empty:",
        f"    return none_so_high({count}, lambda k: lambda a: low_{count}(k, a), built_{count}(), Refl(), t, d, small)",
    ]
    return "\n".join(lines) + "\n"


def test_no_proof_of_everything_in_five_universes():
    Session()._check_source("<claims>", "claims", climb(5))


def test_a_universe_needs_a_larger_one_to_be_read():
    text = climb(2).replace("Type[2]", "Type[1]")
    with pytest.raises(CheckError):
        Session()._check_source("<claims>", "claims", text)


MUTANTS = {
    "a universe holds itself": ("sort: Pi[Nat, lambda i: Pi[Nat, lambda j: Fn[Less[i, j], ", "sort: Pi[Nat, lambda i: Pi[Nat, lambda j: Fn[Small[i, j], "),
    "a variable has members": ("    none: Pi[Term, lambda t: Fn[P(t), Empty]]", "    none: Pi[Term, lambda t: Fn[P(t), Unit]]"),
    "a universe lies above its levels": ("            return less_not_same(n - 1, one_less(larger(n, n - 1), n - 1, less))", "            return less_not_same(n, less)"),
    "zero is a type": ("    num: Fn[Less[0, n], low(0)(Num())]", "    num: Fn[Less[0, n], low(0)(Zero())]"),
}


@pytest.mark.parametrize("name", MUTANTS)
def test_a_wrong_reading_is_refused(name):
    old, new = MUTANTS[name]
    text = Path(rules.__file__).read_text("utf-8")
    assert text.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<mutant>", "mutant", text.replace(old, new))
