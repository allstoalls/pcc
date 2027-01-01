"""Deciding typing with a tower chosen from the input.

A derivation within the tower passes the height test of the normalizer.
Reducing the type of a type to a universe tells us that the next universe
is still in the tower. This is the extra room used when checking a domain.

For any tower at least as high as ``bound(valid, t)``, ``total`` excludes
``Declined`` for the actual call to ``decide`` and ``below_tower`` gives the
decision. The tower itself is supplied separately at each height.
"""
from __future__ import annotations
from pcc.proof.prelude import And, Both, Cons, Dec, Empty, Inl, Inr, List, No, Or, Pair, Refl, Tt, Unit, Yes
from pcc.proof.rules_check import Found, Least, argument, as_function_type, in_universe
from pcc.proof.rules_consistent import Less, Within, height, less_larger, second_part, small_next
from pcc.proof.rules_decide import (
    Answer, AsFunction, AsMotive, AsType, CheckDeclined, Checked, Checks, ChecksNot, Declined, FunctionDeclined, Has, HasNone, IsFunctionType,
    IsMotive, IsMotiveForm, IsProdForm, IsType, MotiveDeclined, NoFunction, NoType, Norm, NotMotive, TypeDeclined, app_answer, as_function,
    as_motive, as_type, checked, decide, find_place, fits_decided, in_universes, lam_answer, motive_form, no_found, num_form, prod_answer,
    prod_form, rec_answer, rec_checked, sort_form, succ_answer,
)
from pcc.proof.rules_fits import Fits, Small, larger, small_both, small_left, small_right, small_then
from pcc.proof.rules_normal import Halts, Tower, ValidWithin, first_part, valid_height, valid_more, valid_within_height
from pcc.proof.rules_reduction import Pars, Stay
from pcc.proof.rules_terms import App, Lam, Num, Prod, Rec, Sort, Succ, Term, Var, Zero, step_type
from pcc.proof.rules_total import Room, SortWithin, fn_room, motive_low, pars_within, prod_parts_within, sort_within, step_within
from pcc.proof.rules_typing import (
    Convert, Empty_, HasSort, More, OfApp, OfLam, OfNum, OfProd, OfRec, OfSort, OfSucc, OfVar, OfZero, ProdPart, Typed, Valid,
    motive_at, prod_parts, step_typed, type_sort, typed_pars,
)
from pcc.proof.runtime import Fn, Level, Nat, Pi, Type, impossible, suc
from pcc.proof.terminate import same_number


def sort_low[ctx: List[Term]](n: Nat, i: Nat, a: Term, d: Typed[ctx, Sort(i), a], ok: Within(n, a, d)) -> Less[suc(i), n]:
    """Even through conversion the derivation contains the axiom for this universe."""
    match d, ok:
        case (OfSort(), _):
            return ok
        case (Convert(old, _, d1, _, _), Both(one, _)):
            return sort_low(n, i, old, d1, one)


def reduces_to_sort[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], valid: Valid[ctx], fine: ValidWithin(n, valid),
    p: Term, i: Nat, r: Pars[p, Sort(i)], found: HasSort[ctx, p], ok: SortWithin(n, found),
) -> Less[suc(i), n]:
    match found:
        case Pair(k, d):
            return sort_low(n, i, Sort(k), typed_pars(ctx, p, Sort(k), valid, d, r), pars_within(
                n, low, tower, ctx, p, Sort(k), valid, fine, d, ok, r
            ))


