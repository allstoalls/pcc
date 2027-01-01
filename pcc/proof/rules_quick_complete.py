"""How many rounds suffice for the quick checker.

One complete development can be reached from any parallel reduct by
another parallel step. On normal forms the Boolean comparison recognizes
exactly Fits after shortening. The decision supplies the runs to normal forms. Combining
their lengths gives a sufficient budget for the very same least type.
A negative decision rules out a quick answer at every budget.
"""
from __future__ import annotations
from pcc.proof.prelude import (
    And, Both, Cons, Empty, Eq, Exists, Inl, Inr, Just, List, Maybe, No, Nothing, Pair, Refl, Tt, Unit, Yes, band, cong, cong2, subst, sym, trans,
)
from pcc.proof.rules_check import Least, find_fits, in_universe, settle, settles
from pcc.proof.rules_decide import (
    AsProds, AsSame, AsSorts, fits_as, shorten_fits,
    Answer, AsFunction, AsMotive, AsType, Checked, Checks, Declined, Has, HasNone, IsFunctionType,
    IsMotive, IsMotiveForm, IsType, Norm, Untyped, app_answer, as_function,
    as_motive, as_type, checked, decide, find_place, fits_decided, in_universes, lam_answer, motive_form, num_form, prod_answer,
    rec_answer, rec_checked, sort_form, succ_answer,
)
from pcc.proof.rules_decide_total import bound, total
from pcc.proof.rules_fits import Fits, Small, prod_fits, sort_fits, alike_fits, fits_alike, larger, one_less, small_left, small_right, small_same, small_then
from pcc.proof.rules_normal import Halts, NfNum, NfProd, NfSort, Normal, Tower, normal_par, normal_pars
from pcc.proof.rules_quick import (
    answer_if, app_kind, bands, does_fit, does_fit_is, fits_in, from_just, function_parts, is_num, lam_kind, level_in, motive_in,
    motive_level, nat_same, parts_in, place, prod_kind, rec_kind, shifted, short_fits, sort_level, sound, succ_kind, term_same, type_of,
)
from pcc.proof.rules_reduction import Go, Par, Pars, Stay, alike_reduct, alike_turn, develop, target, triangle
from pcc.proof.rules_short import short
from pcc.proof.rules_short_normal import Canonical, canonical, canonical_eq, canonical_parts
from pcc.proof.rules_terms import App, Lam, Num, Prod, Rec, Sort, Succ, Term, Var, Zero, put_in, step_type
from pcc.proof.rules_typing import At, Here, More, OfNum, OfZero, There, Typed, Valid, motive_at, step_typed, type_sort
from pcc.proof.runtime import Bool, Fn, Level, Nat, Pi, Type, impossible, suc


def rounds[t: Term, k: Term](run: Pars[t, k]) -> Nat:
    match run:
        case Stay():
            return 0
        case Go(_, tail):
            return suc(rounds(tail))


def settle_par[k: Term](fuel: Nat, t: Term, r: Par[t, k]) -> Par[settle(fuel, t), settle(fuel, k)]:
    match fuel:
        case 0:
            return r
        case _:
            match target(t, r):
                case Pair(j, Refl()):
                    return settle_par(fuel - 1, develop(t), triangle(j, triangle(t, r)))


def settle_enough(t: Term, k: Term, run: Pars[t, k], normal: Normal[k], fuel: Nat, ok: Small[rounds(run), fuel]) -> Eq[settle(fuel, t), k]:
    """Every budget at least the length of the run gives the same normal form."""
    match run, fuel:
        case (Stay(), _):
            return normal_pars(t, normal, settles(fuel, t))
        case (Go(_, _), 0):
            return impossible(ok)
        case (Go(head, tail), _):
            match target(t, head):
                case Pair(j, Refl()):
                    e = settle_enough(j, k, tail, normal, fuel - 1, one_less(larger(rounds(tail), fuel - 1), fuel - 1, ok))
                    return trans(normal_par(
                        settle(fuel - 1, j), subst(lambda x: Normal[x], sym(e), normal), settle_par(fuel - 1, j, triangle(t, head))
                    ), e)


def same_nat_self(n: Nat) -> Eq[nat_same(n, n), True]:
    match n:
        case 0:
            return Refl()
        case _:
            return same_nat_self(n - 1)


