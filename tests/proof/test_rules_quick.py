"""The checker without the derivations, against the proved checker it stands for."""

from __future__ import annotations

import random
import time
from itertools import product
from pathlib import Path

import pytest

from pcc.proof import rules_check, rules_quick
from pcc.proof.prelude import Cons, Just, Nil, Nothing
from pcc.proof.rules_typing import Empty_, More
from pcc.proof.session import CheckError, Session
from tests.proof.test_rules import (
    ARROWS, CONTEXTS, FIRST_CASES, MOTIVES, NUMBER_CONTEXTS, NUMBERS, RECURSION_CONTEXTS, STEPS, A, L, N, P, R, S, Su, V, Z, numeral,
    terms_of_size, terms_with_numbers,
)

#: The theorems as they are to be read. Each states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.prelude import Eq, Just, List, Maybe, Nothing
from pcc.proof.rules_check import infer
from pcc.proof.rules_quick import checked, declines, erased, fits_in, in_a_universe, kind, level_in, sound, type_of
from pcc.proof.rules_terms import Sort, Term
from pcc.proof.rules_typing import Typed, Valid
from pcc.proof.runtime import Nat


def the_same_answer(fuel: Nat, ctx: List[Term], t: Term, valid: Valid[ctx]) -> Eq[kind(infer(fuel, ctx, t, valid)), type_of(fuel, ctx, t)]:
    return erased(fuel, ctx, t, valid)


def an_answer_is_a_type(fuel: Nat, ctx: List[Term], t: Term, c: Term, valid: Valid[ctx], e: Eq[type_of(fuel, ctx, t), Just(c)]) -> Typed[ctx, t, c]:
    return sound(fuel, ctx, t, c, valid, e)


def declined_together(fuel: Nat, ctx: List[Term], t: Term, valid: Valid[ctx], e: Eq[type_of(fuel, ctx, t), Nothing()]) -> Eq[
    kind(infer(fuel, ctx, t, valid)), Nothing()
]:
    return declines(fuel, ctx, t, valid, e)


def a_type_is_read(fuel: Nat, ctx: List[Term], a: Term, n: Nat, valid: Valid[ctx], e: Eq[level_in(fuel, type_of(fuel, ctx, a)), Just(n)]) -> Typed[
    ctx, a, Sort(n)
]:
    return in_a_universe(fuel, ctx, a, n, valid, e)


def what_is_accepted_is_a_member(
    fuel: Nat, ctx: List[Term], t: Term, a: Term, n: Nat, valid: Valid[ctx],
    type_: Eq[level_in(fuel, type_of(fuel, ctx, a)), Just(n)], fits: Eq[fits_in(fuel, a, type_of(fuel, ctx, t)), True],
) -> Typed[ctx, t, a]:
    return checked(fuel, ctx, t, a, n, valid, type_, fits)
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


#: Quick checkers that answer otherwise than the proved one. None may be accepted as agreeing.
MUTANTS = {
    "a larger universe fits a smaller one": ("            return nat_same(larger(n, m), m)", "            return nat_same(larger(n, m), n)"),
    "an argument of any type is taken": (
        "return answer_if(does_fit(settle(fuel, c), settle(fuel, a)), put_in(b, m))", "return answer_if(True, put_in(b, m))",
    ),
    "the argument is compared without reducing": (
        "return answer_if(does_fit(settle(fuel, c), settle(fuel, a)), put_in(b, m))", "return answer_if(does_fit(c, a), put_in(b, m))",
    ),
    "the domain of a function need not be a type": (
        "return lam_kind(a, level_in(fuel, type_of(fuel, ctx, a)), type_of(fuel, Cons(a, ctx), b))",
        "return lam_kind(a, Just(0), type_of(fuel, Cons(a, ctx), b))",
    ),
    "a product lives in the universe of its domain": ("return Just(Sort(larger(i, j)))", "return Just(Sort(i))"),
    "the first case of a recursion is not checked": (
        "return answer_if(band(zero, band(step, number)), App(p, n))", "return answer_if(band(step, number), App(p, n))",
    ),
    "a variable has the type as it was written": ("        case (Cons(b, _), 0):\n            return Just(shift(b))", "        case (Cons(b, _), 0):\n            return Just(b)"),
    "two variables are the same term": ("        case (Var(x), Var(y)):\n            return nat_same(x, y)", "        case (Var(x), Var(y)):\n            return True"),
}


@pytest.mark.parametrize("name", MUTANTS)
def test_a_checker_that_answers_otherwise_is_refused(name):
    old, new = MUTANTS[name]
    text = Path(rules_quick.__file__).read_text("utf-8")
    assert text.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<mutant>", "mutant", text.replace(old, new))


# -- the two checkers as the programs they are -------------------------------

FUEL = 6