def height_within[ctx: List[Term], t: Term](n: Nat, a: Term, d: Typed[ctx, t, a], ok: Within(n, a, d)) -> Small[height(a, d), n]:
    match d, ok:
        case (OfVar(_), _):
            return Refl()
        case (OfSort(), _):
            return ok
        case (OfProd(i, j, da, db, _), Both(less, Both(one, two))):
            return small_both(suc(j), larger(height(Sort(i), da), height(Sort(j), db)), n, less, small_both(
                height(Sort(i), da), height(Sort(j), db), n, height_within(n, Sort(i), da, one), height_within(n, Sort(j), db, two)
            ))
        case (OfLam(c, i, j, da, dc, db, _), Both(one, Both(two, three))):
            return small_both(
                height(Sort(i), da), larger(height(Sort(j), dc), height(c, db)), n, height_within(n, Sort(i), da, one),
                small_both(height(Sort(j), dc), height(c, db), n, height_within(n, Sort(j), dc, two), height_within(n, c, db, three)),
            )
        case (OfApp(b, c, df, dm, _), Both(one, two)):
            return small_both(height(Prod(b, c), df), height(b, dm), n, height_within(n, Prod(b, c), df, one), height_within(n, b, dm, two))
        case (Convert(old, i, d1, _, ds), Both(one, two)):
            return small_both(height(old, d1), height(Sort(i), ds), n, height_within(n, old, d1, one), height_within(n, Sort(i), ds, two))
        case (OfNum(), _):
            return ok
        case (OfZero(), _):
            return Refl()
        case (OfSucc(dm), _):
            return height_within(n, Num(), dm, ok)
        case (OfRec(i, p, dp, dz, ds, dm, _, _), Both(one, Both(two, Both(three, four)))):
            return small_both(
                height(Prod(Num(), Sort(i)), dp), larger(height(App(p, Zero()), dz), larger(height(step_type(p), ds), height(Num(), dm))),
                n, height_within(n, Prod(Num(), Sort(i)), dp, one), small_both(
                    height(App(p, Zero()), dz), larger(height(step_type(p), ds), height(Num(), dm)), n, height_within(n, App(p, Zero()), dz, two),
                    small_both(height(step_type(p), ds), height(Num(), dm), n, height_within(n, step_type(p), ds, three), height_within(n, Num(), dm, four)),
                ),
            )


def context_within[ctx: List[Term]](n: Nat, valid: Valid[ctx], fine: ValidWithin(n, valid)) -> Small[valid_height(valid), n]:
    match valid, fine:
        case (Empty_(), _):
            return Refl()
        case (More(i, outer, d), Both(one, two)):
            return small_both(height(Sort(i), d), valid_height(outer), n, height_within(n, Sort(i), d, one), context_within(n, outer, two))


def Answered[X: Type, t: Term, a: Term](answer: Or[And[Halts[t], Halts[a]], X]) -> Type:
    match answer:
        case Inl(_):
            return Unit
        case Inr(_):
            return Empty


def Reliable[X: Type](n: Nat, norm: Norm[X]) -> Type:
    return Pi[List[Term], lambda ctx: Pi[Term, lambda t: Pi[Term, lambda a: Pi[Valid[ctx], lambda valid: Pi[Typed[ctx, t, a], lambda d:
        Fn[ValidWithin(n, valid), Within(n, a, d), Answered(norm(ctx)(t)(a)(valid)(d))]
    ]]]]]


def normalizer_answers[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], t: Term, a: Term, valid: Valid[ctx], d: Typed[ctx, t, a],
    fine: ValidWithin(n, valid), ok: Within(n, a, d),
) -> Answered(in_universes(n, low, tower)(ctx)(t)(a)(valid)(d)):
    match same_number(larger(larger(valid_height(valid), height(a, d)), n), n):
        case Yes(_):
            return Tt()
        case No(apart):
            bad = apart(small_both(valid_height(valid), height(a, d), n, context_within(n, valid, fine), height_within(n, a, d, ok)))
            return impossible(bad)


def reliable[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low]) -> Reliable(n, in_universes(n, low, tower)):
    return lambda ctx: lambda t: lambda a: lambda valid: lambda d: lambda fine: lambda ok: normalizer_answers(
        n, low, tower, ctx, t, a, valid, d, fine, ok
    )


# -- the questions asked of the type of a subterm ---------------------------