def same_term_self(t: Term) -> Eq[term_same(t, t), True]:
    match t:
        case Var(i):
            return same_nat_self(i)
        case Sort(i):
            return same_nat_self(i)
        case Prod(a, b):
            return bands(same_term_self(a), same_term_self(b))
        case Lam(a, b):
            return bands(same_term_self(a), same_term_self(b))
        case App(f, a):
            return bands(same_term_self(f), same_term_self(a))
        case Num():
            return Refl()
        case Zero():
            return Refl()
        case Succ(m):
            return same_term_self(m)
        case Rec(p, z, s, n):
            return bands(same_term_self(p), bands(same_term_self(z), bands(same_term_self(s), same_term_self(n))))


def short_self(t: Term) -> Eq[short_fits(t, t), True]:
    match t:
        case Sort(i):
            return trans(cong(lambda k: nat_same(k, i), small_same(i)), same_nat_self(i))
        case Prod(a, b):
            return bands(same_term_self(a), short_self(b))
        case _:
            return same_term_self(t)


def fits_self(t: Term) -> Eq[does_fit(t, t), True]:
    return short_self(short(t))


def canonical_fits_yes(k: Term, j: Term, hk: Canonical[k], hj: Canonical[j], fits: Fits[k, j]) -> Eq[short_fits(k, j), True]:
    match fits_as(k, j, hk, hj, fits):
        case AsSame(Refl()):
            return short_self(k)
        case AsSorts(left, right):
            match k, j:
                case (Sort(i), Sort(m)):
                    return trans(cong(lambda x: nat_same(x, m), sort_fits(i, m, fits)), same_nat_self(m))
                case (Sort(_), _):
                    return impossible(right)
                case (_, _):
                    return impossible(left)
        case AsProds(left, right):
            match k, j:
                case (Prod(a, b), Prod(c, d)):
                    match canonical_parts(a, b, hk), canonical_parts(c, d, hj), prod_fits(a, b, c, d, fits):
                        case (Both(ha, hb), Both(hc, hd), Both(domain, result)):
                            return bands(
                                trans(cong(lambda x: term_same(a, x), sym(canonical_eq(a, c, ha, hc, domain))), same_term_self(a)),
                                canonical_fits_yes(b, d, hb, hd, result),
                            )
                case (Prod(_, _), _):
                    return impossible(right)
                case (_, _):
                    return impossible(left)


def normal_fits_yes(k: Term, j: Term, hk: Normal[k], hj: Normal[j], fits: Fits[k, j]) -> Eq[does_fit(k, j), True]:
    return canonical_fits_yes(short(k), short(j), canonical(k, hk), canonical(j, hj), shorten_fits(k, j, fits))


def yes_fits(k: Term, j: Term, yes: Eq[does_fit(k, j), True]) -> Fits[k, j]:
    return from_just(find_fits(k, j), trans(does_fit_is(k, j), yes))


# -- combining bounds --------------------------------------------------------


type Later[A: Type, f: Fn[Nat, A], x: A] = Exists[Nat, lambda n: Pi[Nat, lambda fuel: Fn[Small[n, fuel], Eq[f(fuel), x]]]]
type Inferred[ctx: List[Term], t: Term, p: Term] = Later[Maybe[Term], lambda fuel: type_of(fuel, ctx, t), Just(p)]


def always[A: Type](x: A) -> Later[A, lambda fuel: x, x]:
    return Pair(0, lambda fuel: lambda ok: Refl())


def combine[A: Type, B: Type](
    f: Fn[Nat, A], x: A, g: Fn[Nat, A, B], y: B, one: Later[A, f, x], two: Later[B, lambda n: g(n)(x), y],
) -> Later[B, lambda n: g(n)(f(n)), y]:
    """Beyond both bounds, replace the intermediate answer by its stable value."""
    match one, two:
        case (Pair(i, left), Pair(j, right)):
            return Pair(larger(i, j), lambda n: lambda ok: trans(
                cong(g(n), left(n)(small_then(i, larger(i, j), n, small_left(i, j), ok))),
                right(n)(small_then(j, larger(i, j), n, small_right(i, j), ok)),
            ))


