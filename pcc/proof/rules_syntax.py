"""Decidable syntactic identity for the core term language."""
from __future__ import annotations
from pcc.proof.prelude import Dec, Eq, No, Refl, Yes, cong
from pcc.proof.rules_terms import App, Lam, Num, Prod, Rec, Sort, Succ, Term, Var, Zero, same_app, same_lam, same_prod, same_rec
from pcc.proof.runtime import Nat
from pcc.proof.terminate import same_number


# -- whether two terms are the same ------------------------------------------


def kind(t: Term) -> Nat:
    match t:
        case Var(_):
            return 0
        case Sort(_):
            return 1
        case Prod(_, _):
            return 2
        case Lam(_, _):
            return 3
        case App(_, _):
            return 4
        case Num():
            return 5
        case Zero():
            return 6
        case Succ(_):
            return 7
        case Rec(_, _, _, _):
            return 8


def in_var(x: Nat, y: Nat, e: Eq[Var(x), Var(y)]) -> Eq[x, y]:
    match e:
        case Refl():
            return Refl()


def in_sort(x: Nat, y: Nat, e: Eq[Sort(x), Sort(y)]) -> Eq[x, y]:
    match e:
        case Refl():
            return Refl()


def prod_left(a: Term, b: Term, c: Term, d: Term, e: Eq[Prod(a, b), Prod(c, d)]) -> Eq[a, c]:
    match e:
        case Refl():
            return Refl()


def prod_right(a: Term, b: Term, c: Term, d: Term, e: Eq[Prod(a, b), Prod(c, d)]) -> Eq[b, d]:
    match e:
        case Refl():
            return Refl()


def lam_left(a: Term, b: Term, c: Term, d: Term, e: Eq[Lam(a, b), Lam(c, d)]) -> Eq[a, c]:
    match e:
        case Refl():
            return Refl()


def lam_right(a: Term, b: Term, c: Term, d: Term, e: Eq[Lam(a, b), Lam(c, d)]) -> Eq[b, d]:
    match e:
        case Refl():
            return Refl()


def app_left(a: Term, b: Term, c: Term, d: Term, e: Eq[App(a, b), App(c, d)]) -> Eq[a, c]:
    match e:
        case Refl():
            return Refl()


def app_right(a: Term, b: Term, c: Term, d: Term, e: Eq[App(a, b), App(c, d)]) -> Eq[b, d]:
    match e:
        case Refl():
            return Refl()


def in_succ(a: Term, b: Term, e: Eq[Succ(a), Succ(b)]) -> Eq[a, b]:
    match e:
        case Refl():
            return Refl()


def rec_first(a: Term, b: Term, c: Term, d: Term, a1: Term, b1: Term, c1: Term, d1: Term, e: Eq[Rec(a, b, c, d), Rec(a1, b1, c1, d1)]) -> Eq[a, a1]:
    match e:
        case Refl():
            return Refl()


def rec_second(a: Term, b: Term, c: Term, d: Term, a1: Term, b1: Term, c1: Term, d1: Term, e: Eq[Rec(a, b, c, d), Rec(a1, b1, c1, d1)]) -> Eq[b, b1]:
    match e:
        case Refl():
            return Refl()


def rec_third(a: Term, b: Term, c: Term, d: Term, a1: Term, b1: Term, c1: Term, d1: Term, e: Eq[Rec(a, b, c, d), Rec(a1, b1, c1, d1)]) -> Eq[c, c1]:
    match e:
        case Refl():
            return Refl()


def rec_fourth(a: Term, b: Term, c: Term, d: Term, a1: Term, b1: Term, c1: Term, d1: Term, e: Eq[Rec(a, b, c, d), Rec(a1, b1, c1, d1)]) -> Eq[d, d1]:
    match e:
        case Refl():
            return Refl()


def same_term(t: Term, u: Term) -> Dec[Eq[t, u]]:
    """Whether two terms are written alike."""
    match same_number(kind(t), kind(u)):
        case Yes(e):
            return same_kind(t, u, e)
        case No(apart):
            return No(lambda e: apart(cong(kind, e)))


def same_kind(t: Term, u: Term, same: Eq[kind(t), kind(u)]) -> Dec[Eq[t, u]]:
    match t, u, same:
        case (Var(x), Var(y), Refl()):
            match same_number(x, y):
                case Yes(e):
                    return Yes(cong(Var, e))
                case No(apart):
                    return No(lambda e: apart(in_var(x, y, e)))
        case (Sort(x), Sort(y), Refl()):
            match same_number(x, y):
                case Yes(e):
                    return Yes(cong(Sort, e))
                case No(apart):
                    return No(lambda e: apart(in_sort(x, y, e)))
        case (Prod(a, b), Prod(c, d), Refl()):
            match same_term(a, c), same_term(b, d):
                case (Yes(p), Yes(q)):
                    return Yes(same_prod(p, q))
                case (No(apart), _):
                    return No(lambda e: apart(prod_left(a, b, c, d, e)))
                case (_, No(apart)):
                    return No(lambda e: apart(prod_right(a, b, c, d, e)))
        case (Lam(a, b), Lam(c, d), Refl()):
            match same_term(a, c), same_term(b, d):
                case (Yes(p), Yes(q)):
                    return Yes(same_lam(p, q))
                case (No(apart), _):
                    return No(lambda e: apart(lam_left(a, b, c, d, e)))
                case (_, No(apart)):
                    return No(lambda e: apart(lam_right(a, b, c, d, e)))
        case (App(a, b), App(c, d), Refl()):
            match same_term(a, c), same_term(b, d):
                case (Yes(p), Yes(q)):
                    return Yes(same_app(p, q))
                case (No(apart), _):
                    return No(lambda e: apart(app_left(a, b, c, d, e)))
                case (_, No(apart)):
                    return No(lambda e: apart(app_right(a, b, c, d, e)))
        case (Num(), Num(), Refl()):
            return Yes(Refl())
        case (Zero(), Zero(), Refl()):
            return Yes(Refl())
        case (Succ(a), Succ(b), Refl()):
            match same_term(a, b):
                case Yes(e):
                    return Yes(cong(Succ, e))
                case No(apart):
                    return No(lambda e: apart(in_succ(a, b, e)))
        case (Rec(a, b, c, d), Rec(a1, b1, c1, d1), Refl()):
            match same_term(a, a1), same_term(b, b1), same_term(c, c1), same_term(d, d1):
                case (Yes(p), Yes(q), Yes(r), Yes(s)):
                    return Yes(same_rec(p, q, r, s))
                case (No(apart), _, _, _):
                    return No(lambda e: apart(rec_first(a, b, c, d, a1, b1, c1, d1, e)))
                case (_, No(apart), _, _):
                    return No(lambda e: apart(rec_second(a, b, c, d, a1, b1, c1, d1, e)))
                case (_, _, No(apart), _):
                    return No(lambda e: apart(rec_third(a, b, c, d, a1, b1, c1, d1, e)))
                case (_, _, _, No(apart)):
                    return No(lambda e: apart(rec_fourth(a, b, c, d, a1, b1, c1, d1, e)))
