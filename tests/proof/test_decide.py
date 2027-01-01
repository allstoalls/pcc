"""The core rules decided without a bound on the work, against the kernel that runs."""

from __future__ import annotations

import random
from itertools import product
from pathlib import Path

import pytest

from pcc.proof import rules_check, rules_decide, rules_normal, rules_syntax
from pcc.proof.kernel import Context, KernelError
from pcc.proof.prelude import Cons, Inl, Just, Nil
from pcc.proof.rules_falsity import finished
from pcc.proof.rules_typing import Empty_, More
from pcc.proof.session import CheckError, Session
from tests.proof.test_rules import (
    ARROWS, CONTEXTS, FIRST_CASES, FUEL, MOTIVES, NUMBER_CONTEXTS, NUMBERS, RECURSION_CONTEXTS, STEPS, A, L, N, P, R, S, V, Z, from_core,
    kernel_with_numbers, numeral, terms_of_size, terms_with_numbers, to_core,
)

#: The theorems as they are to be read. Each states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.prelude import Dec, Empty, List
from pcc.proof.rules_check import Found
from pcc.proof.rules_decide import Answer, Checked, Norm, TooHigh, alike_decided, check, checking_decided, decide, fits_decided, in_universes, typing_decided
from pcc.proof.rules_fits import Fits
from pcc.proof.rules_normal import Halts, Tower
from pcc.proof.rules_reduction import Alike
from pcc.proof.rules_terms import Sort, Term
from pcc.proof.rules_typing import Typed, Valid
from pcc.proof.runtime import Fn, Level, Nat, Type


def common_reduct(a: Term, b: Term, ha: Halts[a], hb: Halts[b]) -> Dec[Alike[a, b]]:
    return alike_decided(a, b, ha, hb)


def fitting(a: Term, c: Term, ha: Halts[a], hc: Halts[c]) -> Dec[Fits[a, c]]:
    return fits_decided(a, c, ha, hc)


def typing(norm: Norm[Empty], ctx: List[Term], t: Term, valid: Valid[ctx]) -> Dec[Found[ctx, t]]:
    return typing_decided(norm, ctx, t, valid)


def checking(norm: Norm[Empty], ctx: List[Term], t: Term, a: Term, n: Nat, valid: Valid[ctx], da: Typed[ctx, a, Sort(n)]) -> Dec[Typed[ctx, t, a]]:
    return checking_decided(norm, ctx, t, a, n, valid, da)


def typing_within[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], t: Term, valid: Valid[ctx]) -> Answer[
    TooHigh[n], ctx, t
]:
    return decide(in_universes(n, low, tower), ctx, t, valid)


def checking_within[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], t: Term, a: Term, k: Nat, valid: Valid[ctx], da: Typed[ctx, a, Sort(k)],
) -> Checked[TooHigh[n], ctx, t, a]:
    return check(in_universes(n, low, tower), ctx, t, a, k, valid, da)
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


MUTANTS = {
    "a larger universe fits a smaller one": ("            match same_number(larger(n, m), m):", "            match same_number(larger(n, m), n):"),
    "the domain may fit the argument": ("fits_decided(c1, a, hc, Pair(a, Both(Stay(), na)))", "fits_decided(a, c1, Pair(a, Both(Stay(), na)), hc)"),
    "a variable outside the context has a type": ("            return No(lambda p: no_place(x, p))", "            return Yes(Pair(Var(x), Here(Refl())))"),
    "terms of two kinds are the same": ("            return No(lambda e: apart(cong(kind, e)))", "            return same_kind(t, u, Refl())"),
    "zero is the type of numbers": ("        case Zero():\n            return 6", "        case Zero():\n            return 5"),
    "a successor is typed whatever its part reduces to": (
        "OfSucc(Convert(p, 0, dp, Same(alike_reduct(p, r)), OfNum()))", "OfSucc(Convert(p, 0, dp, Same(alike_reduct(p, run)), OfNum()))",
    ),
    "a recursion is a successor": ("        case Rec(_, _, _, _):\n            return 8", "        case Rec(_, _, _, _):\n            return 7"),
    "the first case of a recursion is checked as a number": (
        "checked(norm, ctx, z, App(p, Zero()), level, valid, motive_at(ctx, p, Zero(), level, dp, OfZero()), zero)",
        "checked(norm, ctx, z, Num(), 0, valid, OfNum(), zero)",
    ),
}


@pytest.mark.parametrize("name", MUTANTS)
def test_a_wrong_decision_is_refused(name):
    old, new = MUTANTS[name]
    syntax = ("terms of two kinds are the same", "zero is the type of numbers", "a recursion is a successor")
    source = rules_syntax if name in syntax else rules_decide
    text = Path(source.__file__).read_text("utf-8")
    assert text.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<mutant>", "mutant", text.replace(old, new))


# -- the kernel that runs ----------------------------------------------------


def halting(universes):
    """The proof that typed terms halt, by a tower of that many universes, as the program it is."""
    tower = rules_normal.ground()
    for n in range(universes):
        tower = rules_normal.taller(n, None, tower)
    return rules_decide.in_universes(universes, None, tower)