def maps[A: Type, B: Type](f: Fn[Nat, A], x: A, op: Fn[A, B], one: Later[A, f, x]) -> Later[B, lambda n: op(f(n)), op(x)]:
    match one:
        case Pair(i, left):
            return Pair(i, lambda n: lambda ok: cong(op, left(n)(ok)))


def settled(t: Term, k: Term, run: Pars[t, k], normal: Normal[k]) -> Later[Term, lambda n: settle(n, t), k]:
    return Pair(rounds(run), lambda n: lambda ok: settle_enough(t, k, run, normal, n, ok))


def fits_later(p: Term, a: Term, hp: Halts[p], ha: Halts[a], fits: Fits[p, a]) -> Later[
    Bool, lambda n: does_fit(settle(n, p), settle(n, a)), True
]:
    match hp, ha:
        case (Pair(k, Both(r, hk)), Pair(j, Both(s, hj))):
            yes = normal_fits_yes(k, j, hk, hj, fits_alike(
                k, a, j, alike_fits(k, p, a, alike_turn(alike_reduct(p, r)), fits), alike_reduct(a, s)
            ))
            return Pair(larger(rounds(r), rounds(s)), lambda n: lambda ok: trans(cong2(
                lambda x: lambda y: does_fit(x, y),
                settle_enough(p, k, r, hk, n, small_then(rounds(r), larger(rounds(r), rounds(s)), n, small_left(rounds(r), rounds(s)), ok)),
                settle_enough(a, j, s, hj, n, small_then(rounds(s), larger(rounds(r), rounds(s)), n, small_right(rounds(r), rounds(s)), ok)),
            ), yes))


def place_found(ctx: List[Term], x: Nat, p: Term, at: At[ctx, x, p]) -> Eq[place(ctx, x), Just(p)]:
    match ctx, x, at:
        case (Cons(_, _), 0, Here(Refl())):
            return Refl()
        case (Cons(_, rest), _, There(k, below, Refl())):
            return cong(shifted, place_found(rest, x - 1, k, below))


def Agrees[X: Type](ctx: List[Term], t: Term, answer: Answer[X, ctx, t]) -> Type:
    match answer:
        case Has(p, _, _):
            return Inferred[ctx, t, p]
        case HasNone(_):
            return Unit
        case Declined(_):
            return Unit


# -- recognizing normalized types -------------------------------------------


type LevelFound[ctx: List[Term], t: Term, i: Nat] = Later[Maybe[Nat], lambda n: level_in(n, type_of(n, ctx, t)), Just(i)]


def TypeAgrees[X: Type](ctx: List[Term], t: Term, found: AsType[X, ctx, t]) -> Type:
    match found:
        case IsType(_, i, _, _, _):
            return LevelFound[ctx, t, i]
        case _:
            return Unit


def type_agrees[X: Type](
    norm: Norm[X], ctx: List[Term], t: Term, valid: Valid[ctx], found: Answer[X, ctx, t], ok: Agrees(ctx, t, found),
) -> TypeAgrees(ctx, t, as_type(norm, ctx, t, valid, found)):
    match found:
        case Has(p, dp, _):
            match norm(ctx)(t)(p)(valid)(dp):
                case Inl(Both(_, Pair(k, Both(run, normal)))):
                    match sort_form(p, k, run, normal):
                        case Inl(Pair(i, r)):
                            return combine(
                                lambda n: type_of(n, ctx, t), Just(p), lambda n: lambda x: level_in(n, x), Just(i), ok,
                                maps(lambda n: settle(n, p), Sort(i), sort_level, settled(p, Sort(i), r, NfSort())),
                            )
                        case Inr(_):
                            return Tt()
                case Inr(_):
                    return Tt()
        case _:
            return Tt()


def FunctionAgrees[X: Type](ctx: List[Term], f: Term, found: AsFunction[X, ctx, f]) -> Type:
    match found:
        case IsFunctionType(_, a, b, _, _, _, _):
            return Later[Maybe[And[Term, Term]], lambda n: parts_in(n, type_of(n, ctx, f)), Just(Both(a, b))]
        case _:
            return Unit


