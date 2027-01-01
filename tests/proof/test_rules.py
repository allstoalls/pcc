"""The kernel's core rules, proved in the system itself, against the kernel that runs."""

from __future__ import annotations

import random
from itertools import product
from pathlib import Path

import pytest

from pcc.proof import machine, rules_check, rules_terms
from pcc.proof import terms as core
from pcc.proof.kernel import Context, Kernel, KernelError
from pcc.proof.prelude import Cons, Just, Nil
from pcc.proof.rules_typing import Empty_, More
from pcc.proof.session import CheckError, Session

#: The theorems as they are to be read. Each states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.prelude import And, Both, Cons, Empty, Eq, Exists, List, Nil, Pair, Refl
from pcc.proof.rules_check import IsLeast, least_type, rec_type, zero_type
from pcc.proof.rules_falsity import finished, no_finished_proof
from pcc.proof.rules_erasure import Ext
from pcc.proof.rules_eta_lift import reaches_num
from pcc.proof.rules_fits import Fits, Small, above_num, prod_fits, sort_fits, sort_fits_no_prod
from pcc.proof.rules_reduction import Alike, Pars, confluence, prod_alike, rec_at_succ, rec_at_zero, sort_is_no_prod
from pcc.proof.rules_terms import App, Num, Prod, Rec, Sort, Succ, Term, Var, Zero, put_in, shift, step_type
from pcc.proof.rules_typing import RecPart, Typed, Valid, rec_parts, type_sort, typed_pars, typed_put_in
from pcc.proof.runtime import Bool, Nat, Pi, Fn


def joined[u: Term, v: Term](t: Term, r: Pars[t, u], s: Pars[t, v]) -> Exists[Term, lambda k: And[Pars[u, k], Pars[v, k]]]:
    return confluence(t, r, s)


def parts(a: Term, b: Term, c: Term, d: Term, e: Alike[Prod(a, b), Prod(c, d)]) -> And[Alike[a, c], Alike[b, d]]:
    return prod_alike(a, b, c, d, e)


def apart(n: Nat, a: Term, b: Term, e: Alike[Sort(n), Prod(a, b)]) -> Empty:
    return sort_is_no_prod(n, a, b, e)


def replaced(ctx: List[Term], b: Term, t: Term, a: Term, m: Term, d: Typed[Cons(b, ctx), t, a], dm: Typed[ctx, m, b]) -> Typed[
    ctx, put_in(t, m), put_in(a, m)
]:
    return typed_put_in(ctx, b, t, a, m, d, dm)


def kept[u: Term](ctx: List[Term], t: Term, c: Term, valid: Valid[ctx], d: Typed[ctx, t, c], r: Pars[t, u]) -> Typed[ctx, u, c]:
    return typed_pars(ctx, t, c, valid, d, r)


def in_a_universe(ctx: List[Term], t: Term, c: Term, valid: Valid[ctx], d: Typed[ctx, t, c]) -> Exists[Nat, lambda n: Typed[ctx, c, Sort(n)]]:
    return type_sort(ctx, t, c, valid, d)


def universes_only_grow(n: Nat, m: Nat, e: Fits[Sort(n), Sort(m)]) -> Small[n, m]:
    return sort_fits(n, m, e)


def domains_stay(a: Term, b: Term, c: Term, d: Term, e: Fits[Prod(a, b), Prod(c, d)]) -> And[Ext[a, c], Fits[b, d]]:
    return prod_fits(a, b, c, d, e)


def no_universe_is_a_function_type(n: Nat, a: Term, b: Term, e: Fits[Sort(n), Prod(a, b)]) -> Empty:
    return sort_fits_no_prod(n, a, b, e)


def least(ctx: List[Term], t: Term, c: Term, valid: Valid[ctx], d: Typed[ctx, t, c]) -> Exists[Term, lambda p: And[
    Typed[ctx, t, p], Pi[Term, lambda k: Fn[Typed[ctx, t, k], Fits[p, k]]]
]]:
    match least_type(ctx, t, c, valid, d):
        case IsLeast(p, dp, fits):
            return Pair(p, Both(dp, fits))


def no_proof_of_falsity(t: Term, d: Typed[Nil(), t, Prod(Sort(0), Var(0))], done: Eq[finished(t), True]) -> Empty:
    return no_finished_proof(t, d, done)


def only_equivalent(c: Term, e: Fits[Num(), c]) -> Ext[c, Num()]:
    return above_num(c, e)