class Pair:
    """One context, for the kernel and for the proved decision."""

    def __init__(self, norm, *types):
        self.norm, self.kernel = norm, kernel_with_numbers()
        self.ctx, self.model, self.valid = Context(), Nil(), Empty_()
        for type_ in types:
            found = rules_decide.as_type(norm, self.model, type_, self.valid, rules_decide.decide(norm, self.model, type_, self.valid))
            self.valid = More(found.n, self.valid, rules_check.in_universe(self.model, type_, found.type_, found.n, found.typed, found.run))
            value = self.kernel.machine(self.ctx).evaluate(to_core(type_), self.ctx.env())
            self.model, self.ctx = Cons(type_, self.model), self.ctx.extend("x", value)

    def kernel_type(self, term):
        try:
            value = self.kernel.infer(self.ctx, to_core(term))
        except KernelError:
            return None
        return from_core(self.kernel.machine(self.ctx).quote(value, self.ctx.size))

    def decided_type(self, term):
        """The normal form of the least type, ``None`` where a proof says there is no type."""
        answer = rules_decide.decide(self.norm, self.model, term, self.valid)
        if isinstance(answer, rules_decide.HasNone):
            return None
        assert isinstance(answer, rules_decide.Has), f"{term}: {answer}"
        halts = self.norm(self.model)(term)(answer.type_)(self.valid)(answer.typed)
        assert isinstance(halts, Inl), f"{term}: {halts}"
        return halts.left.right.witness

    def compare(self, term):
        """Whether both accept ``term``; the test fails where they disagree."""
        kernel, decided = self.kernel_type(term), self.decided_type(term)
        assert kernel == decided, f"{term}: the kernel says {kernel}, the proved decision {decided}"
        return decided is not None


@pytest.fixture(scope="module")
def norm():
    return halting(6)


@pytest.mark.parametrize("name", CONTEXTS)
def test_the_kernel_agrees_on_every_small_term(name, norm):
    pair, known = Pair(norm, *CONTEXTS[name]), {}
    leaves = [V(index) for index in range(4)] + [S(0), S(1)]
    accepted = sum(pair.compare(term) for size in (1, 3, 5) for term in terms_of_size(size, leaves, known))
    assert accepted > 100


@pytest.mark.parametrize("name", NUMBER_CONTEXTS)
def test_the_kernel_agrees_on_numbers(name, norm):
    pair, known = Pair(norm, *NUMBER_CONTEXTS[name]), {}
    leaves = [V(index) for index in range(4)] + [S(0), N(), Z()]
    accepted = sum(pair.compare(term) for size in (1, 2, 3, 4) for term in terms_with_numbers(size, leaves, known))
    assert accepted > 20


@pytest.mark.parametrize("name", RECURSION_CONTEXTS)
def test_the_kernel_agrees_on_recursion(name, norm):
    # Every second of each kind of part: the decision takes about a second for a recursion that it accepts.
    pair = Pair(norm, *RECURSION_CONTEXTS[name])
    accepted = sum(pair.compare(R(*parts)) for parts in product(MOTIVES[:4], FIRST_CASES[::2], STEPS[::2], NUMBERS[::2]))
    assert accepted > 3


def test_a_recursion_in_a_type_is_reduced_without_a_bound(norm):
    """``ARROWS 2`` reduces in five steps. ``infer`` with three does not find the function type; the decision has no bound."""
    pair = Pair(norm)
    term = L(A(ARROWS, numeral(2)), A(A(V(0), Z()), Z()))
    assert pair.compare(term) and pair.decided_type(term) == P(P(N(), P(N(), N())), N())
    assert not isinstance(rules_check.infer(3, Nil(), term, Empty_()), Just)
    assert isinstance(rules_check.infer(FUEL, Nil(), term, Empty_()), Just)


def test_the_kernel_agrees_on_terms_with_redexes(norm):
    """Terms put together from accepted ones; the types are found without a bound on the steps."""
    pair, chance = Pair(norm, *CONTEXTS["a dependent type"]), random.Random(11)
    scope = pair.ctx.size
    pool = [S(0), S(1), *map(V, range(scope))]

    def grow(depth, scope):
        if depth == 0 or chance.random() < 0.2:
            return V(chance.randrange(scope)) if scope and chance.random() < 0.75 else S(0)
        make = chance.choice((P, L, A))
        return make(grow(depth - 1, scope), grow(depth - 1, scope + (make is not A)))

    accepted = redexes = refused = 0
    for _ in range(400):
        argument = chance.choice(pool)
        kind = chance.random()
        if kind < 0.6:
            domain = pair.kernel_type(argument) if chance.random() < 0.9 else chance.choice(pool)
            term = A(L(domain, grow(2, scope + 1)), argument)
        else:
            term = A(chance.choice(pool), argument) if kind < 0.8 else chance.choice((P, L))(argument, grow(2, scope + 1))
        if pair.compare(term):
            accepted += 1
            redexes += not finished(term)
            if len(str(term)) < 300:
                pool.append(term)
        else:
            refused += 1
    assert accepted > 40 and redexes > 25 and refused > 40


def test_a_term_above_the_universes_is_declined_with_the_term():
    """Two universes do not read ``Sort(2)``; the answer names a derivation that speaks of it."""
    term = A(L(S(1), V(0)), S(0))
    answer = rules_decide.decide(halting(2), Nil(), term, Empty_())
    assert isinstance(answer, rules_decide.Declined)
    assert rules_decide.height(answer.why.a, answer.why.typed) > 2
    answer = rules_decide.decide(halting(6), Nil(), term, Empty_())
    assert isinstance(answer, rules_decide.Has) and answer.type_ == S(1)


def test_a_refusal_comes_with_its_reason():
    """Where ``infer`` only finds nothing, ``decide`` holds a function from any typing to a contradiction."""
    answer = rules_decide.decide(halting(6), Nil(), A(S(0), S(0)), Empty_())
    assert isinstance(answer, rules_decide.HasNone) and callable(answer.none)