def function_agrees[X: Type](
    norm: Norm[X], ctx: List[Term], f: Term, valid: Valid[ctx], found: Answer[X, ctx, f], ok: Agrees(ctx, f, found),
) -> FunctionAgrees(ctx, f, as_function(norm, ctx, f, valid, found)):
    match found:
        case Has(p, dp, _):
            match norm(ctx)(f)(p)(valid)(dp):
                case Inl(Both(_, Pair(k, Both(run, normal)))):
                    # The normal form includes the whole codomain, which determines the answer to an application.
                    match k:
                        case Prod(a, b):
                            return combine(
                                lambda n: type_of(n, ctx, f), Just(p), lambda n: lambda x: parts_in(n, x), Just(Both(a, b)), ok,
                                maps(lambda n: settle(n, p), Prod(a, b), function_parts, settled(p, k, run, normal)),
                            )
                        case _:
                            return Tt()
                case Inr(_):
                    return Tt()
        case _:
            return Tt()


def MotiveAgrees[X: Type](ctx: List[Term], p: Term, found: AsMotive[X, ctx, p]) -> Type:
    match found:
        case IsMotive(i, _):
            return Later[Maybe[Nat], lambda n: motive_in(n, type_of(n, ctx, p)), Just(i)]
        case _:
            return Unit


def motive_agrees[X: Type](
    norm: Norm[X], ctx: List[Term], p: Term, valid: Valid[ctx], found: Answer[X, ctx, p], ok: Agrees(ctx, p, found),
) -> MotiveAgrees(ctx, p, as_motive(norm, ctx, p, valid, found)):
    match found:
        case Has(c, dp, _):
            match norm(ctx)(p)(c)(valid)(dp):
                case Inl(Both(_, Pair(k, Both(run, normal)))):
                    match motive_form(c, k, run, normal):
                        case Inl(IsMotiveForm(i, r)):
                            return combine(
                                lambda n: type_of(n, ctx, p), Just(c), lambda n: lambda x: motive_in(n, x), Just(i), ok,
                                maps(lambda n: settle(n, c), Prod(Num(), Sort(i)), motive_level, settled(
                                    c, Prod(Num(), Sort(i)), r, NfProd(NfNum(), NfSort())
                                )),
                            )
                        case Inr(_):
                            return Tt()
                case Inr(_):
                    return Tt()
        case _:
            return Tt()


# -- positive answers --------------------------------------------------------


def prod_agrees[X: Type](
    ctx: List[Term], a: Term, b: Term, p: Term, i: Nat, dp: Typed[ctx, a, p], r: Pars[p, Sort(i)], left: Least[ctx, a, p],
    right: AsType[X, Cons(a, ctx), b], one: LevelFound[ctx, a, i], two: TypeAgrees(Cons(a, ctx), b, right),
) -> Agrees(ctx, Prod(a, b), prod_answer(ctx, a, b, p, i, dp, r, left, right)):
    match right:
        case IsType(_, j, _, _, _):
            return combine(
                lambda n: level_in(n, type_of(n, ctx, a)), Just(i),
                lambda n: lambda x: prod_kind(x, level_in(n, type_of(n, Cons(a, ctx), b))), Just(Sort(larger(i, j))), one,
                maps(lambda n: level_in(n, type_of(n, Cons(a, ctx), b)), Just(j), lambda y: prod_kind(Just(i), y), two),
            )
        case _:
            return Tt()


def lam_agrees[X: Type](
    ctx: List[Term], a: Term, b: Term, i: Nat, valid: Valid[ctx], da: Typed[ctx, a, Sort(i)], body: Answer[X, Cons(a, ctx), b],
    one: LevelFound[ctx, a, i], two: Agrees(Cons(a, ctx), b, body),
) -> Agrees(ctx, Lam(a, b), lam_answer(ctx, a, b, i, valid, da, body)):
    match body:
        case Has(q, dq, _):
            match type_sort(Cons(a, ctx), b, q, More(i, valid, da), dq):
                case Pair(_, _):
                    return combine(
                        lambda n: level_in(n, type_of(n, ctx, a)), Just(i), lambda n: lambda x: lam_kind(a, x, type_of(n, Cons(a, ctx), b)),
                        Just(Prod(a, q)), one, maps(lambda n: type_of(n, Cons(a, ctx), b), Just(q), lambda y: lam_kind(a, Just(i), y), two),
                    )
        case _:
            return Tt()