class Both:
    """One context, for the proved checker and for the quick one."""

    def __init__(self, *types):
        self.model, self.valid = Nil(), Empty_()
        for type_ in types:
            found = rules_check.as_universe(FUEL, self.model, type_, rules_check.infer(FUEL, self.model, type_, self.valid))
            self.valid = More(found.value.witness, self.valid, found.value.proof)
            self.model = Cons(type_, self.model)

    def compare(self, term):
        """Whether both accept ``term``; the test fails where they disagree."""
        proved = rules_check.infer(FUEL, self.model, term, self.valid)
        quick = rules_quick.type_of(FUEL, self.model, term)
        assert quick == rules_quick.kind(proved), f"{term}: the proved checker says {proved}, the quick one {quick}"
        return isinstance(quick, Just)


@pytest.mark.parametrize("name", CONTEXTS)
def test_the_answers_are_those_of_the_proved_checker(name):
    both, known, chance = Both(*CONTEXTS[name]), {}, random.Random(11)
    leaves = [V(index) for index in range(4)] + [S(0), S(1)]
    terms = [term for size in (1, 3) for term in terms_of_size(size, leaves, known)] + chance.sample(terms_of_size(5, leaves, known), 600)
    accepted = sum(both.compare(term) for term in terms)
    assert accepted > 12 and len(terms) - accepted > 400


@pytest.mark.parametrize("name", NUMBER_CONTEXTS)
def test_the_answers_are_those_of_the_proved_checker_on_numbers(name):
    both, known = Both(*NUMBER_CONTEXTS[name]), {}
    leaves = [V(index) for index in range(4)] + [S(0), N(), Z()]
    accepted = sum(both.compare(term) for size in (1, 2, 3, 4) for term in terms_with_numbers(size, leaves, known))
    assert accepted > 20


@pytest.mark.parametrize("name", RECURSION_CONTEXTS)
def test_the_answers_are_those_of_the_proved_checker_on_recursion(name):
    both, chance = Both(*RECURSION_CONTEXTS[name]), random.Random(13)
    recursions = chance.sample([R(*parts) for parts in product(MOTIVES, FIRST_CASES, STEPS, NUMBERS)], 400)
    accepted = sum(both.compare(term) for term in recursions)
    assert accepted > 3 and len(recursions) - accepted > 300


# -- arithmetic by induction, in the proved core -----------------------------
# Terms with names: a builder takes the number of binders around it.


def var(level):
    return lambda depth: V(depth - level - 1)


def lam(domain, body):
    return lambda depth: L(domain(depth), body(var(depth))(depth + 1))


def pi(domain, body):
    return lambda depth: P(domain(depth), body(var(depth))(depth + 1))


def app(fn, *args):
    def build(depth):
        term = fn(depth)
        for arg in args:
            term = A(term, arg(depth))
        return term
    return build


def rec(motive, first, step, number):
    return lambda depth: R(motive(depth), first(depth), step(depth), number(depth))


def succ(term):
    return lambda depth: Su(term(depth))


def sort(level):
    return lambda depth: S(level)


def num(depth):
    return N()


def zero(depth):
    return Z()


def lams(count, body, *sofar):
    """``count`` numbers, then ``body`` of them."""
    return body(*sofar) if count == 0 else lam(num, lambda x: lams(count - 1, body, *sofar, x))


def pis(count, body, *sofar):
    return body(*sofar) if count == 0 else pi(num, lambda x: pis(count - 1, body, *sofar, x))


# m + n by recursion over n
add = lams(2, lambda m, n: rec(lam(num, lambda _: num), m, lams(2, lambda _, h: succ(h)), n))


def plus(a, b):
    return app(add, a, b)


def same(a, b):
    """Every property of ``a`` is one of ``b``."""
    return pi(pi(num, lambda _: sort(0)), lambda p: pi(app(p, a), lambda _: app(p, b)))


def refl(a):
    return lam(pi(num, lambda _: sort(0)), lambda p: lam(app(p, a), lambda h: h))


def by_induction(claim, first, step, number):
    """``claim(number)``, from ``first : claim(0)`` and ``step(k, ih) : claim(suc k)``."""
    return rec(lam(num, claim), first, lam(num, lambda k: lam(claim(k), lambda ih: step(k, ih))), number)


cong_suc = lams(2, lambda a, b: lam(same(a, b), lambda e: lam(pi(num, lambda _: sort(0)), lambda p: lam(
    app(p, succ(a)), lambda h: app(e, lam(num, lambda x: app(p, succ(x))), h)
))))
trans = lams(3, lambda a, b, c: lam(same(a, b), lambda e: lam(same(b, c), lambda f: lam(pi(num, lambda _: sort(0)), lambda p: lam(
    app(p, a), lambda h: app(f, p, app(e, p, h))
)))))
zero_add = lams(1, lambda n: by_induction(
    lambda x: same(plus(zero, x), x), refl(zero), lambda k, ih: app(cong_suc, plus(zero, k), k, ih), n
))
add_zero = lams(1, lambda n: by_induction(
    lambda x: same(x, plus(zero, x)), refl(zero), lambda k, ih: app(cong_suc, k, plus(zero, k), ih), n
))
suc_add = lams(2, lambda m, n: by_induction(
    lambda x: same(plus(succ(m), x), succ(plus(m, x))), refl(succ(m)),
    lambda k, ih: app(cong_suc, plus(succ(m), k), succ(plus(m, k)), ih), n,
))
add_suc = lams(2, lambda m, n: by_induction(
    lambda x: same(succ(plus(m, x)), plus(succ(m), x)), refl(succ(m)),
    lambda k, ih: app(cong_suc, succ(plus(m, k)), plus(succ(m), k), ih), n,
))
add_comm = lams(2, lambda m, n: by_induction(
    lambda x: same(plus(m, x), plus(x, m)), app(add_zero, m),
    lambda k, ih: app(
        trans, succ(plus(m, k)), succ(plus(k, m)), plus(succ(k), m), app(cong_suc, plus(m, k), plus(k, m), ih), app(add_suc, k, m)
    ), n,
))
add_assoc = lams(3, lambda a, b, c: by_induction(
    lambda x: same(plus(plus(a, b), x), plus(a, plus(b, x))), refl(plus(a, b)),
    lambda k, ih: app(cong_suc, plus(plus(a, b), k), plus(a, plus(b, k)), ih), c,
))