def AnswerWithin[X: Type, ctx: List[Term], t: Term](n: Nat, answer: Answer[X, ctx, t]) -> Type:
    """A negative answer is final. A positive answer leaves room to type its type."""
    match answer:
        case Has(p, d, _):
            return And[Within(n, p, d), Room(n, p, d)]
        case HasNone(_):
            return Unit
        case Declined(_):
            return Empty


def TypeWithin[X: Type, ctx: List[Term], t: Term](n: Nat, found: AsType[X, ctx, t]) -> Type:
    match found:
        case IsType(p, i, d, _, _):
            return And[Within(n, p, d), Less[suc(i), n]]
        case NoType(_):
            return Unit
        case TypeDeclined(_):
            return Empty


def as_type_within[u: Level, X: Type](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], norm: Norm[X], good: Reliable(n, norm),
    ctx: List[Term], t: Term, valid: Valid[ctx], fine: ValidWithin(n, valid), found: Answer[X, ctx, t], ok: AnswerWithin(n, found),
) -> TypeWithin(n, as_type(norm, ctx, t, valid, found)):
    match found, ok:
        case (Has(p, dp, _), Both(one, room)):
            match good(ctx)(t)(p)(valid)(dp)(fine)(one), norm(ctx)(t)(p)(valid)(dp):
                case (_, Inl(Both(_, Pair(k, Both(run, normal))))):
                    match sort_form(p, k, run, normal):
                        case Inl(Pair(i, r)):
                            return Both(one, reduces_to_sort(
                                n, low, tower, ctx, valid, fine, p, i, r, type_sort(ctx, t, p, valid, dp),
                                sort_within(n, low, tower, ctx, t, p, valid, fine, dp, one, room),
                            ))
                        case Inr(_):
                            return Tt()
                case (bad, Inr(_)):
                    return impossible(bad)
        case (HasNone(_), _):
            return Tt()
        case (Declined(_), _):
            return impossible(ok)


def function_type_within[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], f: Term, p: Term, a: Term, b: Term,
    valid: Valid[ctx], fine: ValidWithin(n, valid), dp: Typed[ctx, f, p], r: Pars[p, Prod(a, b)], ok: Within(n, p, dp), room: Room(n, p, dp),
) -> Within(n, Prod(a, b), as_function_type(ctx, f, p, a, b, valid, dp, r)):
    match sort_within(n, low, tower, ctx, f, p, valid, fine, dp, ok, room), type_sort(ctx, f, p, valid, dp):
        case (one, Pair(k, ds)):
            return Both(ok, pars_within(n, low, tower, ctx, p, Sort(k), valid, fine, ds, one, r))


def FunctionWithin[X: Type](n: Nat, ctx: List[Term], f: Term, valid: Valid[ctx], found: AsFunction[X, ctx, f]) -> Type:
    match found:
        case IsFunctionType(p, a, b, dp, r, _, _):
            return Within(n, Prod(a, b), as_function_type(ctx, f, p, a, b, valid, dp, r))
        case NoFunction(_):
            return Unit
        case FunctionDeclined(_):
            return Empty


def as_function_within[u: Level, X: Type](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], norm: Norm[X], good: Reliable(n, norm),
    ctx: List[Term], t: Term, valid: Valid[ctx], fine: ValidWithin(n, valid), found: Answer[X, ctx, t], ok: AnswerWithin(n, found),
) -> FunctionWithin(n, ctx, t, valid, as_function(norm, ctx, t, valid, found)):
    match found, ok:
        case (Has(p, dp, _), Both(one, room)):
            match good(ctx)(t)(p)(valid)(dp)(fine)(one), norm(ctx)(t)(p)(valid)(dp):
                case (_, Inl(Both(_, Pair(k, Both(run, normal))))):
                    match prod_form(p, k, run, normal):
                        case Inl(IsProdForm(a, b, r, _)):
                            return function_type_within(n, low, tower, ctx, t, p, a, b, valid, fine, dp, r, one, room)
                        case Inr(_):
                            return Tt()
                case (bad, Inr(_)):
                    return impossible(bad)
        case (HasNone(_), _):
            return Tt()
        case (Declined(_), _):
            return impossible(ok)