def app_agrees[X: Type](
    norm: Norm[X], ctx: List[Term], f: Term, m: Term, valid: Valid[ctx], fn: AsFunction[X, ctx, f], arg: Answer[X, ctx, m],
    one: FunctionAgrees(ctx, f, fn), two: Agrees(ctx, m, arg),
) -> Agrees(ctx, App(f, m), app_answer(norm, ctx, f, m, valid, fn, arg)):
    match fn, arg:
        case (IsFunctionType(_, a, b, _, _, na, _), Has(c, dm, _)):
            match norm(ctx)(m)(c)(valid)(dm):
                case Inl(Both(_, hc)):
                    match fits_decided(c, a, hc, Pair(a, Both(Stay(), na))):
                        case Yes(fits):
                            return combine(
                                lambda n: parts_in(n, type_of(n, ctx, f)), Just(Both(a, b)),
                                lambda n: lambda x: app_kind(n, m, x, type_of(n, ctx, m)), Just(put_in(b, m)), one, combine(
                                    lambda n: type_of(n, ctx, m), Just(c), lambda n: lambda y: app_kind(n, m, Just(Both(a, b)), y),
                                    Just(put_in(b, m)), two, maps(
                                        lambda n: does_fit(settle(n, c), settle(n, a)), True, lambda yes: answer_if(yes, put_in(b, m)),
                                        fits_later(c, a, hc, Pair(a, Both(Stay(), na)), fits),
                                    ),
                                ),
                            )
                        case No(_):
                            return Tt()
                case Inr(_):
                    return Tt()
        case _:
            return Tt()


def succ_agrees[X: Type](
    norm: Norm[X], ctx: List[Term], m: Term, valid: Valid[ctx], found: Answer[X, ctx, m], ok: Agrees(ctx, m, found),
) -> Agrees(ctx, Succ(m), succ_answer(norm, ctx, m, valid, found)):
    match found:
        case Has(p, dp, _):
            match norm(ctx)(m)(p)(valid)(dp):
                case Inl(Both(_, Pair(k, Both(run, normal)))):
                    match num_form(p, k, run, normal):
                        case Inl(r):
                            return combine(
                                lambda n: type_of(n, ctx, m), Just(p), lambda n: lambda x: succ_kind(n, x), Just(Num()), ok,
                                maps(lambda n: settle(n, p), Num(), lambda x: answer_if(is_num(x), Num()), settled(p, Num(), r, NfNum())),
                            )
                        case Inr(_):
                            return Tt()
                case Inr(_):
                    return Tt()
        case _:
            return Tt()


def CheckAgrees[X: Type](ctx: List[Term], t: Term, a: Term, answer: Checked[X, ctx, t, a]) -> Type:
    match answer:
        case Checks(_):
            return Later[Bool, lambda n: fits_in(n, a, type_of(n, ctx, t)), True]
        case _:
            return Unit


def checked_agrees[X: Type](
    norm: Norm[X], ctx: List[Term], t: Term, a: Term, i: Nat, valid: Valid[ctx], da: Typed[ctx, a, Sort(i)],
    found: Answer[X, ctx, t], ok: Agrees(ctx, t, found),
) -> CheckAgrees(ctx, t, a, checked(norm, ctx, t, a, i, valid, da, found)):
    match found:
        case Has(p, dp, _):
            match norm(ctx)(t)(p)(valid)(dp), norm(ctx)(a)(Sort(i))(valid)(da):
                case (Inl(Both(_, hp)), Inl(Both(ha, _))):
                    match fits_decided(p, a, hp, ha):
                        case Yes(fits):
                            return combine(
                                lambda n: type_of(n, ctx, t), Just(p), lambda n: lambda x: fits_in(n, a, x), True, ok,
                                fits_later(p, a, hp, ha, fits),
                            )
                        case No(_):
                            return Tt()
                case _:
                    return Tt()
        case _:
            return Tt()


def both_later(f: Fn[Nat, Bool], g: Fn[Nat, Bool], one: Later[Bool, f, True], two: Later[Bool, g, True]) -> Later[
    Bool, lambda n: band(f(n), g(n)), True
]:
    return combine(f, True, lambda n: lambda x: band(x, g(n)), True, one, two)