def numbers_fit_numbers_only(ctx: List[Term], valid: Valid[ctx], c: Term, i: Nat, dc: Typed[ctx, c, Sort(i)], e: Fits[Num(), c]) -> Pars[c, Num()]:
    return reaches_num(ctx, valid, c, i, dc, above_num(c, e))


def zero_is_a_number_only(ctx: List[Term], valid: Valid[ctx], c: Term, d: Typed[ctx, Zero(), c]) -> Pars[c, Num()]:
    match type_sort(ctx, Zero(), c, valid, d):
        case Pair(i, dc):
            return numbers_fit_numbers_only(ctx, valid, c, i, dc, zero_type(ctx, c, d))


def a_recursion_starts(p: Term, z: Term, s: Term, t: Term, e: Alike[t, Zero()]) -> Alike[Rec(p, z, s, t), z]:
    return rec_at_zero(p, z, s, t, e)


def a_recursion_goes_on(p: Term, z: Term, s: Term, t: Term, m: Term, e: Alike[t, Succ(m)]) -> Alike[
    Rec(p, z, s, t), App(App(s, m), Rec(p, z, s, m))
]:
    return rec_at_succ(p, z, s, t, m, e)


def the_step_of_a_recursion(p: Term) -> Eq[step_type(p), Prod(Num(), Prod(App(shift(p), Var(0)), App(shift(shift(p)), Succ(Var(1)))))]:
    return Refl()


def the_parts_of_a_recursion(ctx: List[Term], p: Term, z: Term, s: Term, n: Term, c: Term, d: Typed[ctx, Rec(p, z, s, n), c]) -> Exists[
    Nat, lambda level: And[Typed[ctx, p, Prod(Num(), Sort(level))], And[Typed[ctx, z, App(p, Zero())], And[
        Typed[ctx, s, step_type(p)], Typed[ctx, n, Num()]
    ]]]
]:
    match rec_parts(ctx, p, z, s, n, c, d):
        case RecPart(level, dp, dz, ds, dn):
            return Pair(level, Both(dp, Both(dz, Both(ds, dn))))


def a_recursion_has_the_type_for_its_number(ctx: List[Term], p: Term, z: Term, s: Term, n: Term, c: Term, d: Typed[ctx, Rec(p, z, s, n), c]) -> Fits[
    App(p, n), c
]:
    return rec_type(ctx, p, z, s, n, c, d)
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


#: name -> (module, old text, new text): rules that are wrong, and proofs that then must fail.
MUTANTS = {
    "a universe is a member of itself": (
        "rules_typing", "Typed[ctx, Sort(n), Sort(suc(n))]", "Typed[ctx, Sort(n), Sort(n)]",
    ),
    "an argument may have any type": (
        "rules_typing", "    arg: Typed[ctx, a, domain]\n    is_: Eq[c, put_in(codomain, a)]",
        "    arg: Typed[ctx, a, codomain]\n    is_: Eq[c, put_in(codomain, a)]",
    ),
    "a result type keeps its variable": (
        "rules_typing", "    is_: Eq[c, put_in(codomain, a)]", "    is_: Eq[c, codomain]",
    ),
    "a type under a binder is not shifted": (
        "rules_typing", "    is_: Eq[a, shift(b)]", "    is_: Eq[a, b]",
    ),
    "a function type stays in its codomain's universe": (
        "rules_typing", "    is_: Eq[c, Sort(larger(i, j))]", "    is_: Eq[c, Sort(j)]",
    ),
    "a universe holds the members of larger ones": (
        "rules_fits", "    small: Small[n, m]\n\n", "    small: Small[m, n]\n\n",
    ),
    "a function takes the members of a larger universe": (
        "rules_fits", "    domain: Ext[p, p1]\n    result: Fits[q, q1]", "    domain: Fits[p, p1]\n    result: Fits[q, q1]",
    ),
    "a contraction forgets the argument": (
        "rules_reduction", "(Par[App(Lam(d, b), a), put_in(b1, a1)])", "(Par[App(Lam(d, b), a), b1])",
    ),
    "a substitution under a binder is not shifted": (
        "rules_terms", "            return rename(suc, sigma(x - 1))", "            return sigma(x - 1)",
    ),
    "the type of numbers is a number": (
        "rules_typing", "class OfNum[ctx: List[Term]](Typed[ctx, Num(), Sort(0)]):", "class OfNum[ctx: List[Term]](Typed[ctx, Num(), Num()]):",
    ),
    "the successor of a type is a number": (
        "rules_typing", "    before: Typed[ctx, t, Num()]", "    before: Typed[ctx, t, Sort(0)]",
    ),
    "a successor reduces to what it follows": (
        "rules_reduction", "class ParSucc[t: Term, t1: Term](Par[Succ(t), Succ(t1)]):", "class ParSucc[t: Term, t1: Term](Par[Succ(t), t1]):",
    ),
    "a recursion over zero is its step": (
        "rules_reduction", "](Par[Rec(p, z, s, Zero()), z1]):\n    zero: Par[z, z1]", "](Par[Rec(p, z, s, Zero()), z1]):\n    zero: Par[s, z1]",
    ),
    "a recursion over a successor starts from the first case": (
        "rules_reduction", "    Par[Rec(p, z, s, Succ(n)), App(App(s1, n1), Rec(p1, z1, s1, n1))]\n",
        "    Par[Rec(p, z, s, Succ(n)), App(App(s1, n1), z1)]\n",
    ),
    "the step of a recursion gives a result for the same number": (
        "rules_terms", "    return Prod(App(shift(p), Var(0)), App(shift(shift(p)), Succ(Var(1))))",
        "    return Prod(App(shift(p), Var(0)), App(shift(shift(p)), Var(1)))",
    ),
    "a recursion has the type for zero": (
        "rules_typing", "    is_: Eq[c, App(p, n)]", "    is_: Eq[c, App(p, Zero())]",
    ),
    "the first case of a recursion is any number": (
        "rules_typing", "    zero: Typed[ctx, z, App(motive, Zero())]", "    zero: Typed[ctx, z, Num()]",
    ),
}


