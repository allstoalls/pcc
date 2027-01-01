"""Direct recursive fields of one unindexed family, with parameters.

There are p parameter binders and j newer binders (preceding fields and
function arguments). Hence D is at p + j and the newest parameter is
at j. A reference must be convertible to D at exactly those parameters.
Independence means that *any* change to the family's interpretation
leaves the term alone. Here the input field is already in normal form.
"""
from __future__ import annotations

from pcc.proof.prelude import And, Both, Dec, Eq, Inl, Inr, Just, Or, Refl, Tt, absurd
from pcc.proof.rules_erasure import Ext
from pcc.proof.rules_normal import NeApp, NeVar, Neutral, NfNeutral, NfProd, Normal
from pcc.proof.rules_record_decide import positive, proof, yes
from pcc.proof.rules_record_occurrence import Independent, free, occurrence, unmentioned
from pcc.proof.rules_record_scan import contradiction
from pcc.proof.rules_short import same_short, short
from pcc.proof.rules_short_normal import one_short
from pcc.proof.rules_strict import Member, Other, Strict, Through, Unused, View, accepts, complete, sound
from pcc.proof.rules_syntax import same_term
from pcc.proof.rules_terms import App, Prod, Term, Var
from pcc.proof.runtime import Bool, Nat, Type, impossible, suc


def reference(p: Nat, j: Nat) -> Term:
    match p:
        case 0:
            return Var(j)
        case _:
            return App(reference(p - 1, suc(j)), Var(j))


def neutral(p: Nat, j: Nat) -> Neutral[reference(p, j)]:
    match p:
        case 0:
            return NeVar()
        case _:
            return NeApp(neutral(p - 1, suc(j)), NfNeutral(NeVar()))


def head(p: Nat, hit: Bool, same: Bool) -> View:
    match hit, same:
        case (False, _):
            return Unused()
        case (True, False):
            return Other()
        case (True, True):
            return Member(p, 0, p, lambda i: True, lambda i: False)


type Allowed[hit: Bool, same: Bool] = Or[Eq[hit, False], Eq[same, True]]


def allowed(p: Nat, hit: Bool, same: Bool, ok: Strict(head(p, hit, same))) -> Allowed[hit, same]:
    match hit, same:
        case (False, _):
            return Inl(Refl())
        case (True, False):
            return absurd(ok)
        case (True, True):
            return Inr(Refl())


def legal(p: Nat, hit: Bool, same: Bool, h: Allowed[hit, same]) -> Strict(head(p, hit, same)):
    match hit, same:
        case (False, _):
            return Tt()
        case (True, False):
            match h:
                case Inl(bad):
                    return impossible(bad)
                case Inr(bad):
                    return contradiction(bad)
        case (True, True):
            return Both(Both(Refl(), lambda i: lambda lt: Refl()), lambda i: lambda lt: Refl())


def same(p: Nat, j: Nat, t: Term) -> Dec[Eq[short(t), short(reference(p, j))]]:
    return same_term(short(t), short(reference(p, j)))


def atom(p: Nat, j: Nat, t: Term) -> View:
    return head(p, occurrence(p + j, Just(t)), yes(same(p, j, t)))


type Direct[p: Nat, j: Nat, t: Term] = Or[Independent[p + j, t], Ext[t, reference(p, j)]]


def direct(p: Nat, j: Nat, t: Term, h: Strict(atom(p, j, t))) -> Direct[p, j, t]:
    match allowed(p, occurrence(p + j, Just(t)), yes(same(p, j, t)), h):
        case Inl(no):
            return Inl(free(p + j, Just(t), no))
        case Inr(eq):
            return Inr(same_short(t, reference(p, j), proof(same(p, j, t), eq)))


def uniform(p: Nat, j: Nat, t: Term, nf: Normal[t], h: Direct[p, j, t]) -> Strict(atom(p, j, t)):
    match h:
        case Inl(no):
            return legal(p, occurrence(p + j, Just(t)), yes(same(p, j, t)), Inl(unmentioned(p + j, Just(t), no)))
        case Inr(eq):
            key = one_short(t, reference(p, j), nf, NfNeutral(neutral(p, j)), eq)
            return legal(p, occurrence(p + j, Just(t)), yes(same(p, j, t)), Inr(positive(same(p, j, t), key)))


def view(p: Nat, j: Nat, t: Term) -> View:
    match t:
        case Prod(a, b):
            return Through(1, lambda i: occurrence(p + j, Just(a)), view(p, suc(j), b))
        case _:
            return atom(p, j, t)


def Positive(p: Nat, j: Nat, t: Term) -> Type:
    match t:
        case Prod(a, b):
            return And[Independent[p + j, a], Positive(p, suc(j), b)]
        case _:
            return Direct[p, j, t]


def read(p: Nat, j: Nat, t: Term, h: Strict(view(p, j, t))) -> Positive(p, j, t):
    match t:
        case Prod(a, b):
            match h:
                case Both(clear, rest):
                    return Both(free(p + j, Just(a), clear(0)(Refl())), read(p, suc(j), b, rest))
        case _:
            return direct(p, j, t, h)


def write(p: Nat, j: Nat, t: Term, nf: Normal[t], h: Positive(p, j, t)) -> Strict(view(p, j, t)):
    match t:
        case Prod(a, b):
            match nf, h:
                case (NfProd(_, normal), Both(clear, rest)):
                    return Both(lambda i: lambda lt: unmentioned(p + j, Just(a), clear), write(p, suc(j), b, normal, rest))
        case _:
            return uniform(p, j, t, nf, h)


def field(p: Nat, j: Nat, t: Term, h: Eq[accepts(view(p, j, t)), True]) -> Positive(p, j, t):
    return read(p, j, t, sound(view(p, j, t), h))


def accepts_field(p: Nat, j: Nat, t: Term, nf: Normal[t], h: Positive(p, j, t)) -> Eq[accepts(view(p, j, t)), True]:
    return complete(view(p, j, t), write(p, j, t, nf, h))