def rec_checked_agrees[X: Type](
    ctx: List[Term], p: Term, z: Term, s: Term, k: Term, level: Nat, dp: Typed[ctx, p, Prod(Num(), Sort(level))],
    zero: Checked[X, ctx, z, App(p, Zero())], step: Checked[X, ctx, s, step_type(p)], number: Checked[X, ctx, k, Num()],
    one: Later[Maybe[Nat], lambda n: motive_in(n, type_of(n, ctx, p)), Just(level)],
    two: CheckAgrees(ctx, z, App(p, Zero()), zero), three: CheckAgrees(ctx, s, step_type(p), step), four: CheckAgrees(ctx, k, Num(), number),
) -> Agrees(ctx, Rec(p, z, s, k), rec_checked(ctx, p, z, s, k, level, dp, zero, step, number)):
    match zero, step, number:
        case (Checks(_), Checks(_), Checks(_)):
            at_zero: Fn[Nat, Bool] = lambda n: fits_in(n, App(p, Zero()), type_of(n, ctx, z))
            at_step: Fn[Nat, Bool] = lambda n: fits_in(n, step_type(p), type_of(n, ctx, s))
            at_num: Fn[Nat, Bool] = lambda n: fits_in(n, Num(), type_of(n, ctx, k))
            return combine(
                lambda n: motive_in(n, type_of(n, ctx, p)), Just(level),
                lambda n: lambda x: rec_kind(p, k, x, at_zero(n), at_step(n), at_num(n)), Just(App(p, k)), one, maps(
                    lambda n: band(at_zero(n), band(at_step(n), at_num(n))), True, lambda yes: answer_if(yes, App(p, k)),
                    both_later(at_zero, lambda n: band(at_step(n), at_num(n)), two, both_later(at_step, at_num, three, four)),
                ),
            )
        case _:
            return Tt()


def rec_agrees[X: Type](
    norm: Norm[X], ctx: List[Term], p: Term, z: Term, s: Term, k: Term, valid: Valid[ctx], motive: AsMotive[X, ctx, p],
    zero: Answer[X, ctx, z], step: Answer[X, ctx, s], number: Answer[X, ctx, k],
    one: MotiveAgrees(ctx, p, motive), two: Agrees(ctx, z, zero), three: Agrees(ctx, s, step), four: Agrees(ctx, k, number),
) -> Agrees(ctx, Rec(p, z, s, k), rec_answer(norm, ctx, p, z, s, k, valid, motive, zero, step, number)):
    match motive:
        case IsMotive(i, dp):
            dz = motive_at(ctx, p, Zero(), i, dp, OfZero())
            ds = step_typed(ctx, p, i, dp)
            return rec_checked_agrees(
                ctx, p, z, s, k, i, dp, checked(norm, ctx, z, App(p, Zero()), i, valid, dz, zero),
                checked(norm, ctx, s, step_type(p), i, valid, ds, step), checked(norm, ctx, k, Num(), 0, valid, OfNum(), number), one,
                checked_agrees(norm, ctx, z, App(p, Zero()), i, valid, dz, zero, two),
                checked_agrees(norm, ctx, s, step_type(p), i, valid, ds, step, three),
                checked_agrees(norm, ctx, k, Num(), 0, valid, OfNum(), number, four),
            )
        case _:
            return Tt()