def MotiveWithin[X: Type, ctx: List[Term], t: Term](n: Nat, found: AsMotive[X, ctx, t]) -> Type:
    match found:
        case IsMotive(level, dp):
            return Within(n, Prod(Num(), Sort(level)), dp)
        case NotMotive(_):
            return Unit
        case MotiveDeclined(_):
            return Empty


def as_motive_within[u: Level, X: Type](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], norm: Norm[X], good: Reliable(n, norm),
    ctx: List[Term], t: Term, valid: Valid[ctx], fine: ValidWithin(n, valid), found: Answer[X, ctx, t], ok: AnswerWithin(n, found),
) -> MotiveWithin(n, as_motive(norm, ctx, t, valid, found)):
    match found, ok:
        case (Has(p, dp, _), Both(one, room)):
            match good(ctx)(t)(p)(valid)(dp)(fine)(one), norm(ctx)(t)(p)(valid)(dp):
                case (_, Inl(Both(_, Pair(k, Both(run, normal))))):
                    match motive_form(p, k, run, normal):
                        case Inl(IsMotiveForm(level, r)):
                            return function_type_within(n, low, tower, ctx, t, p, Num(), Sort(level), valid, fine, dp, r, one, room)
                        case Inr(_):
                            return Tt()
                case (bad, Inr(_)):
                    return impossible(bad)
        case (HasNone(_), _):
            return Tt()
        case (Declined(_), _):
            return impossible(ok)


# -- forming the answers -----------------------------------------------------


def below_next(i: Nat, n: Nat, high: Less[suc(i), n]) -> Less[i, n]:
    return small_then(suc(i), suc(suc(i)), n, small_next(suc(i)), high)


def prod_within[X: Type](
    n: Nat, ctx: List[Term], a: Term, b: Term, p: Term, i: Nat, dp: Typed[ctx, a, p], r: Pars[p, Sort(i)], left: Least[ctx, a, p],
    right: AsType[X, Cons(a, ctx), b], one: Within(n, p, dp), high: Less[suc(i), n], ok: TypeWithin(n, right),
) -> AnswerWithin(n, prod_answer(ctx, a, b, p, i, dp, r, left, right)):
    match right, ok:
        case (IsType(_, j, _, _, _), Both(two, high1)):
            return Both(
                Both(below_next(j, n, high1), Both(Both(one, high), Both(two, high1))),
                less_larger(suc(i), suc(j), n, high, high1),
            )
        case (NoType(_), _):
            return Tt()
        case (TypeDeclined(_), _):
            return impossible(ok)


def lam_within[u: Level, X: Type](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], a: Term, b: Term, i: Nat,
    valid: Valid[ctx], fine: ValidWithin(n, valid), da: Typed[ctx, a, Sort(i)], one: Within(n, Sort(i), da),
    body: Answer[X, Cons(a, ctx), b], ok: AnswerWithin(n, body),
) -> AnswerWithin(n, lam_answer(ctx, a, b, i, valid, da, body)):
    match body, ok:
        case (Has(q, dq, _), Both(two, room)):
            match sort_within(
                n, low, tower, Cons(a, ctx), b, q, More(i, valid, da), Both(one, fine), dq, two, room
            ), type_sort(Cons(a, ctx), b, q, More(i, valid, da), dq):
                case (three, Pair(_, _)):
                    return Both(Both(one, Both(three, two)), Tt())
        case (HasNone(_), _):
            return Tt()
        case (Declined(_), _):
            return impossible(ok)


