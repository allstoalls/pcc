"""The variable boundary between the evaluator and the de Bruijn core.

A signature name is identified by its slot in the current injective
name table. Local levels count from the outside. Both addresses stay
fixed when the machine enters a closure at a fresh neutral.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import add_comm, lt_false_le, lt_suc_le, monus_back, nat_eq_refl, nat_eq_true, suc_add
from pcc.proof.prelude import (
    Empty, Eq, Inl, Inr, Just, No, Nothing, Refl, Yes, absurd, bnot, cong, monus, subst as transport, sym, trans,
)
from pcc.proof.rules_check import same_term as see
from pcc.proof.rules_consistent import give, give_body
from pcc.proof.rules_normal import Normal
from pcc.proof.rules_observe import truth
from pcc.proof.rules_reduction import Pars
from pcc.proof.rules_spine import unique
from pcc.proof.rules_quick import bands, term_same, term_same_is
from pcc.proof.rules_quick_complete import same_nat_self, same_term_self
from pcc.proof.rules_record_occurrence import mask, occurrence
from pcc.proof.rules_syntax import same_term
from pcc.proof.rules_terms import App, Lam, Prod, Rec, Subst, Succ, Term, Var, exts, put_in, shift, subst, subst_cong
from pcc.proof.runtime import Bool, Data, Fn, Nat, impossible, suc
from pcc.proof.terminate import same_number


class Address(Data):
    pass


@dataclass(frozen=True)
class Local(Address):
    level: Nat


@dataclass(frozen=True)
class Named(Address):
    slot: Nat


def place(d: Nat, x: Nat, local: Bool) -> Address:
    match local:
        case True:
            return Local(monus(d, suc(x)))
        case False:
            return Named(monus(x, d))


def address(d: Nat, x: Nat) -> Address:
    return place(d, x, x < d)


def quote(d: Nat, a: Address) -> Nat:
    match a:
        case Local(l):
            return monus(d, suc(l))
        case Named(n):
            return n + d


def cancel(n: Nat, m: Nat) -> Eq[monus(n + m, m), n]:
    match m:
        case 0:
            return Refl()
        case _:
            return cancel(n, m - 1)


def roundtrip(d: Nat, x: Nat) -> Eq[quote(d, address(d, x)), x]:
    match truth(x < d):
        case Inl(lt):
            k = monus(d, suc(x))
            e = trans(monus_back(d, suc(x), lt_suc_le(x, d, lt)), trans(add_comm(k, suc(x)), suc_add(x, k)))
            return trans(cong(lambda b: quote(d, place(d, x, b)), lt),
                         trans(cong(lambda n: monus(n, suc(k)), e), cancel(x, suc(k))))
        case Inr(ge):
            return trans(cong(lambda b: quote(d, place(d, x, b)), ge), sym(monus_back(x, d, lt_false_le(x, d, ge))))


def shifted(d: Nat, x: Nat, b: Bool) -> Eq[place(suc(d), suc(x), b), place(d, x, b)]:
    match b:
        case True:
            return Refl()
        case False:
            return Refl()


def fixed(d: Nat, x: Nat) -> Eq[address(suc(d), suc(x)), address(d, x)]:
    return shifted(d, x, x < d)


def fresh(d: Nat) -> Eq[address(suc(d), 0), Local(d)]:
    return Refl()


def compare(a: Address, b: Address) -> Bool:
    match a, b:
        case (Local(i), Local(j)):
            return i == j
        case (Named(i), Named(j)):
            return i == j
        case _:
            return False


def reflexive(a: Address) -> Eq[compare(a, a), True]:
    match a:
        case Local(i):
            return nat_eq_refl(i)
        case Named(i):
            return nat_eq_refl(i)


def equal(a: Address, b: Address, e: Eq[compare(a, b), True]) -> Eq[a, b]:
    match a, b:
        case (Local(i), Local(j)):
            return cong(Local, nat_eq_true(i, j, e))
        case (Named(i), Named(j)):
            return cong(Named, nat_eq_true(i, j, e))
        case _:
            return impossible(e)


def same_slot(d: Nat, x: Nat, y: Nat, e: Eq[compare(address(d, x), address(d, y)), True]) -> Eq[x, y]:
    return trans(sym(roundtrip(d, x)), trans(
        cong(lambda a: quote(d, a), equal(address(d, x), address(d, y), e)), roundtrip(d, y),
    ))


def variable(d: Nat, x: Nat, i: Nat) -> Eq[bnot(compare(address(d, x), address(d, i))), term_same(mask(i, x), Var(x))]:
    match same_number(x, i):
        case Yes(e):
            return cong(bnot, trans(cong(lambda y: compare(address(d, x), address(d, y)), sym(e)), reflexive(address(d, x))))
        case No(apart):
            match truth(compare(address(d, x), address(d, i))):
                case Inl(h):
                    return absurd(apart(same_slot(d, x, i, h)))
                case Inr(no):
                    return trans(cong(bnot, no), sym(same_nat_self(x)))


def next_mask(i: Nat, x: Nat) -> Eq[mask(suc(i), x), exts(lambda j: mask(i, j), x)]:
    match x:
        case 0:
            return Refl()
        case _:
            match same_number(x - 1, i):
                case Yes(_):
                    return Refl()
                case No(_):
                    return Refl()


def clear(d: Nat, a: Address, t: Term) -> Bool:
    match t:
        case Var(x):
            return not compare(address(d, x), a)
        case Prod(b, c):
            return clear(d, a, b) and clear(suc(d), a, c)
        case Lam(b, c):
            return clear(d, a, b) and clear(suc(d), a, c)
        case App(f, x):
            return clear(d, a, f) and clear(d, a, x)
        case Succ(n):
            return clear(d, a, n)
        case Rec(p, z, s, n):
            return clear(d, a, p) and (clear(d, a, z) and (clear(d, a, s) and clear(d, a, n)))
        case _:
            return True


def body(d: Nat, i: Nat, t: Term, h: Eq[
    clear(suc(d), address(suc(d), suc(i)), t), term_same(subst(lambda j: mask(suc(i), j), t), t)
]) -> Eq[clear(suc(d), address(d, i), t), term_same(subst(lambda x: exts(lambda j: mask(i, j), x), t), t)]:
    return trans(cong(lambda key: clear(suc(d), key, t), sym(fixed(d, i))), trans(h, cong(
        lambda u: term_same(u, t), subst_cong(lambda x: mask(suc(i), x), lambda x: exts(lambda j: mask(i, j), x),
                                            lambda x: next_mask(i, x), t)
    )))


def scan(d: Nat, i: Nat, t: Term) -> Eq[clear(d, address(d, i), t), term_same(subst(lambda x: mask(i, x), t), t)]:
    match t:
        case Var(x):
            return variable(d, x, i)
        case Prod(a, b):
            return bands(scan(d, i, a), body(d, i, b, scan(suc(d), suc(i), b)))
        case Lam(a, b):
            return bands(scan(d, i, a), body(d, i, b, scan(suc(d), suc(i), b)))
        case App(f, x):
            return bands(scan(d, i, f), scan(d, i, x))
        case Succ(n):
            return scan(d, i, n)
        case Rec(p, z, s, n):
            return bands(scan(d, i, p), bands(scan(d, i, z), bands(scan(d, i, s), scan(d, i, n))))
        case _:
            return sym(same_term_self(t))


def apart(t: Term, u: Term, no: Fn[Eq[t, u], Empty]) -> Eq[term_same(t, u), False]:
    match term_same_is(t, u), see(t, u):
        case (e, Nothing()):
            return sym(e)
        case (_, Just(eq)):
            return absurd(no(eq))


def survived(t: Term, u: Term, e: Eq[t, u]) -> Eq[term_same(t, u), True]:
    match e:
        case Refl():
            return same_term_self(t)


def mentions(d: Nat, i: Nat, t: Term) -> Eq[bnot(clear(d, address(d, i), t)), occurrence(i, Just(t))]:
    u = subst(lambda x: mask(i, x), t)
    match same_term(u, t):
        case Yes(e):
            return cong(bnot, trans(scan(d, i, t), survived(u, t, e)))
        case No(no):
            return cong(bnot, trans(scan(d, i, t), apart(u, t, no)))


# An environment is read from the end when converting it to a substitution.
# The evaluator extends it by appending the argument to the saved prefix.


def closure(s: Subst, t: Term, a: Term) -> Term:
    return subst(lambda j: give(s, a, j), t)


def new_slot(s: Subst, x: Nat) -> Eq[give(lambda i: shift(s(i)), Var(0), x), exts(s, x)]:
    match x:
        case 0:
            return Refl()
        case _:
            return Refl()


def enter(s: Subst, t: Term) -> Eq[closure(lambda i: shift(s(i)), t, Var(0)), subst(lambda j: exts(s, j), t)]:
    return subst_cong(lambda j: give(lambda i: shift(s(i)), Var(0), j), lambda j: exts(s, j), lambda j: new_slot(s, j), t)


def read_body(
    s: Subst, t: Term, a: Term, v: Term, k: Term, run: Pars[closure(s, t, a), v], nv: Normal[v],
    path: Pars[put_in(subst(lambda j: exts(s, j), t), a), k], nk: Normal[k],
) -> Eq[v, k]:
    moved = transport(lambda b: Pars[b, k], give_body(s, a, t), path)
    return unique(closure(s, t, a), k, v, moved, nk, run, nv)