def agrees[X: Type](norm: Norm[X], ctx: List[Term], t: Term, valid: Valid[ctx]) -> Agrees(ctx, t, decide(norm, ctx, t, valid)):
    """Where the decision finds a type, the quick checker eventually finds exactly that type."""
    match t:
        case Var(x):
            match find_place(ctx, x):
                case Yes(Pair(p, at)):
                    return Pair(0, lambda n: lambda ok: place_found(ctx, x, p, at))
                case No(_):
                    return Tt()
        case Sort(i):
            return always(Just(Sort(suc(i))))
        case Prod(a, b):
            match type_agrees(
                norm, ctx, a, valid, decide(norm, ctx, a, valid), agrees(norm, ctx, a, valid)
            ), as_type(norm, ctx, a, valid, decide(norm, ctx, a, valid)):
                case (one, IsType(p, i, dp, r, left)):
                    more = More(i, valid, in_universe(ctx, a, p, i, dp, r))
                    return prod_agrees(
                        ctx, a, b, p, i, dp, r, left, as_type(norm, Cons(a, ctx), b, more, decide(norm, Cons(a, ctx), b, more)), one,
                        type_agrees(norm, Cons(a, ctx), b, more, decide(norm, Cons(a, ctx), b, more), agrees(norm, Cons(a, ctx), b, more)),
                    )
                case _:
                    return Tt()
        case Lam(a, b):
            match type_agrees(
                norm, ctx, a, valid, decide(norm, ctx, a, valid), agrees(norm, ctx, a, valid)
            ), as_type(norm, ctx, a, valid, decide(norm, ctx, a, valid)):
                case (one, IsType(p, i, dp, r, _)):
                    da = in_universe(ctx, a, p, i, dp, r)
                    return lam_agrees(
                        ctx, a, b, i, valid, da, decide(norm, Cons(a, ctx), b, More(i, valid, da)), one,
                        agrees(norm, Cons(a, ctx), b, More(i, valid, da)),
                    )
                case _:
                    return Tt()
        case App(f, m):
            return app_agrees(
                norm, ctx, f, m, valid, as_function(norm, ctx, f, valid, decide(norm, ctx, f, valid)), decide(norm, ctx, m, valid),
                function_agrees(norm, ctx, f, valid, decide(norm, ctx, f, valid), agrees(norm, ctx, f, valid)), agrees(norm, ctx, m, valid),
            )
        case Num():
            return always(Just(Sort(0)))
        case Zero():
            return always(Just(Num()))
        case Succ(m):
            return succ_agrees(norm, ctx, m, valid, decide(norm, ctx, m, valid), agrees(norm, ctx, m, valid))
        case Rec(p, z, s, k):
            return rec_agrees(
                norm, ctx, p, z, s, k, valid, as_motive(norm, ctx, p, valid, decide(norm, ctx, p, valid)), decide(norm, ctx, z, valid),
                decide(norm, ctx, s, valid), decide(norm, ctx, k, valid),
                motive_agrees(norm, ctx, p, valid, decide(norm, ctx, p, valid), agrees(norm, ctx, p, valid)),
                agrees(norm, ctx, z, valid), agrees(norm, ctx, s, valid), agrees(norm, ctx, k, valid),
            )


# -- negative answers and the full comparison -------------------------------


def no_type_found(
    ctx: List[Term], t: Term, valid: Valid[ctx], none: Untyped[ctx, t], fuel: Nat, found: Maybe[Term], e: Eq[type_of(fuel, ctx, t), found],
) -> Eq[found, Nothing()]:
    match found:
        case Nothing():
            return Refl()
        case Just(c):
            bad = none(c)(sound(fuel, ctx, t, c, valid, e))
            return impossible(bad)


def Complete[X: Type](ctx: List[Term], t: Term, refusal: Type, answer: Answer[X, ctx, t]) -> Type:
    match answer:
        case Has(p, _, _):
            return Inferred[ctx, t, p]
        case HasNone(_):
            return Pi[Nat, lambda fuel: Eq[type_of(fuel, ctx, t), Nothing()]]
        case Declined(_):
            return refusal


def complete[X: Type](norm: Norm[X], ctx: List[Term], t: Term, valid: Valid[ctx]) -> Complete(ctx, t, Unit, decide(norm, ctx, t, valid)):
    """A least type from some round onwards, or no answer at any round for an untypable term."""
    match agrees(norm, ctx, t, valid), decide(norm, ctx, t, valid):
        case (later, Has(_, _, _)):
            return later
        case (_, HasNone(none)):
            return lambda n: no_type_found(ctx, t, valid, none, n, type_of(n, ctx, t), Refl())
        case (_, Declined(_)):
            return Tt()


def tower_complete[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], t: Term, valid: Valid[ctx], ok: Small[bound(valid, t), n],
) -> Complete(ctx, t, Empty, decide(in_universes(n, low, tower), ctx, t, valid)):
    """At the input bound the third branch is impossible."""
    match (
        complete(in_universes(n, low, tower), ctx, t, valid), total(n, low, tower, ctx, t, valid, ok),
        decide(in_universes(n, low, tower), ctx, t, valid),
    ):
        case (later, _, Has(_, _, _)):
            return later
        case (never, _, HasNone(_)):
            return never
        case (_, bad, Declined(_)):
            return bad