@pytest.mark.parametrize("name", MUTANTS)
def test_a_wrong_rule_is_refused(name):
    module, old, new = MUTANTS[name]
    session = Session()
    session.load("pcc.proof.runtime")
    path = Path(rules_terms.__file__).with_name(f"{module}.py")
    text = path.read_text("utf-8")
    assert text.count(old) == 1
    with pytest.raises(CheckError):
        session._check_source("<mutant>", "mutant", text.replace(old, new))


# -- the kernel that runs ----------------------------------------------------

FUEL = 6
#: Developments enough for the recursions below; a normal term is left as it is.
PLENTY = 64
#: The proved rule lets a motive end in any universe. The kernel's function is declared for one, which holds the smaller ones.
MOTIVE_LEVEL = 4


def to_core(term):
    if isinstance(term, rules_terms.Var):
        return core.Var(term.index)
    if isinstance(term, rules_terms.Sort):
        return core.Sort(term.level)
    if isinstance(term, rules_terms.Prod):
        return core.Pi("x", to_core(term.domain), to_core(term.codomain))
    if isinstance(term, rules_terms.Lam):
        return core.Lam("x", to_core(term.domain), to_core(term.body))
    if isinstance(term, rules_terms.Num):
        return core.Const("Nat")
    if isinstance(term, rules_terms.Zero):
        return core.Const("zero")
    if isinstance(term, rules_terms.Succ):
        return core.App(core.Const("suc"), to_core(term.before))
    if isinstance(term, rules_terms.Rec):
        call = core.Const("rec")
        for part in (term.motive, term.zero, term.step, term.number):
            call = core.App(call, to_core(part))
        return call
    return core.App(to_core(term.fn), to_core(term.arg))


def from_core(term):
    if isinstance(term, core.Var):
        return rules_terms.Var(term.index)
    if isinstance(term, core.Sort):
        return rules_terms.Sort(term.level)
    if isinstance(term, core.Pi):
        return rules_terms.Prod(from_core(term.domain), from_core(term.codomain))
    if isinstance(term, core.Lam):
        return rules_terms.Lam(from_core(term.domain), from_core(term.body))
    if term == core.Const("Nat"):
        return rules_terms.Num()
    if isinstance(term, core.NatLit):
        numeral = rules_terms.Zero()
        for _ in range(term.value):
            numeral = rules_terms.Succ(numeral)
        return numeral
    if term == core.Const("zero"):
        return rules_terms.Zero()
    if term.fn == core.Const("suc"):
        return rules_terms.Succ(from_core(term.arg))
    parts, head = [], term
    while isinstance(head, core.App):
        parts.append(head.arg)
        head = head.fn
    if head == core.Const("rec") and len(parts) == 4:
        return rules_terms.Rec(*map(from_core, reversed(parts)))
    return rules_terms.App(from_core(term.fn), from_core(term.arg))