def argument_within[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], f: Term, m: Term, a: Term, b: Term, c: Term,
    valid: Valid[ctx], fine: ValidWithin(n, valid), df: Typed[ctx, f, Prod(a, b)], dm: Typed[ctx, m, c], fits: Fits[c, a],
    one: Within(n, Prod(a, b), df), two: Within(n, c, dm),
) -> Within(n, a, argument(ctx, f, m, a, b, c, valid, df, dm, fits)):
    match sort_within(
        n, low, tower, ctx, f, Prod(a, b), valid, fine, df, one, fn_room(n, ctx, f, a, b, df)
    ), type_sort(ctx, f, Prod(a, b), valid, df):
        case (parts, Pair(k, dp)):
            match prod_parts_within(n, ctx, a, b, Sort(k), dp, parts), prod_parts(ctx, a, b, Sort(k), dp):
                case (inside, ProdPart(_, _, _, _)):
                    return Both(two, first_part(second_part(inside)))


def app_within[u: Level, X: Type](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], norm: Norm[X], good: Reliable(n, norm),
    ctx: List[Term], f: Term, m: Term, valid: Valid[ctx], fine: ValidWithin(n, valid), fn: AsFunction[X, ctx, f], arg: Answer[X, ctx, m],
    one: FunctionWithin(n, ctx, f, valid, fn), two: AnswerWithin(n, arg),
) -> AnswerWithin(n, app_answer(norm, ctx, f, m, valid, fn, arg)):
    match fn, arg, two:
        case (FunctionDeclined(_), _, _):
            return impossible(one)
        case (NoFunction(_), _, _):
            return Tt()
        case (IsFunctionType(_, _, _, _, _, _, _), Declined(_), _):
            return impossible(two)
        case (IsFunctionType(_, _, _, _, _, _, _), HasNone(_), _):
            return Tt()
        case (IsFunctionType(p, a, b, dp, r, na, _), Has(c, dm, _), Both(inside, _)):
            match good(ctx)(m)(c)(valid)(dm)(fine)(inside), norm(ctx)(m)(c)(valid)(dm):
                case (_, Inl(Both(_, hc))):
                    match fits_decided(c, a, hc, Pair(a, Both(Stay(), na))):
                        case Yes(fits):
                            return Both(Both(one, argument_within(
                                n, low, tower, ctx, f, m, a, b, c, valid, fine, as_function_type(ctx, f, p, a, b, valid, dp, r),
                                dm, fits, one, inside,
                            )), Tt())
                        case No(_):
                            return Tt()
                case (bad, Inr(_)):
                    return impossible(bad)


def succ_within[X: Type](
    n: Nat, base: Less[0, n], norm: Norm[X], good: Reliable(n, norm), ctx: List[Term], m: Term, valid: Valid[ctx],
    fine: ValidWithin(n, valid), found: Answer[X, ctx, m], ok: AnswerWithin(n, found),
) -> AnswerWithin(n, succ_answer(norm, ctx, m, valid, found)):
    match found, ok:
        case (Has(p, dp, _), Both(one, _)):
            match good(ctx)(m)(p)(valid)(dp)(fine)(one), norm(ctx)(m)(p)(valid)(dp):
                case (_, Inl(Both(_, Pair(k, Both(run, normal))))):
                    match num_form(p, k, run, normal):
                        case Inl(_):
                            return Both(Both(one, base), base)
                        case Inr(_):
                            return Tt()
                case (bad, Inr(_)):
                    return impossible(bad)
        case (HasNone(_), _):
            return Tt()
        case (Declined(_), _):
            return impossible(ok)


def CheckWithin[X: Type, ctx: List[Term], t: Term](n: Nat, a: Term, answer: Checked[X, ctx, t, a]) -> Type:
    match answer:
        case Checks(d):
            return Within(n, a, d)
        case ChecksNot(_):
            return Unit
        case CheckDeclined(_):
            return Empty


