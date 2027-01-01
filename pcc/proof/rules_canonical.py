"""What closed terms reduce to, and that falsity has no proof, from normal forms.

A closed typed term has no variable to be stuck on, so its normal form is a
universe, a function type, a function, the type of numbers, zero or a successor.
Which of them is read off its type: a closed term of a function type reduces to
a function, a closed type reduces to a universe, a function type or the type of
numbers, and a closed term of the type of numbers reduces to a numeral. Recursion
over a number does not change this: a recursion is stuck only when its number
is, and a closed number is not.

``rules_falsity`` shows that no closed term without a redex proves falsity, and
leaves open a proof whose reduction never ends. ``rules_normal`` rules that out,
so falsity has no proof at all. ``rules_consistent`` reaches the same end by
reading types as sets of terms; this second way uses only that typed terms halt
and that reduction keeps types.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import Both, Empty, Eq, Nil, Pair, Refl, absurd
from pcc.proof.rules_check import num_type, sort_type, succ_type, zero_type
from pcc.proof.rules_consistent import height
from pcc.proof.rules_falsity import AppPart, IsAt, IsSort, app_parts, finished, no_finished_proof, prod_type, var_place
from pcc.proof.rules_fits import (
    Fits, Small, below_sort, larger, num_fits_no_prod, num_fits_no_sort, prod_fits_no_num, sort_fits_no_num, sort_fits_no_prod,
)
from pcc.proof.rules_normal import (
    Halts, NeApp, NeRec, Neutral, NeVar, NfLam, NfNeutral, NfNum, NfProd, NfSort, NfSucc, NfZero, Normal, Tower, first_part,
    halts_so_high, valid_height,
)
from pcc.proof.rules_reduction import Pars, no_parts, prod_stays
from pcc.proof.rules_terms import App, Lam, Num, Prod, Rec, Sort, Succ, Term, Var, Zero
from pcc.proof.rules_typing import Empty_, LamPart, RecPart, Typed, lam_parts, rec_parts, succ_part, typed_pars
from pcc.proof.runtime import Bool, Data, Fn, Level, Nat, Type, impossible, suc


# -- a normal term has no redex ----------------------------------------------


def both_true(a: Bool, b: Bool, one: Eq[a, True], two: Eq[b, True]) -> Eq[b if a else False, True]:
    match one, two:
        case (Refl(), Refl()):
            return Refl()


def neutral_finished(t: Term, h: Neutral[t]) -> Eq[finished(t), True]:
    match t, h:
        case (Var(_), NeVar()):
            return Refl()
        case (App(Var(_), a), NeApp(_, ha)):
            return normal_finished(a, ha)
        case (App(App(g, b), a), NeApp(hf, ha)):
            return both_true(finished(App(g, b)), finished(a), neutral_finished(App(g, b), hf), normal_finished(a, ha))
        case (App(Sort(_), _), NeApp(hf, _)):
            return impossible(hf)
        case (App(Prod(_, _), _), NeApp(hf, _)):
            return impossible(hf)
        case (App(Lam(_, _), _), NeApp(hf, _)):
            return impossible(hf)
        case (App(Num(), _), NeApp(hf, _)):
            return impossible(hf)
        case (App(Zero(), _), NeApp(hf, _)):
            return impossible(hf)
        case (App(Succ(_), _), NeApp(hf, _)):
            return impossible(hf)
        case (App(Rec(p, z, s, n), a), NeApp(hf, ha)):
            return both_true(finished(Rec(p, z, s, n)), finished(a), neutral_finished(Rec(p, z, s, n), hf), normal_finished(a, ha))
        case (Rec(_, _, _, Zero()), NeRec(_, _, _, hn)):
            return impossible(hn)
        case (Rec(_, _, _, Succ(_)), NeRec(_, _, _, hn)):
            return impossible(hn)
        case (Rec(p, z, s, n), NeRec(hp, hz, hs, hn)):
            return both_true(
                finished(s) if (finished(z) if finished(p) else False) else False, finished(n), both_true(
                    finished(z) if finished(p) else False, finished(s),
                    both_true(finished(p), finished(z), normal_finished(p, hp), normal_finished(z, hz)), normal_finished(s, hs),
                ), neutral_finished(n, hn),
            )


def normal_finished(t: Term, h: Normal[t]) -> Eq[finished(t), True]:
    """The two ways of saying that a term has no redex agree."""
    match t, h:
        case (Var(_), NfNeutral(ne)):
            return neutral_finished(t, ne)
        case (App(_, _), NfNeutral(ne)):
            return neutral_finished(t, ne)
        case (Sort(_), NfNeutral(_)):
            return Refl()
        case (Sort(_), NfSort()):
            return Refl()
        case (Prod(_, _), NfNeutral(ne)):
            return impossible(ne)
        case (Prod(a, b), NfProd(ha, hb)):
            return both_true(finished(a), finished(b), normal_finished(a, ha), normal_finished(b, hb))
        case (Lam(_, _), NfNeutral(ne)):
            return impossible(ne)
        case (Lam(a, b), NfLam(ha, hb)):
            return both_true(finished(a), finished(b), normal_finished(a, ha), normal_finished(b, hb))
        case (Num(), NfNeutral(_)):
            return Refl()
        case (Num(), NfNum()):
            return Refl()
        case (Zero(), NfNeutral(_)):
            return Refl()
        case (Zero(), NfZero()):
            return Refl()
        case (Succ(_), NfNeutral(ne)):
            return impossible(ne)
        case (Succ(k), NfSucc(hk)):
            return normal_finished(k, hk)
        case (Rec(_, _, _, _), NfNeutral(ne)):
            return neutral_finished(t, ne)


# -- falsity has no proof ----------------------------------------------------


def no_proof_that_halts(t: Term, d: Typed[Nil(), t, Prod(Sort(0), Var(0))], h: Halts[t]) -> Empty:
    """A proof of everything would reduce to a finished one, and there is none."""
    match h:
        case Pair(k, Both(run, normal)):
            return no_finished_proof(k, typed_pars(Nil(), t, Prod(Sort(0), Var(0)), Empty_(), d, run), normal_finished(k, normal))


def nothing_proves_falsity[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], t: Term, d: Typed[Nil(), t, Prod(Sort(0), Var(0))],
    small: Small[larger(valid_height(Empty_()), height(Prod(Sort(0), Var(0)), d)), n],
) -> Empty:
    return no_proof_that_halts(t, d, first_part(halts_so_high(n, low, tower, Nil(), t, Prod(Sort(0), Var(0)), Empty_(), d, small)))


# -- a closed term is not stuck ----------------------------------------------


def nowhere(x: Nat, c: Term, d: Typed[Nil(), Var(x), c]) -> Empty:
    match var_place(Nil(), x, c, d):
        case IsAt(_, at):
            return impossible(at)


def closed_not_neutral(t: Term, c: Term, d: Typed[Nil(), t, c], h: Neutral[t]) -> Empty:
    """A neutral term waits for a variable, and a closed term has none."""
    match t, h:
        case (Var(x), NeVar()):
            return nowhere(x, c, d)
        case (App(f, m), NeApp(hf, _)):
            match app_parts(Nil(), f, m, c, d):
                case AppPart(p, q, df):
                    return closed_not_neutral(f, Prod(p, q), df, hf)
        case (Rec(p, z, s, n), NeRec(_, _, _, hn)):
            match rec_parts(Nil(), p, z, s, n, c, d):
                case RecPart(_, _, _, _, dn):
                    return closed_not_neutral(n, Num(), dn, hn)


class Value[t: Term](Data):
    """A universe, a function type, a function, the type of numbers, zero or a successor."""


@dataclass(frozen=True)
class SortValue[n: Nat](Value[Sort(n)]):
    pass


@dataclass(frozen=True)
class ProdValue[a: Term, b: Term](Value[Prod(a, b)]):
    pass


@dataclass(frozen=True)
class LamValue[a: Term, b: Term](Value[Lam(a, b)]):
    pass


@dataclass(frozen=True)
class NumValue(Value[Num()]):
    pass


@dataclass(frozen=True)
class ZeroValue(Value[Zero()]):
    pass


@dataclass(frozen=True)
class SuccValue[t: Term](Value[Succ(t)]):
    pass


def closed_value(k: Term, c: Term, d: Typed[Nil(), k, c], normal: Normal[k]) -> Value[k]:
    """A closed normal term is a value."""
    match k, normal:
        case (Var(_), NfNeutral(ne)):
            return absurd(closed_not_neutral(k, c, d, ne))
        case (App(_, _), NfNeutral(ne)):
            return absurd(closed_not_neutral(k, c, d, ne))
        case (Sort(_), NfNeutral(_)):
            return SortValue()
        case (Sort(_), NfSort()):
            return SortValue()
        case (Prod(_, _), NfNeutral(_)):
            return ProdValue()
        case (Prod(_, _), NfProd(_, _)):
            return ProdValue()
        case (Lam(_, _), NfNeutral(_)):
            return LamValue()
        case (Lam(_, _), NfLam(_, _)):
            return LamValue()
        case (Num(), NfNeutral(_)):
            return NumValue()
        case (Num(), NfNum()):
            return NumValue()
        case (Zero(), NfNeutral(_)):
            return ZeroValue()
        case (Zero(), NfZero()):
            return ZeroValue()
        case (Succ(_), NfNeutral(_)):
            return SuccValue()
        case (Succ(_), NfSucc(_)):
            return SuccValue()
        case (Rec(_, _, _, _), NfNeutral(ne)):
            return absurd(closed_not_neutral(k, c, d, ne))


class Reduced[t: Term](Data):
    pass


@dataclass(frozen=True)
class ToValue[t: Term](Reduced[t]):
    value: Term
    run: Pars[t, value]
    is_: Value[value]


def canonical(t: Term, c: Term, d: Typed[Nil(), t, c], h: Halts[t]) -> Reduced[t]:
    """A closed typed term reduces to a value."""
    match h:
        case Pair(k, Both(run, normal)):
            return ToValue(k, run, closed_value(k, c, typed_pars(Nil(), t, c, Empty_(), d, run), normal))


# -- which value, by the type ------------------------------------------------


class Function[t: Term](Data):
    pass


@dataclass(frozen=True)
class ToFunction[t: Term](Function[t]):
    domain: Term
    body: Term
    run: Pars[t, Lam(domain, body)]


def sort_no_function(n: Nat, a: Term, b: Term, d: Typed[Nil(), Sort(n), Prod(a, b)]) -> Empty:
    return sort_fits_no_prod(suc(n), a, b, sort_type(Nil(), n, Prod(a, b), d))


def prod_no_function(x: Term, y: Term, a: Term, b: Term, d: Typed[Nil(), Prod(x, y), Prod(a, b)]) -> Empty:
    match prod_type(Nil(), x, y, Prod(a, b), d):
        case IsSort(n, fits):
            return sort_fits_no_prod(n, a, b, fits)


def function_form(t: Term, k: Term, a: Term, b: Term, run: Pars[t, k], d: Typed[Nil(), k, Prod(a, b)], value: Value[k]) -> Function[t]:
    match k, value:
        case (Lam(x, y), LamValue()):
            return ToFunction(x, y, run)
        case (Sort(n), SortValue()):
            return absurd(sort_no_function(n, a, b, d))
        case (Prod(x, y), ProdValue()):
            return absurd(prod_no_function(x, y, a, b, d))
        case (Num(), NumValue()):
            return absurd(sort_fits_no_prod(0, a, b, num_type(Nil(), Prod(a, b), d)))
        case (Zero(), ZeroValue()):
            return absurd(num_fits_no_prod(a, b, zero_type(Nil(), Prod(a, b), d)))
        case (Succ(m), SuccValue()):
            return absurd(num_fits_no_prod(a, b, succ_type(Nil(), m, Prod(a, b), d)))


def closed_function(t: Term, a: Term, b: Term, d: Typed[Nil(), t, Prod(a, b)], h: Halts[t]) -> Function[t]:
    """A closed term of a function type reduces to a function."""
    match h:
        case Pair(k, Both(run, normal)):
            return function_form(
                t, k, a, b, run, typed_pars(Nil(), t, Prod(a, b), Empty_(), d, run),
                closed_value(k, Prod(a, b), typed_pars(Nil(), t, Prod(a, b), Empty_(), d, run), normal),
            )


class ClosedType[t: Term](Data):
    pass


@dataclass(frozen=True)
class ToUniverse[t: Term](ClosedType[t]):
    n: Nat
    run: Pars[t, Sort(n)]


@dataclass(frozen=True)
class ToFunctionType[t: Term](ClosedType[t]):
    domain: Term
    codomain: Term
    run: Pars[t, Prod(domain, codomain)]


@dataclass(frozen=True)
class ToNumbers[t: Term](ClosedType[t]):
    run: Pars[t, Num()]


def prod_fits_no_sort(a: Term, b: Term, n: Nat, e: Fits[Prod(a, b), Sort(n)]) -> Empty:
    match below_sort(Prod(a, b), n, e):
        case Pair(m, Both(run, _)):
            return no_parts(m, a, b, prod_stays(a, b, run))


def lam_no_type(x: Term, y: Term, n: Nat, d: Typed[Nil(), Lam(x, y), Sort(n)]) -> Empty:
    match lam_parts(Nil(), x, y, Sort(n), d):
        case LamPart(r, _, _, _, _, _, fits):
            return prod_fits_no_sort(x, r, n, fits)


def type_form(t: Term, k: Term, n: Nat, run: Pars[t, k], d: Typed[Nil(), k, Sort(n)], value: Value[k]) -> ClosedType[t]:
    match k, value:
        case (Sort(m), SortValue()):
            return ToUniverse(m, run)
        case (Prod(x, y), ProdValue()):
            return ToFunctionType(x, y, run)
        case (Lam(x, y), LamValue()):
            return absurd(lam_no_type(x, y, n, d))
        case (Num(), NumValue()):
            return ToNumbers(run)
        case (Zero(), ZeroValue()):
            return absurd(num_fits_no_sort(n, zero_type(Nil(), Sort(n), d)))
        case (Succ(m), SuccValue()):
            return absurd(num_fits_no_sort(n, succ_type(Nil(), m, Sort(n), d)))


def closed_type(t: Term, n: Nat, d: Typed[Nil(), t, Sort(n)], h: Halts[t]) -> ClosedType[t]:
    """A closed type reduces to a universe, to a function type or to the type of numbers."""
    match h:
        case Pair(k, Both(run, normal)):
            return type_form(
                t, k, n, run, typed_pars(Nil(), t, Sort(n), Empty_(), d, run),
                closed_value(k, Sort(n), typed_pars(Nil(), t, Sort(n), Empty_(), d, run), normal),
            )


# -- a closed number is a numeral --------------------------------------------


class Numeral[t: Term](Data):
    """Zero, or the successor of a numeral."""


@dataclass(frozen=True)
class NumeralZero(Numeral[Zero()]):
    pass


@dataclass(frozen=True)
class NumeralSucc[t: Term](Numeral[Succ(t)]):
    before: Numeral[t]


def sort_no_number(n: Nat, d: Typed[Nil(), Sort(n), Num()]) -> Empty:
    return sort_fits_no_num(suc(n), sort_type(Nil(), n, Num(), d))


def prod_no_number(x: Term, y: Term, d: Typed[Nil(), Prod(x, y), Num()]) -> Empty:
    match prod_type(Nil(), x, y, Num(), d):
        case IsSort(n, fits):
            return sort_fits_no_num(n, fits)


def lam_no_number(x: Term, y: Term, d: Typed[Nil(), Lam(x, y), Num()]) -> Empty:
    match lam_parts(Nil(), x, y, Num(), d):
        case LamPart(r, _, _, _, _, _, fits):
            return prod_fits_no_num(x, r, fits)


def num_no_number(d: Typed[Nil(), Num(), Num()]) -> Empty:
    return sort_fits_no_num(0, num_type(Nil(), Num(), d))


def closed_numeral(k: Term, d: Typed[Nil(), k, Num()], normal: Normal[k]) -> Numeral[k]:
    """A closed normal term of the type of numbers is a numeral."""
    match k, normal:
        case (Var(_), NfNeutral(ne)):
            return absurd(closed_not_neutral(k, Num(), d, ne))
        case (App(_, _), NfNeutral(ne)):
            return absurd(closed_not_neutral(k, Num(), d, ne))
        case (Sort(n), _):
            return absurd(sort_no_number(n, d))
        case (Prod(x, y), _):
            return absurd(prod_no_number(x, y, d))
        case (Lam(x, y), _):
            return absurd(lam_no_number(x, y, d))
        case (Num(), _):
            return absurd(num_no_number(d))
        case (Zero(), _):
            return NumeralZero()
        case (Succ(_), NfNeutral(ne)):
            return impossible(ne)
        case (Succ(m), NfSucc(hm)):
            return NumeralSucc(closed_numeral(m, succ_part(Nil(), m, Num(), d), hm))
        case (Rec(_, _, _, _), NfNeutral(ne)):
            return absurd(closed_not_neutral(k, Num(), d, ne))


class Counted[t: Term](Data):
    pass


@dataclass(frozen=True)
class ToNumeral[t: Term](Counted[t]):
    value: Term
    run: Pars[t, value]
    is_: Numeral[value]


def closed_number(t: Term, d: Typed[Nil(), t, Num()], h: Halts[t]) -> Counted[t]:
    """A closed term of the type of numbers reduces to a numeral."""
    match h:
        case Pair(k, Both(run, normal)):
            return ToNumeral(k, run, closed_numeral(k, typed_pars(Nil(), t, Num(), Empty_(), d, run), normal))


# -- with a tower of universes -----------------------------------------------


def function_so_high[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], t: Term, a: Term, b: Term, d: Typed[Nil(), t, Prod(a, b)],
    small: Small[larger(valid_height(Empty_()), height(Prod(a, b), d)), n],
) -> Function[t]:
    return closed_function(t, a, b, d, first_part(halts_so_high(n, low, tower, Nil(), t, Prod(a, b), Empty_(), d, small)))


def type_so_high[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], t: Term, k: Nat, d: Typed[Nil(), t, Sort(k)],
    small: Small[larger(valid_height(Empty_()), height(Sort(k), d)), n],
) -> ClosedType[t]:
    return closed_type(t, k, d, first_part(halts_so_high(n, low, tower, Nil(), t, Sort(k), Empty_(), d, small)))


def number_so_high[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], t: Term, d: Typed[Nil(), t, Num()],
    small: Small[larger(valid_height(Empty_()), height(Num(), d)), n],
) -> Counted[t]:
    return closed_number(t, d, first_part(halts_so_high(n, low, tower, Nil(), t, Num(), Empty_(), d, small)))