#: A proof and what it proves.
LEMMAS = {
    "cong_suc": (cong_suc, pis(2, lambda a, b: pi(same(a, b), lambda _: same(succ(a), succ(b))))),
    "zero_add": (zero_add, pis(1, lambda n: same(plus(zero, n), n))),
    "suc_add": (suc_add, pis(2, lambda m, n: same(plus(succ(m), n), succ(plus(m, n))))),
    "add_comm": (add_comm, pis(2, lambda m, n: same(plus(m, n), plus(n, m)))),
    "add_assoc": (add_assoc, pis(3, lambda a, b, c: same(plus(plus(a, b), c), plus(a, plus(b, c))))),
}
#: Rounds of reduction that the five need.
LEMMA_FUEL = 8


def quick_accepts(fuel, proof, statement):
    """Whether the quick checker takes ``proof`` for a proof of ``statement``, the premises of ``checked``."""
    level = rules_quick.level_in(fuel, rules_quick.type_of(fuel, Nil(), statement))
    return isinstance(level, Just) and rules_quick.fits_in(fuel, statement, rules_quick.type_of(fuel, Nil(), proof)) is True


def test_the_lemmas_of_arithmetic_are_accepted_in_seconds():
    start = time.monotonic()
    for name, (proof, statement) in LEMMAS.items():
        assert quick_accepts(LEMMA_FUEL, proof(0), statement(0)), name
    assert time.monotonic() - start < 10


def test_a_lemma_proves_its_own_statement_only():
    proofs = {name: proof(0) for name, (proof, _) in LEMMAS.items()}
    statements = {name: statement(0) for name, (_, statement) in LEMMAS.items()}
    for proved, claimed in product(LEMMAS, LEMMAS):
        assert quick_accepts(LEMMA_FUEL, proofs[proved], statements[claimed]) == (proved == claimed), (proved, claimed)
    wrong = pis(2, lambda m, n: same(plus(m, n), plus(n, succ(m))))(0)
    assert not quick_accepts(LEMMA_FUEL, proofs["add_comm"], wrong)


def test_the_proved_checker_accepts_a_lemma_too():
    """The smallest lemma, through the derivations: the same answer, as ``erased`` says."""
    proof, statement = (part(0) for part in LEMMAS["cong_suc"])
    found = rules_check.infer(LEMMA_FUEL, Nil(), statement, Empty_())
    universe = rules_check.as_universe(LEMMA_FUEL, Nil(), statement, found)
    assert rules_quick.level_of(universe) == rules_quick.level_in(LEMMA_FUEL, rules_quick.type_of(LEMMA_FUEL, Nil(), statement))
    inferred = rules_check.infer(LEMMA_FUEL, Nil(), proof, Empty_())
    assert rules_quick.kind(inferred) == rules_quick.type_of(LEMMA_FUEL, Nil(), proof)
    typed = rules_check.has_type(LEMMA_FUEL, Nil(), proof, statement, universe.value.witness, universe.value.proof, inferred)
    assert isinstance(typed, Just) and quick_accepts(LEMMA_FUEL, proof, statement)


def member(count):
    """A function of ``count`` numbers, applied to that many: its type is computed by a recursion."""
    body = V(0)
    for _ in range(count):
        body = A(body, Z())
    return L(A(ARROWS, numeral(count)), body)


def test_a_deeper_application_costs_a_little_more():
    """The proved checker takes 0.4, 2.4, 9.8 and 27 seconds for one to four levels through its derivations."""
    times = {}
    for count in (16, 32, 64):
        start = time.monotonic()
        found = rules_quick.type_of(count + 4, Nil(), member(count))
        times[count] = time.monotonic() - start
        assert found == Just(P(A(ARROWS, numeral(count)), N()))
    assert times[64] < 10
    # Thirty-two more levels: less than a factor of 1.5 for each.
    assert times[64] < max(times[32], 0.001) * 1.5 ** 32


def test_what_is_not_a_member_is_refused_at_depth():
    body = V(0)
    for _ in range(9):
        body = A(body, Z())
    assert rules_quick.type_of(12, Nil(), L(A(ARROWS, numeral(8)), body)) == Nothing()