def checked_within[X: Type](
    n: Nat, norm: Norm[X], good: Reliable(n, norm), ctx: List[Term], t: Term, a: Term, i: Nat, valid: Valid[ctx], fine: ValidWithin(n, valid),
    da: Typed[ctx, a, Sort(i)], one: Within(n, Sort(i), da), found: Answer[X, ctx, t], ok: AnswerWithin(n, found),
) -> CheckWithin(n, a, checked(norm, ctx, t, a, i, valid, da, found)):
    match found, ok:
        case (Has(p, dp, _), Both(two, _)):
            match (
                good(ctx)(t)(p)(valid)(dp)(fine)(two), good(ctx)(a)(Sort(i))(valid)(da)(fine)(one),
                norm(ctx)(t)(p)(valid)(dp), norm(ctx)(a)(Sort(i))(valid)(da),
            ):
                case (_, _, Inl(Both(_, hp)), Inl(Both(ha, _))):
                    match fits_decided(p, a, hp, ha):
                        case Yes(_):
                            return Both(two, one)
                        case No(_):
                            return Tt()
                case (bad, _, Inr(_), _):
                    return impossible(bad)
                case (_, bad, _, Inr(_)):
                    return impossible(bad)
        case (HasNone(_), _):
            return Tt()
        case (Declined(_), _):
            return impossible(ok)


def rec_checked_within[X: Type](
    h: Nat, ctx: List[Term], p: Term, z: Term, s: Term, n: Term, level: Nat, dp: Typed[ctx, p, Prod(Num(), Sort(level))],
    zero: Checked[X, ctx, z, App(p, Zero())], step: Checked[X, ctx, s, step_type(p)], number: Checked[X, ctx, n, Num()],
    one: Within(h, Prod(Num(), Sort(level)), dp), two: CheckWithin(h, App(p, Zero()), zero), three: CheckWithin(h, step_type(p), step), four: CheckWithin(h, Num(), number),
) -> AnswerWithin(h, rec_checked(ctx, p, z, s, n, level, dp, zero, step, number)):
    match zero, step, number:
        case (CheckDeclined(_), _, _):
            return impossible(two)
        case (ChecksNot(_), _, _):
            return Tt()
        case (Checks(_), CheckDeclined(_), _):
            return impossible(three)
        case (Checks(_), ChecksNot(_), _):
            return Tt()
        case (Checks(_), Checks(_), CheckDeclined(_)):
            return impossible(four)
        case (Checks(_), Checks(_), ChecksNot(_)):
            return Tt()
        case (Checks(_), Checks(_), Checks(_)):
            return Both(Both(one, Both(two, Both(three, four))), Tt())


def rec_within[u: Level, X: Type](
    h: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[h, low], base: Less[0, h], norm: Norm[X], good: Reliable(h, norm),
    ctx: List[Term], p: Term, z: Term, s: Term, n: Term, valid: Valid[ctx], fine: ValidWithin(h, valid), motive: AsMotive[X, ctx, p],
    zero: Answer[X, ctx, z], step: Answer[X, ctx, s], number: Answer[X, ctx, n],
    one: MotiveWithin(h, motive), two: AnswerWithin(h, zero), three: AnswerWithin(h, step), four: AnswerWithin(h, number),
) -> AnswerWithin(h, rec_answer(norm, ctx, p, z, s, n, valid, motive, zero, step, number)):
    match motive:
        case MotiveDeclined(_):
            return impossible(one)
        case NotMotive(_):
            return Tt()
        case IsMotive(level, dp):
            dz = motive_at(ctx, p, Zero(), level, dp, OfZero())
            ds = step_typed(ctx, p, level, dp)
            return rec_checked_within(
                h, ctx, p, z, s, n, level, dp, checked(norm, ctx, z, App(p, Zero()), level, valid, dz, zero),
                checked(norm, ctx, s, step_type(p), level, valid, ds, step), checked(norm, ctx, n, Num(), 0, valid, OfNum(), number),
                one, checked_within(h, norm, good, ctx, z, App(p, Zero()), level, valid, fine, dz, Both(one, Tt()), zero, two),
                checked_within(h, norm, good, ctx, s, step_type(p), level, valid, fine, ds, step_within(
                    h, ctx, p, level, dp, one, motive_low(h, low, tower, ctx, valid, fine, p, level, dp, one)
                ), step, three),
                checked_within(h, norm, good, ctx, n, Num(), 0, valid, fine, OfNum(), base, number, four),
            )