def kernel_with_numbers():
    """A kernel whose ``Nat`` is what the proved rules call ``Num``, and whose ``rec`` is their recursion."""
    kernel, nat, var, app, pi = Kernel(), core.Const("Nat"), core.Var, core.App, core.Pi
    kernel.add_data("Nat", 0, core.Sort(0), [("zero", nat), ("suc", pi("n", nat, nat))])
    # rec : (P : Nat -> Sort) -> P zero -> ((m : Nat) -> P m -> P (suc m)) -> (n : Nat) -> P n
    step = pi("m", nat, pi("h", app(var(2), var(0)), app(var(3), app(core.Const("suc"), var(1)))))
    type_ = pi("P", pi("n", nat, core.Sort(MOTIVE_LEVEL)), pi("z", app(var(0), core.Const("zero")), pi("s", step, pi("n", nat, app(var(3), var(0))))))
    # rec P z s zero = z;  rec P z s (suc m) = s m (rec P z s m)
    again = app(app(app(app(core.Const("rec"), var(4)), var(3)), var(2)), var(0))
    kernel.add_function("rec", type_, 4, core.Split(3, (("zero", core.Leaf(var(2))), ("suc", core.Leaf(app(app(var(2), var(0)), again))))))
    return kernel


class Pair:
    """One context, for the kernel and for the proved checker."""

    def __init__(self, *types):
        self.kernel = kernel_with_numbers()
        self.ctx, self.model, self.valid = Context(), Nil(), Empty_()
        for type_ in types:
            found = rules_check.as_universe(FUEL, self.model, type_, rules_check.infer(FUEL, self.model, type_, self.valid))
            self.valid = More(found.value.witness, self.valid, found.value.proof)
            value = self.kernel.machine(self.ctx).evaluate(to_core(type_), self.ctx.env())
            self.model, self.ctx = Cons(type_, self.model), self.ctx.extend("x", value)

    def kernel_type(self, term):
        try:
            value = self.kernel.infer(self.ctx, to_core(term))
        except KernelError:
            return None
        return from_core(self.kernel.machine(self.ctx).quote(value, self.ctx.size))

    def proved_type(self, term):
        found = rules_check.infer(FUEL, self.model, term, self.valid)
        return rules_check.settle(FUEL, found.value.witness) if isinstance(found, Just) else None

    def compare(self, term):
        """Whether both accept ``term``; the test fails where they disagree."""
        kernel, proved = self.kernel_type(term), self.proved_type(term)
        assert kernel is None or finished(kernel)
        assert kernel == proved, f"{term}: the kernel says {kernel}, the proved checker {proved}"
        return proved is not None


def finished(term):
    from pcc.proof.rules_falsity import finished as proved

    return proved(term)


V, S, P, L, A = rules_terms.Var, rules_terms.Sort, rules_terms.Prod, rules_terms.Lam, rules_terms.App
N, Z, Su, R = rules_terms.Num, rules_terms.Zero, rules_terms.Succ, rules_terms.Rec


def terms_of_size(size, leaves, known):
    if size not in known:
        known[size] = list(leaves) if size == 1 else [
            make(left, right)
            for first in range(1, size - 1)
            for left, right in product(terms_of_size(first, leaves, known), terms_of_size(size - 1 - first, leaves, known))
            for make in (P, L, A)
        ]
    return known[size]


CONTEXTS = {
    "empty": (),
    # B : Sort 0, f : B -> B, y : B
    "a type, a function and a member": (S(0), P(V(0), V(1)), V(1)),
    # B : Sort 0, F : B -> Sort 0, y : B, z : F y
    "a dependent type": (S(0), P(V(0), S(0)), V(1), A(V(1), V(0))),
}


@pytest.mark.parametrize("name", CONTEXTS)
def test_the_kernel_agrees_on_every_small_term(name):
    pair, known = Pair(*CONTEXTS[name]), {}
    leaves = [V(index) for index in range(4)] + [S(0), S(1)]
    accepted = sum(pair.compare(term) for size in (1, 3, 5) for term in terms_of_size(size, leaves, known))
    assert accepted > 40


