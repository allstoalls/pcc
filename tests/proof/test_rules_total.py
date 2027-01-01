"""What keeps a derivation within the first universes."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import rules_total
from pcc.proof.session import CheckError, Session

#: The lemmas as they are to be read. Each states its claim again, so a weaker lemma fails here.
CLAIMS = '''
from pcc.proof.prelude import Cons, List
from pcc.proof.rules_consistent import Less, Within
from pcc.proof.rules_normal import Tower, ValidWithin
from pcc.proof.rules_reduction import Par, Pars
from pcc.proof.rules_terms import Lam, Prod, Rename, Sort, Subst, Term, first, rename, shift, subst
from pcc.proof.rules_total import (
    FillsWithin, LamWithin, ProdWithin, Room, SortWithin, lam_parts_within, level_low, prod_parts_within, put_in_within, rename_within,
    par_within, pars_within, shift_within, sort_within, subst_within, var_sort_within,
)
from pcc.proof.rules_typing import (
    At, Fills, Renames, Typed, Valid, lam_parts, prod_parts, type_sort, typed_par, typed_pars,
    typed_put_in, typed_rename, typed_shift, typed_subst, var_sort,
)
from pcc.proof.runtime import Fn, Level, Nat, Type


def renaming_keeps_it(
    n: Nat, ctx: List[Term], new: List[Term], rho: Rename, ok: Renames(ctx, new, rho), t: Term, c: Term, d: Typed[ctx, t, c],
    within: Within(n, c, d),
) -> Within(n, rename(rho, c), typed_rename(ctx, new, rho, ok, t, c, d)):
    return rename_within(n, ctx, new, rho, ok, t, c, d, within)


def shifting_keeps_it(n: Nat, ctx: List[Term], b: Term, t: Term, a: Term, d: Typed[ctx, t, a], within: Within(n, a, d)) -> Within(
    n, shift(a), typed_shift(ctx, b, t, a, d)
):
    return shift_within(n, ctx, b, t, a, d, within)


def substitution_keeps_it(
    n: Nat, ctx: List[Term], new: List[Term], s: Subst, ok: Fills(ctx, new, s), fine: FillsWithin(n, ctx, new, s, ok), t: Term, c: Term,
    d: Typed[ctx, t, c], within: Within(n, c, d),
) -> Within(n, subst(s, c), typed_subst(ctx, new, s, ok, t, c, d)):
    return subst_within(n, ctx, new, s, ok, fine, t, c, d, within)


def putting_a_term_in_keeps_it(
    n: Nat, ctx: List[Term], b: Term, t: Term, a: Term, m: Term, d: Typed[Cons(b, ctx), t, a], dm: Typed[ctx, m, b], one: Within(n, a, d),
    two: Within(n, b, dm),
) -> Within(n, subst(lambda x: first(m, x), a), typed_put_in(ctx, b, t, a, m, d, dm)):
    return put_in_within(n, ctx, b, t, a, m, d, dm, one, two)


def the_parts_of_a_product_have_it(
    n: Nat, ctx: List[Term], a: Term, b: Term, c: Term, d: Typed[ctx, Prod(a, b), c], within: Within(n, c, d),
) -> ProdWithin(n, prod_parts(ctx, a, b, c, d)):
    return prod_parts_within(n, ctx, a, b, c, d, within)


def the_universe_of_a_type_is_in_the_tower[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], a: Term, i: Nat, valid: Valid[ctx], fine: ValidWithin(n, valid),
    d: Typed[ctx, a, Sort(i)], within: Within(n, Sort(i), d),
) -> Less[i, n]:
    return level_low(n, low, tower, ctx, a, i, valid, fine, d, within)


def claim_lam_parts_within(n: Nat, ctx: List[Term], a: Term, b: Term, c: Term, d: Typed[ctx, Lam(a, b), c], within: Within(n, c, d)) -> LamWithin(
    n, lam_parts(ctx, a, b, c, d)
):
    return lam_parts_within(n, ctx, a, b, c, d, within)


def claim_var_sort_within(n: Nat, ctx: List[Term], x: Nat, a: Term, valid: Valid[ctx], at: At[ctx, x, a], fine: ValidWithin(n, valid)) -> SortWithin(
    n, var_sort(ctx, x, a, valid, at)
):
    return var_sort_within(n, ctx, x, a, valid, at, fine)


def claim_sort_within[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], t: Term, c: Term, valid: Valid[ctx], fine: ValidWithin(n, valid),
    d: Typed[ctx, t, c], within: Within(n, c, d), room: Room(n, c, d),
) -> SortWithin(n, type_sort(ctx, t, c, valid, d)):
    return sort_within(n, low, tower, ctx, t, c, valid, fine, d, within, room)


def claim_par_within[u: Level, v: Term](
    h: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[h, low], ctx: List[Term], t: Term, c: Term, valid: Valid[ctx], fine: ValidWithin(h, valid),
    d: Typed[ctx, t, c], within: Within(h, c, d), r: Par[t, v],
) -> Within(h, c, typed_par(ctx, t, c, valid, d, r)):
    return par_within(h, low, tower, ctx, t, c, valid, fine, d, within, r)


def claim_pars_within[u: Level, v: Term](
    h: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[h, low], ctx: List[Term], t: Term, c: Term, valid: Valid[ctx], fine: ValidWithin(h, valid),
    d: Typed[ctx, t, c], within: Within(h, c, d), r: Pars[t, v],
) -> Within(h, c, typed_pars(ctx, t, c, valid, d, r)):
    return pars_within(h, low, tower, ctx, t, c, valid, fine, d, within, r)
'''

#: Lemmas that say more than is true, each as a change of the module's text.
MUTANTS = {
    "a renamed derivation is within one universe fewer": (
        ") -> Within(n, rename(rho, c), typed_rename(ctx, new, rho, ok, t, c, d)):",
        ") -> Within(n - 1, rename(rho, c), typed_rename(ctx, new, rho, ok, t, c, d)):",
    ),
    "substitution needs nothing of what is put in": (
        "        case (Var(x), OfVar(at), _):\n            return fine(x)(c)(at)",
        "        case (Var(x), OfVar(at), _):\n            return Tt()",
    ),
}


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_the_module_says_what_it_leaves_open():
    text = Path(rules_total.__file__).read_text("utf-8")
    assert "The induction along ``decide`` is separate" in text
    assert "def total" not in text


@pytest.mark.parametrize("name", sorted(MUTANTS))
def test_a_stronger_lemma_is_refused(name):
    old, new = MUTANTS[name]
    text = Path(rules_total.__file__).read_text("utf-8")
    assert text.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<mutant>", "pcc.proof.rules_total", text.replace(old, new))