# -- the bound on the input --------------------------------------------------


def universes(t: Term) -> Nat:
    """Three above every universe written in the term."""
    match t:
        case Var(_):
            return 0
        case Sort(i):
            return suc(suc(suc(i)))
        case Prod(a, b):
            return larger(universes(a), universes(b))
        case Lam(a, b):
            return larger(universes(a), universes(b))
        case App(f, m):
            return larger(universes(f), universes(m))
        case Num():
            return 0
        case Zero():
            return 0
        case Succ(m):
            return universes(m)
        case Rec(p, z, s, k):
            return larger(larger(universes(p), universes(z)), larger(universes(s), universes(k)))


def bound[ctx: List[Term]](valid: Valid[ctx], t: Term) -> Nat:
    """The context, the universes of the term and room for numbers."""
    return larger(2, larger(valid_height(valid), universes(t)))


def split_bound(a: Nat, b: Nat, n: Nat, ok: Small[larger(a, b), n]) -> And[Small[a, n], Small[b, n]]:
    return Both(small_then(a, larger(a, b), n, small_left(a, b), ok), small_then(b, larger(a, b), n, small_right(a, b), ok))


def decide_within[u: Level, X: Type](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], base: Small[2, n], norm: Norm[X], good: Reliable(n, norm),
    ctx: List[Term], t: Term, valid: Valid[ctx], fine: ValidWithin(n, valid), ok: Small[universes(t), n],
) -> AnswerWithin(n, decide(norm, ctx, t, valid)):
    match t:
        case Var(x):
            match find_place(ctx, x):
                case Yes(Pair(_, _)):
                    return Both(Tt(), Tt())
                case No(_):
                    return Tt()
        case Sort(i):
            return Both(below_next(suc(i), n, ok), ok)
        case Prod(a, b):
            parts = split_bound(universes(a), universes(b), n, ok)
            match as_type_within(
                n, low, tower, norm, good, ctx, a, valid, fine, decide(norm, ctx, a, valid),
                decide_within(n, low, tower, base, norm, good, ctx, a, valid, fine, first_part(parts)),
            ), as_type(norm, ctx, a, valid, decide(norm, ctx, a, valid)):
                case (inside, IsType(p, i, dp, r, left)):
                    more = More(i, valid, in_universe(ctx, a, p, i, dp, r))
                    return prod_within(
                        n, ctx, a, b, p, i, dp, r, left, as_type(norm, Cons(a, ctx), b, more, decide(norm, Cons(a, ctx), b, more)),
                        first_part(inside), second_part(inside), as_type_within(
                            n, low, tower, norm, good, Cons(a, ctx), b, more, Both(inside, fine), decide(norm, Cons(a, ctx), b, more),
                            decide_within(n, low, tower, base, norm, good, Cons(a, ctx), b, more, Both(inside, fine), second_part(parts)),
                        ),
                    )
                case (_, NoType(_)):
                    return Tt()
                case (bad, TypeDeclined(_)):
                    return impossible(bad)
        case Lam(a, b):
            parts = split_bound(universes(a), universes(b), n, ok)
            match as_type_within(
                n, low, tower, norm, good, ctx, a, valid, fine, decide(norm, ctx, a, valid),
                decide_within(n, low, tower, base, norm, good, ctx, a, valid, fine, first_part(parts)),
            ), as_type(norm, ctx, a, valid, decide(norm, ctx, a, valid)):
                case (inside, IsType(p, i, dp, r, _)):
                    da = in_universe(ctx, a, p, i, dp, r)
                    return lam_within(
                        n, low, tower, ctx, a, b, i, valid, fine, da, inside, decide(norm, Cons(a, ctx), b, More(i, valid, da)),
                        decide_within(n, low, tower, base, norm, good, Cons(a, ctx), b, More(i, valid, da), Both(inside, fine), second_part(parts)),
                    )
                case (_, NoType(_)):
                    return Tt()
                case (bad, TypeDeclined(_)):
                    return impossible(bad)
        case App(f, m):
            parts = split_bound(universes(f), universes(m), n, ok)
            return app_within(
                n, low, tower, norm, good, ctx, f, m, valid, fine, as_function(norm, ctx, f, valid, decide(norm, ctx, f, valid)),
                decide(norm, ctx, m, valid), as_function_within(
                    n, low, tower, norm, good, ctx, f, valid, fine, decide(norm, ctx, f, valid),
                    decide_within(n, low, tower, base, norm, good, ctx, f, valid, fine, first_part(parts)),
                ), decide_within(n, low, tower, base, norm, good, ctx, m, valid, fine, second_part(parts)),
            )
        case Num():
            return Both(below_next(0, n, base), base)
        case Zero():
            return Both(Tt(), below_next(0, n, base))
        case Succ(m):
            return succ_within(
                n, below_next(0, n, base), norm, good, ctx, m, valid, fine, decide(norm, ctx, m, valid),
                decide_within(n, low, tower, base, norm, good, ctx, m, valid, fine, ok),
            )
        case Rec(p, z, s, k):
            parts = split_bound(larger(universes(p), universes(z)), larger(universes(s), universes(k)), n, ok)
            left = split_bound(universes(p), universes(z), n, first_part(parts))
            right = split_bound(universes(s), universes(k), n, second_part(parts))
            return rec_within(
                n, low, tower, below_next(0, n, base), norm, good, ctx, p, z, s, k, valid, fine,
                as_motive(norm, ctx, p, valid, decide(norm, ctx, p, valid)), decide(norm, ctx, z, valid),
                decide(norm, ctx, s, valid), decide(norm, ctx, k, valid), as_motive_within(
                    n, low, tower, norm, good, ctx, p, valid, fine, decide(norm, ctx, p, valid),
                    decide_within(n, low, tower, base, norm, good, ctx, p, valid, fine, first_part(left)),
                ),
                decide_within(n, low, tower, base, norm, good, ctx, z, valid, fine, second_part(left)),
                decide_within(n, low, tower, base, norm, good, ctx, s, valid, fine, first_part(right)),
                decide_within(n, low, tower, base, norm, good, ctx, k, valid, fine, second_part(right)),
            )


def total[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], t: Term, valid: Valid[ctx], ok: Small[bound(valid, t), n],
) -> AnswerWithin(n, decide(in_universes(n, low, tower), ctx, t, valid)):
    """The tower decision cannot decline an input within its bound."""
    parts = split_bound(2, larger(valid_height(valid), universes(t)), n, ok)
    rest = split_bound(valid_height(valid), universes(t), n, second_part(parts))
    return decide_within(
        n, low, tower, first_part(parts), in_universes(n, low, tower), reliable(n, low, tower), ctx, t, valid,
        valid_more(valid_height(valid), n, first_part(rest), valid, valid_within_height(valid)), second_part(rest),
    )


def below_tower[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], t: Term, valid: Valid[ctx], ok: Small[bound(valid, t), n],
) -> Dec[Found[ctx, t]]:
    """A typing, or a refutation of every typing, with no third case."""
    match total(n, low, tower, ctx, t, valid, ok), decide(in_universes(n, low, tower), ctx, t, valid):
        case (_, Has(a, d, _)):
            return Yes(Pair(a, d))
        case (_, HasNone(none)):
            return No(lambda p: no_found(ctx, t, none, p))
        case (bad, Declined(_)):
            return impossible(bad)