@pytest.mark.parametrize("name", CONTEXTS)
def test_the_kernel_agrees_on_larger_terms(name):
    """Terms put together from accepted ones, most of them with redexes."""
    pair, chance = Pair(*CONTEXTS[name]), random.Random(7)
    scope = pair.ctx.size
    pool = [S(0), S(1), *map(V, range(scope))]

    def grow(depth, scope):
        if depth == 0 or chance.random() < 0.2:
            return V(chance.randrange(scope)) if scope and chance.random() < 0.75 else S(0)
        make = chance.choice((P, L, A))
        return make(grow(depth - 1, scope), grow(depth - 1, scope + (make is not A)))

    accepted = redexes = refused = 0
    for _ in range(1500):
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
            if len(str(term)) < 900:
                pool.append(term)
        else:
            refused += 1
    assert accepted > 150 and redexes > 100 and refused > 150


def terms_with_numbers(size, leaves, known):
    """As ``terms_of_size``, with successors."""
    if size not in known:
        known[size] = list(leaves) if size == 1 else [Su(term) for term in terms_with_numbers(size - 1, leaves, known)] + [
            make(left, right)
            for first in range(1, size - 1)
            for left, right in product(terms_with_numbers(first, leaves, known), terms_with_numbers(size - 1 - first, leaves, known))
            for make in (P, L, A)
        ]
    return known[size]


NUMBER_CONTEXTS = {
    "empty": (),
    # n : Num, f : Num -> Num, F : Num -> Sort 0, z : F (succ n)
    "a number, a function on numbers and a type over them": (N(), P(N(), N()), P(N(), S(0)), A(V(0), Su(V(2)))),
}


@pytest.mark.parametrize("name", NUMBER_CONTEXTS)
def test_the_kernel_agrees_on_numbers(name):
    pair, known = Pair(*NUMBER_CONTEXTS[name]), {}
    leaves = [V(index) for index in range(4)] + [S(0), N(), Z()]
    accepted = sum(pair.compare(term) for size in (1, 2, 3, 4) for term in terms_with_numbers(size, leaves, known))
    assert accepted > 20


def test_the_kernel_and_proved_rules_equate_a_function_with_its_expansion():
    """Apply g to q without inserting a cast or rewriting either index."""
    # B : Sort 0, Q : (B -> B) -> Sort 0, f : B -> B, q : Q (x -> f x), g : Q f -> B
    expanded = L(V(2), A(V(1), V(0)))
    pair = Pair(S(0), P(P(V(0), V(1)), S(0)), P(V(1), V(2)), A(V(1), expanded), P(A(V(2), V(1)), V(4)))
    assert pair.proved_type(A(V(0), V(1))) == pair.kernel_type(A(V(0), V(1))) == V(4)


def test_an_identity_index_cannot_replace_an_arbitrary_function():
    identity = L(V(2), V(0))
    pair = Pair(S(0), P(P(V(0), V(1)), S(0)), P(V(1), V(2)), A(V(1), identity), P(A(V(2), V(1)), V(4)))
    assert pair.proved_type(A(V(0), V(1))) is pair.kernel_type(A(V(0), V(1))) is None


def test_the_machine_reduces_as_the_proved_rules():
    """The machine's normal form is the end of the proved reduction."""
    church = [L(P(S(0), S(0)), L(S(0), body)) for body in (V(0), A(V(1), V(0)), A(V(1), A(V(1), V(0))))]
    run = machine.Machine(Kernel().sig)
    for left, right in product(church, repeat=2):
        term = A(A(left, L(S(0), P(V(0), V(1)))), A(A(right, L(S(0), V(0))), S(0)))
        value = run.quote(run.evaluate(to_core(term), ()), 0)
        assert from_core(value) == rules_check.settle(FUEL, term)


def test_the_machine_counts_as_the_proved_rules():
    """A numeral of the kernel is the chain of successors that the proved reduction ends in."""
    run = machine.Machine(kernel_with_numbers().sig)
    add_two = L(N(), Su(Su(V(0))))
    for term, count in ((A(add_two, Z()), 2), (A(add_two, A(add_two, Su(Z()))), 5), (A(L(P(N(), N()), A(V(0), Z())), add_two), 2)):
        value = run.quote(run.evaluate(to_core(term), ()), 0)
        assert value == core.NatLit(count) and from_core(value) == rules_check.settle(FUEL, term)


# -- recursion over a number -------------------------------------------------

#: ``m + k`` by recursion over ``m``, twice a number, and the type of the functions of that many numbers.
ADD = L(N(), L(N(), R(L(N(), N()), V(0), L(N(), L(N(), Su(V(0)))), V(1))))
DOUBLE = L(N(), R(L(N(), N()), Z(), L(N(), L(N(), Su(Su(V(0))))), V(0)))
ARROWS = L(N(), R(L(N(), S(1)), N(), L(N(), L(S(1), P(N(), V(1)))), V(0)))


def numeral(count):
    term = Z()
    for _ in range(count):
        term = Su(term)
    return term


def test_the_kernel_agrees_on_what_a_recursion_is():
    """Functions and types defined by recursion, and recursions whose parts do not fit."""
    pair = Pair()
    typed = (
        (ADD, P(N(), P(N(), N()))),
        (A(A(ADD, numeral(2)), numeral(3)), N()),
        (ARROWS, P(N(), S(1))),
        (A(ARROWS, numeral(2)), S(1)),
        # a member of ``ARROWS 1`` is a function on numbers: its type is found by reducing the recursion
        (L(A(ARROWS, numeral(1)), A(V(0), Z())), P(P(N(), N()), N())),
    )
    for term, type_ in typed:
        assert pair.compare(term) and pair.proved_type(term) == type_, term
    refused = (
        L(A(ARROWS, Z()), A(V(0), Z())),  # a member of ``ARROWS 0`` is a number and is not applied
        R(L(N(), N()), S(0), L(N(), L(N(), Su(V(0)))), Z()),  # the first case is a type
        R(L(N(), N()), Z(), L(N(), Su(V(0))), Z()),  # the step takes no result
        R(L(N(), N()), Z(), L(N(), L(N(), Su(V(0)))), N()),  # recursion over a type
        R(N(), Z(), L(N(), L(N(), Su(V(0)))), Z()),  # the motive is no function
        R(L(S(0), N()), Z(), L(N(), L(N(), Su(V(0)))), Z()),  # the motive is over types
    )
    for term in refused:
        assert not pair.compare(term), term


def test_a_type_may_be_a_recursion_that_waits():
    """Over a variable the recursion does not compute, and the kernel and the proved checker name the same stuck type."""
    pair = Pair(N())
    waiting = R(L(N(), S(1)), N(), L(N(), L(S(1), P(N(), V(1)))), V(0))
    assert pair.compare(L(A(ARROWS, V(0)), V(0)))
    assert pair.proved_type(L(A(ARROWS, V(0)), V(0))) == P(waiting, rules_terms.shift(waiting))
    assert finished(waiting) and not finished(A(ARROWS, V(0)))


RECURSION_CONTEXTS = {
    "empty": (),
    # n : Num, F : Num -> Sort 0, b : F zero, g : (m : Num) -> F m -> F (succ m)
    "a type over numbers with a first case and a step": (N(), P(N(), S(0)), A(V(0), Z()), P(N(), P(A(V(2), V(0)), A(V(3), Su(V(1)))))),
}
#: The parts of a recursion, right and wrong. The variables are those of the second context.
MOTIVES = (L(N(), N()), L(N(), S(0)), L(N(), S(1)), V(2), L(N(), A(V(3), V(0))), N(), L(S(0), N()), Z())
FIRST_CASES = (Z(), Su(Z()), N(), S(0), V(1), V(3))
STEPS = (L(N(), L(N(), Su(V(0)))), L(N(), L(N(), V(1))), L(N(), L(S(0), N())), L(N(), L(S(1), V(0))), V(0), L(N(), L(N(), N())))
NUMBERS = (Z(), Su(Z()), Su(Su(Z())), V(3), N(), S(0))


@pytest.mark.parametrize("name", RECURSION_CONTEXTS)
def test_the_kernel_agrees_on_recursion(name):
    pair = Pair(*RECURSION_CONTEXTS[name])
    accepted = sum(pair.compare(R(*parts)) for parts in product(MOTIVES, FIRST_CASES, STEPS, NUMBERS))
    assert accepted > 15


def test_the_machine_recurses_as_the_proved_rules():
    """A recursion that the machine runs ends in the numeral that the proved reduction ends in."""
    run = machine.Machine(kernel_with_numbers().sig)
    for term, count in ((A(A(ADD, numeral(2)), numeral(3)), 5), (A(DOUBLE, numeral(3)), 6), (A(DOUBLE, A(A(ADD, numeral(1)), numeral(1))), 4)):
        value = run.quote(run.evaluate(to_core(term), ()), 0)
        assert value == core.NatLit(count) and from_core(value) == rules_check.settle(PLENTY, term) == numeral(count)
