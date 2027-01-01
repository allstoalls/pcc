"""The checker of ``rules_check`` without the derivations.

``infer`` of ``rules_check`` answers with a type and the proof that the term has
it, and building that proof is most of its work: every conversion carries the
evidence that its type is a type. ``type_of`` makes the same search and answers
with the type alone.

``erased`` says that the two agree: the type ``type_of`` answers is the type
``infer`` answers, and one declines exactly when the other does. So ``sound``
holds, a type that ``type_of`` answers is a type of the term, although
``type_of`` never builds the derivation.
"""
from __future__ import annotations
from pcc.proof.prelude import And, Both, Cons, Eq, Exists, Just, List, Maybe, Nil, Nothing, Pair, Refl, band, cong, trans
from pcc.proof.rules_check import (
    Found, Function, IsFunction, Motive, Universe, apply_to, as_function, as_motive, as_universe, close_lam, close_prod, close_rec, close_succ,
    find_fits, find_short, fits_equal, has_type, infer, lookup, read_function, read_motive, read_number, read_universe, same_nat, same_term, settle,
    settled_fits, settles,
)
from pcc.proof.rules_fits import Fits, larger
from pcc.proof.rules_reduction import Pars
from pcc.proof.rules_short import short
from pcc.proof.rules_terms import App, Lam, Num, Prod, Rec, Sort, Succ, Term, Var, Zero, put_in, shift, step_type
from pcc.proof.rules_typing import At, More, OfNum, OfZero, Typed, Valid, motive_at, step_typed, type_sort
from pcc.proof.runtime import Bool, Level, Nat, Type, impossible, suc


# -- the tests, answering yes or no ------------------------------------------


def nat_same(n: Nat, m: Nat) -> Bool:
    match n, m:
        case (0, 0):
            return True
        case (0, _):
            return False
        case (_, 0):
            return False
        case (_, _):
            return nat_same(n - 1, m - 1)


def term_same(t: Term, u: Term) -> Bool:
    match t, u:
        case (Var(x), Var(y)):
            return nat_same(x, y)
        case (Sort(x), Sort(y)):
            return nat_same(x, y)
        case (Prod(a, b), Prod(c, d)):
            return band(term_same(a, c), term_same(b, d))
        case (Lam(a, b), Lam(c, d)):
            return band(term_same(a, c), term_same(b, d))
        case (App(a, b), App(c, d)):
            return band(term_same(a, c), term_same(b, d))
        case (Num(), Num()):
            return True
        case (Zero(), Zero()):
            return True
        case (Succ(a), Succ(b)):
            return term_same(a, b)
        case (Rec(a, b, c, d), Rec(a1, b1, c1, d1)):
            return band(term_same(a, a1), band(term_same(b, b1), band(term_same(c, c1), term_same(d, d1))))
        case (_, _):
            return False


def short_fits(t: Term, u: Term) -> Bool:
    """Compare two shortened types without constructing a fitting proof."""
    match t, u:
        case (Sort(n), Sort(m)):
            return nat_same(larger(n, m), m)
        case (Prod(a, b), Prod(c, d)):
            return band(term_same(a, c), short_fits(b, d))
        case (_, _):
            return term_same(t, u)


def does_fit(t: Term, u: Term) -> Bool:
    return short_fits(short(t), short(u))


# -- the steps of the search, on types alone ---------------------------------


def shifted(found: Maybe[Term]) -> Maybe[Term]:
    match found:
        case Just(b):
            return Just(shift(b))
        case Nothing():
            return Nothing()


def place(ctx: List[Term], x: Nat) -> Maybe[Term]:
    """The type of a variable: ``lookup`` without the proof."""
    match ctx, x:
        case (Nil(), _):
            return Nothing()
        case (Cons(b, _), 0):
            return Just(shift(b))
        case (Cons(_, rest), _):
            return shifted(place(rest, x - 1))


def answer_if(yes: Bool, c: Term) -> Maybe[Term]:
    match yes:
        case True:
            return Just(c)
        case False:
            return Nothing()


def sort_level(k: Term) -> Maybe[Nat]:
    match k:
        case Sort(n):
            return Just(n)
        case _:
            return Nothing()


def level_in(fuel: Nat, found: Maybe[Term]) -> Maybe[Nat]:
    match found:
        case Just(c):
            return sort_level(settle(fuel, c))
        case Nothing():
            return Nothing()


def function_parts(k: Term) -> Maybe[And[Term, Term]]:
    match k:
        case Prod(a, b):
            return Just(Both(a, b))
        case _:
            return Nothing()


def parts_in(fuel: Nat, found: Maybe[Term]) -> Maybe[And[Term, Term]]:
    match found:
        case Just(c):
            return function_parts(settle(fuel, c))
        case Nothing():
            return Nothing()


def motive_level(k: Term) -> Maybe[Nat]:
    match k:
        case Prod(Num(), Sort(level)):
            return Just(level)
        case _:
            return Nothing()


def motive_in(fuel: Nat, found: Maybe[Term]) -> Maybe[Nat]:
    match found:
        case Just(c):
            return motive_level(settle(fuel, c))
        case Nothing():
            return Nothing()


def is_num(k: Term) -> Bool:
    match k:
        case Num():
            return True
        case _:
            return False


def fits_in(fuel: Nat, a: Term, found: Maybe[Term]) -> Bool:
    """Whether the type that was found fits the one that is asked for."""
    match found:
        case Just(c):
            return does_fit(settle(fuel, c), settle(fuel, a))
        case Nothing():
            return False


def prod_kind(left: Maybe[Nat], right: Maybe[Nat]) -> Maybe[Term]:
    match left:
        case Just(i):
            match right:
                case Just(j):
                    return Just(Sort(larger(i, j)))
                case Nothing():
                    return Nothing()
        case Nothing():
            return Nothing()


def lam_kind(a: Term, left: Maybe[Nat], body: Maybe[Term]) -> Maybe[Term]:
    match left:
        case Just(_):
            match body:
                case Just(c):
                    return Just(Prod(a, c))
                case Nothing():
                    return Nothing()
        case Nothing():
            return Nothing()


def app_kind(fuel: Nat, m: Term, fn: Maybe[And[Term, Term]], arg: Maybe[Term]) -> Maybe[Term]:
    match fn:
        case Just(Both(a, b)):
            match arg:
                case Just(c):
                    return answer_if(does_fit(settle(fuel, c), settle(fuel, a)), put_in(b, m))
                case Nothing():
                    return Nothing()
        case Nothing():
            return Nothing()


def succ_kind(fuel: Nat, found: Maybe[Term]) -> Maybe[Term]:
    match found:
        case Just(c):
            return answer_if(is_num(settle(fuel, c)), Num())
        case Nothing():
            return Nothing()


def rec_kind(p: Term, n: Term, motive: Maybe[Nat], zero: Bool, step: Bool, number: Bool) -> Maybe[Term]:
    match motive:
        case Just(_):
            return answer_if(band(zero, band(step, number)), App(p, n))
        case Nothing():
            return Nothing()


def type_of(fuel: Nat, ctx: List[Term], t: Term) -> Maybe[Term]:
    """A type of ``t``, if ``fuel`` rounds of reduction show one: ``infer`` without the derivation."""
    match t:
        case Var(x):
            return place(ctx, x)
        case Sort(n):
            return Just(Sort(suc(n)))
        case Prod(a, b):
            return prod_kind(level_in(fuel, type_of(fuel, ctx, a)), level_in(fuel, type_of(fuel, Cons(a, ctx), b)))
        case Lam(a, b):
            return lam_kind(a, level_in(fuel, type_of(fuel, ctx, a)), type_of(fuel, Cons(a, ctx), b))
        case App(f, a):
            return app_kind(fuel, a, parts_in(fuel, type_of(fuel, ctx, f)), type_of(fuel, ctx, a))
        case Num():
            return Just(Sort(0))
        case Zero():
            return Just(Num())
        case Succ(n):
            return succ_kind(fuel, type_of(fuel, ctx, n))
        case Rec(p, z, s, n):
            return rec_kind(
                p, n, motive_in(fuel, type_of(fuel, ctx, p)), fits_in(fuel, App(p, Zero()), type_of(fuel, ctx, z)),
                fits_in(fuel, step_type(p), type_of(fuel, ctx, s)), fits_in(fuel, Num(), type_of(fuel, ctx, n)),
            )


# -- what the answers of rules_check say, without their proofs ---------------


def is_just[u: Level, A: Type[u]](x: Maybe[A]) -> Bool:
    match x:
        case Just(_):
            return True
        case Nothing():
            return False


def kind[ctx: List[Term], t: Term](found: Maybe[Found[ctx, t]]) -> Maybe[Term]:
    match found:
        case Just(Pair(c, _)):
            return Just(c)
        case Nothing():
            return Nothing()


def level_of[ctx: List[Term], t: Term](found: Maybe[Universe[ctx, t]]) -> Maybe[Nat]:
    match found:
        case Just(Pair(n, _)):
            return Just(n)
        case Nothing():
            return Nothing()


def parts_of[ctx: List[Term], t: Term](found: Maybe[Function[ctx, t]]) -> Maybe[And[Term, Term]]:
    match found:
        case Just(IsFunction(a, b, _)):
            return Just(Both(a, b))
        case Nothing():
            return Nothing()


def motive_of[ctx: List[Term], p: Term](found: Maybe[Motive[ctx, p]]) -> Maybe[Nat]:
    match found:
        case Just(Pair(level, _)):
            return Just(level)
        case Nothing():
            return Nothing()


def found_at[ctx: List[Term], x: Nat](found: Maybe[Exists[Term, lambda a: At[ctx, x, a]]]) -> Maybe[Term]:
    match found:
        case Just(Pair(a, _)):
            return Just(a)
        case Nothing():
            return Nothing()


# -- the tests agree ---------------------------------------------------------


def bands[a: Bool, a1: Bool, b: Bool, b1: Bool](p: Eq[a, a1], q: Eq[b, b1]) -> Eq[band(a, b), band(a1, b1)]:
    match p, q:
        case (Refl(), Refl()):
            return Refl()


def nat_same_is(n: Nat, m: Nat) -> Eq[is_just(same_nat(n, m)), nat_same(n, m)]:
    match n, m:
        case (0, 0):
            return Refl()
        case (0, _):
            return Refl()
        case (_, 0):
            return Refl()
        case (_, _):
            e = nat_same_is(n - 1, m - 1)
            match same_nat(n - 1, m - 1):
                case Just(_):
                    return e
                case Nothing():
                    return e


def term_same_is(t: Term, u: Term) -> Eq[is_just(same_term(t, u)), term_same(t, u)]:
    match t, u:
        case (Var(x), Var(y)):
            e = nat_same_is(x, y)
            match same_nat(x, y):
                case Just(_):
                    return e
                case Nothing():
                    return e
        case (Sort(x), Sort(y)):
            e = nat_same_is(x, y)
            match same_nat(x, y):
                case Just(_):
                    return e
                case Nothing():
                    return e
        case (Prod(a, b), Prod(c, d)):
            left = term_same_is(a, c)
            right = term_same_is(b, d)
            match same_term(a, c), same_term(b, d):
                case (Just(_), Just(_)):
                    return bands(left, right)
                case (_, _):
                    return bands(left, right)
        case (Lam(a, b), Lam(c, d)):
            left = term_same_is(a, c)
            right = term_same_is(b, d)
            match same_term(a, c), same_term(b, d):
                case (Just(_), Just(_)):
                    return bands(left, right)
                case (_, _):
                    return bands(left, right)
        case (App(a, b), App(c, d)):
            left = term_same_is(a, c)
            right = term_same_is(b, d)
            match same_term(a, c), same_term(b, d):
                case (Just(_), Just(_)):
                    return bands(left, right)
                case (_, _):
                    return bands(left, right)
        case (Num(), Num()):
            return Refl()
        case (Zero(), Zero()):
            return Refl()
        case (Succ(a), Succ(b)):
            e = term_same_is(a, b)
            match same_term(a, b):
                case Just(_):
                    return e
                case Nothing():
                    return e
        case (Rec(a, b, c, d), Rec(a1, b1, c1, d1)):
            one = term_same_is(a, a1)
            two = term_same_is(b, b1)
            three = term_same_is(c, c1)
            four = term_same_is(d, d1)
            match same_term(a, a1), same_term(b, b1), same_term(c, c1), same_term(d, d1):
                case (Just(_), Just(_), Just(_), Just(_)):
                    return bands(one, bands(two, bands(three, four)))
                case (_, _, _, _):
                    return bands(one, bands(two, bands(three, four)))
        case (_, _):
            return Refl()


def fits_equal_is(t: Term, u: Term, same: Maybe[Eq[t, u]]) -> Eq[is_just(fits_equal(t, u, same)), is_just(same)]:
    match same:
        case Just(_):
            return Refl()
        case Nothing():
            return Refl()


def short_fits_is(t: Term, u: Term) -> Eq[is_just(find_short(t, u)), short_fits(t, u)]:
    match t, u:
        case (Sort(n), Sort(m)):
            e = nat_same_is(larger(n, m), m)
            match same_nat(larger(n, m), m):
                case Just(_):
                    return e
                case Nothing():
                    return e
        case (Prod(a, b), Prod(c, d)):
            left = term_same_is(a, c)
            right = short_fits_is(b, d)
            match same_term(a, c), find_short(b, d):
                case (Just(_), Just(_)):
                    return bands(left, right)
                case (_, _):
                    return bands(left, right)
        case (_, _):
            return trans(fits_equal_is(t, u, same_term(t, u)), term_same_is(t, u))


def does_fit_is(t: Term, u: Term) -> Eq[is_just(find_fits(t, u)), does_fit(t, u)]:
    e = short_fits_is(short(t), short(u))
    match find_short(short(t), short(u)):
        case Just(_):
            return e
        case Nothing():
            return e


def settled_fits_is(
    t: Term, u: Term, k: Term, j: Term, left: Pars[t, k], right: Pars[u, j], found: Maybe[Fits[k, j]],
) -> Eq[is_just(settled_fits(t, u, k, j, left, right, found)), is_just(found)]:
    match found:
        case Just(_):
            return Refl()
        case Nothing():
            return Refl()


def fits_is(fuel: Nat, c: Term, a: Term) -> Eq[
    is_just(settled_fits(c, a, settle(fuel, c), settle(fuel, a), settles(fuel, c), settles(fuel, a), find_fits(settle(fuel, c), settle(fuel, a)))),
    does_fit(settle(fuel, c), settle(fuel, a)),
]:
    return trans(
        settled_fits_is(c, a, settle(fuel, c), settle(fuel, a), settles(fuel, c), settles(fuel, a), find_fits(settle(fuel, c), settle(fuel, a))),
        does_fit_is(settle(fuel, c), settle(fuel, a)),
    )


# -- the steps agree ---------------------------------------------------------


def place_is(ctx: List[Term], x: Nat) -> Eq[found_at(lookup(ctx, x)), place(ctx, x)]:
    match ctx, x:
        case (Nil(), _):
            return Refl()
        case (Cons(_, _), 0):
            return Refl()
        case (Cons(_, rest), _):
            e = place_is(rest, x - 1)
            match lookup(rest, x - 1):
                case Just(Pair(_, _)):
                    return cong(shifted, e)
                case Nothing():
                    return cong(shifted, e)


def read_universe_is(ctx: List[Term], t: Term, c: Term, k: Term, r: Pars[c, k], d: Typed[ctx, t, c]) -> Eq[
    level_of(read_universe(ctx, t, c, k, r, d)), sort_level(k)
]:
    match k:
        case Sort(_):
            return Refl()
        case _:
            return Refl()


def as_universe_is(fuel: Nat, ctx: List[Term], t: Term, found: Maybe[Found[ctx, t]]) -> Eq[
    level_of(as_universe(fuel, ctx, t, found)), level_in(fuel, kind(found))
]:
    match found:
        case Just(Pair(c, d)):
            return read_universe_is(ctx, t, c, settle(fuel, c), settles(fuel, c), d)
        case Nothing():
            return Refl()


def read_function_is(ctx: List[Term], t: Term, c: Term, k: Term, valid: Valid[ctx], r: Pars[c, k], d: Typed[ctx, t, c]) -> Eq[
    parts_of(read_function(ctx, t, c, k, valid, r, d)), function_parts(k)
]:
    match k:
        case Prod(_, _):
            return Refl()
        case _:
            return Refl()


def as_function_is(fuel: Nat, ctx: List[Term], t: Term, valid: Valid[ctx], found: Maybe[Found[ctx, t]]) -> Eq[
    parts_of(as_function(fuel, ctx, t, valid, found)), parts_in(fuel, kind(found))
]:
    match found:
        case Just(Pair(c, d)):
            return read_function_is(ctx, t, c, settle(fuel, c), valid, settles(fuel, c), d)
        case Nothing():
            return Refl()


def read_motive_is(ctx: List[Term], p: Term, c: Term, k: Term, valid: Valid[ctx], r: Pars[c, k], d: Typed[ctx, p, c]) -> Eq[
    motive_of(read_motive(ctx, p, c, k, valid, r, d)), motive_level(k)
]:
    match k:
        case Prod(Num(), Sort(_)):
            return Refl()
        case _:
            return Refl()


def as_motive_is(fuel: Nat, ctx: List[Term], p: Term, valid: Valid[ctx], found: Maybe[Found[ctx, p]]) -> Eq[
    motive_of(as_motive(fuel, ctx, p, valid, found)), motive_in(fuel, kind(found))
]:
    match found:
        case Just(Pair(c, d)):
            return read_motive_is(ctx, p, c, settle(fuel, c), valid, settles(fuel, c), d)
        case Nothing():
            return Refl()


def read_number_is(ctx: List[Term], t: Term, c: Term, k: Term, r: Pars[c, k], d: Typed[ctx, t, c]) -> Eq[
    is_just(read_number(ctx, t, c, k, r, d)), is_num(k)
]:
    match k:
        case Num():
            return Refl()
        case _:
            return Refl()


def close_prod_is(ctx: List[Term], a: Term, b: Term, i: Nat, da: Typed[ctx, a, Sort(i)], body: Maybe[Universe[Cons(a, ctx), b]]) -> Eq[
    kind(close_prod(ctx, a, b, i, da, body)), prod_kind(Just(i), level_of(body))
]:
    match body:
        case Just(Pair(_, _)):
            return Refl()
        case Nothing():
            return Refl()


def close_lam_is(
    ctx: List[Term], a: Term, b: Term, i: Nat, valid: Valid[ctx], da: Typed[ctx, a, Sort(i)], body: Maybe[Found[Cons(a, ctx), b]],
) -> Eq[kind(close_lam(ctx, a, b, i, valid, da, body)), lam_kind(a, Just(i), kind(body))]:
    match body:
        case Just(Pair(c, db)):
            match type_sort(Cons(a, ctx), b, c, More(i, valid, da), db):
                case Pair(_, _):
                    return Refl()
        case Nothing():
            return Refl()


def apply_to_is(
    fuel: Nat, ctx: List[Term], f: Term, m: Term, valid: Valid[ctx], fn: Maybe[Function[ctx, f]], arg: Maybe[Found[ctx, m]],
) -> Eq[kind(apply_to(fuel, ctx, f, m, valid, fn, arg)), app_kind(fuel, m, parts_of(fn), kind(arg))]:
    match fn, arg:
        case (Just(IsFunction(a, b, _)), Just(Pair(c, _))):
            e = fits_is(fuel, c, a)
            match settled_fits(c, a, settle(fuel, c), settle(fuel, a), settles(fuel, c), settles(fuel, a), find_fits(settle(fuel, c), settle(fuel, a))):
                case Just(_):
                    return cong(lambda x: answer_if(x, put_in(b, m)), e)
                case Nothing():
                    return cong(lambda x: answer_if(x, put_in(b, m)), e)
        case (Just(IsFunction(_, _, _)), Nothing()):
            return Refl()
        case (Nothing(), Just(Pair(_, _))):
            return Refl()
        case (Nothing(), Nothing()):
            return Refl()


def close_succ_is(fuel: Nat, ctx: List[Term], n: Term, found: Maybe[Found[ctx, n]]) -> Eq[
    kind(close_succ(fuel, ctx, n, found)), succ_kind(fuel, kind(found))
]:
    match found:
        case Just(Pair(c, d)):
            e = read_number_is(ctx, n, c, settle(fuel, c), settles(fuel, c), d)
            match read_number(ctx, n, c, settle(fuel, c), settles(fuel, c), d):
                case Just(_):
                    return cong(lambda x: answer_if(x, Num()), e)
                case Nothing():
                    return cong(lambda x: answer_if(x, Num()), e)
        case Nothing():
            return Refl()


def has_type_is(fuel: Nat, ctx: List[Term], t: Term, a: Term, n: Nat, da: Typed[ctx, a, Sort(n)], found: Maybe[Found[ctx, t]]) -> Eq[
    is_just(has_type(fuel, ctx, t, a, n, da, found)), fits_in(fuel, a, kind(found))
]:
    match found:
        case Just(Pair(c, _)):
            e = fits_is(fuel, c, a)
            match settled_fits(c, a, settle(fuel, c), settle(fuel, a), settles(fuel, c), settles(fuel, a), find_fits(settle(fuel, c), settle(fuel, a))):
                case Just(_):
                    return e
                case Nothing():
                    return e
        case Nothing():
            return Refl()


def close_rec_is(
    ctx: List[Term], p: Term, z: Term, s: Term, n: Term, level: Nat, dp: Typed[ctx, p, Prod(Num(), Sort(level))],
    zero: Maybe[Typed[ctx, z, App(p, Zero())]], step: Maybe[Typed[ctx, s, step_type(p)]], number: Maybe[Typed[ctx, n, Num()]],
) -> Eq[kind(close_rec(ctx, p, z, s, n, level, dp, zero, step, number)), rec_kind(p, n, Just(level), is_just(zero), is_just(step), is_just(number))]:
    match zero, step, number:
        case (Just(_), Just(_), Just(_)):
            return Refl()
        case (_, _, _):
            return Refl()


def prod_kinds[l: Maybe[Nat], l1: Maybe[Nat], r: Maybe[Nat], r1: Maybe[Nat]](p: Eq[l, l1], q: Eq[r, r1]) -> Eq[prod_kind(l, r), prod_kind(l1, r1)]:
    match p, q:
        case (Refl(), Refl()):
            return Refl()


def lam_kinds[l: Maybe[Nat], l1: Maybe[Nat], r: Maybe[Term], r1: Maybe[Term]](a: Term, p: Eq[l, l1], q: Eq[r, r1]) -> Eq[
    lam_kind(a, l, r), lam_kind(a, l1, r1)
]:
    match p, q:
        case (Refl(), Refl()):
            return Refl()


def app_kinds[l: Maybe[And[Term, Term]], l1: Maybe[And[Term, Term]], r: Maybe[Term], r1: Maybe[Term]](
    fuel: Nat, m: Term, p: Eq[l, l1], q: Eq[r, r1],
) -> Eq[app_kind(fuel, m, l, r), app_kind(fuel, m, l1, r1)]:
    match p, q:
        case (Refl(), Refl()):
            return Refl()


def rec_kinds[m: Maybe[Nat], m1: Maybe[Nat], a: Bool, a1: Bool, b: Bool, b1: Bool, c: Bool, c1: Bool](
    p: Term, n: Term, motive: Eq[m, m1], zero: Eq[a, a1], step: Eq[b, b1], number: Eq[c, c1],
) -> Eq[rec_kind(p, n, m, a, b, c), rec_kind(p, n, m1, a1, b1, c1)]:
    match motive, zero, step, number:
        case (Refl(), Refl(), Refl(), Refl()):
            return Refl()


# -- the two checkers agree --------------------------------------------------


def erased(fuel: Nat, ctx: List[Term], t: Term, valid: Valid[ctx]) -> Eq[kind(infer(fuel, ctx, t, valid)), type_of(fuel, ctx, t)]:
    """``type_of`` answers the type that ``infer`` answers, and declines when it declines."""
    match t:
        case Var(x):
            e = place_is(ctx, x)
            match lookup(ctx, x):
                case Just(Pair(_, _)):
                    return e
                case Nothing():
                    return e
        case Sort(_):
            return Refl()
        case Prod(a, b):
            left = trans(as_universe_is(fuel, ctx, a, infer(fuel, ctx, a, valid)), cong(lambda x: level_in(fuel, x), erased(fuel, ctx, a, valid)))
            match as_universe(fuel, ctx, a, infer(fuel, ctx, a, valid)):
                case Just(Pair(i, da)):
                    right = trans(
                        as_universe_is(fuel, Cons(a, ctx), b, infer(fuel, Cons(a, ctx), b, More(i, valid, da))),
                        cong(lambda x: level_in(fuel, x), erased(fuel, Cons(a, ctx), b, More(i, valid, da))),
                    )
                    return trans(
                        close_prod_is(ctx, a, b, i, da, as_universe(fuel, Cons(a, ctx), b, infer(fuel, Cons(a, ctx), b, More(i, valid, da)))),
                        prod_kinds(left, right),
                    )
                case Nothing():
                    return cong(lambda x: prod_kind(x, level_in(fuel, type_of(fuel, Cons(a, ctx), b))), left)
        case Lam(a, b):
            left = trans(as_universe_is(fuel, ctx, a, infer(fuel, ctx, a, valid)), cong(lambda x: level_in(fuel, x), erased(fuel, ctx, a, valid)))
            match as_universe(fuel, ctx, a, infer(fuel, ctx, a, valid)):
                case Just(Pair(i, da)):
                    return trans(
                        close_lam_is(ctx, a, b, i, valid, da, infer(fuel, Cons(a, ctx), b, More(i, valid, da))),
                        lam_kinds(a, left, erased(fuel, Cons(a, ctx), b, More(i, valid, da))),
                    )
                case Nothing():
                    return cong(lambda x: lam_kind(a, x, type_of(fuel, Cons(a, ctx), b)), left)
        case App(f, a):
            return trans(
                apply_to_is(fuel, ctx, f, a, valid, as_function(fuel, ctx, f, valid, infer(fuel, ctx, f, valid)), infer(fuel, ctx, a, valid)),
                app_kinds(
                    fuel, a,
                    trans(as_function_is(fuel, ctx, f, valid, infer(fuel, ctx, f, valid)), cong(lambda x: parts_in(fuel, x), erased(fuel, ctx, f, valid))),
                    erased(fuel, ctx, a, valid),
                ),
            )
        case Num():
            return Refl()
        case Zero():
            return Refl()
        case Succ(n):
            return trans(close_succ_is(fuel, ctx, n, infer(fuel, ctx, n, valid)), cong(lambda x: succ_kind(fuel, x), erased(fuel, ctx, n, valid)))
        case Rec(p, z, s, n):
            motive = trans(as_motive_is(fuel, ctx, p, valid, infer(fuel, ctx, p, valid)), cong(lambda x: motive_in(fuel, x), erased(fuel, ctx, p, valid)))
            match as_motive(fuel, ctx, p, valid, infer(fuel, ctx, p, valid)):
                case Just(Pair(level, dp)):
                    return trans(
                        close_rec_is(
                            ctx, p, z, s, n, level, dp,
                            has_type(fuel, ctx, z, App(p, Zero()), level, motive_at(ctx, p, Zero(), level, dp, OfZero()), infer(fuel, ctx, z, valid)),
                            has_type(fuel, ctx, s, step_type(p), level, step_typed(ctx, p, level, dp), infer(fuel, ctx, s, valid)),
                            has_type(fuel, ctx, n, Num(), 0, OfNum(), infer(fuel, ctx, n, valid)),
                        ),
                        rec_kinds(
                            p, n, motive,
                            trans(
                                has_type_is(fuel, ctx, z, App(p, Zero()), level, motive_at(ctx, p, Zero(), level, dp, OfZero()), infer(fuel, ctx, z, valid)),
                                cong(lambda x: fits_in(fuel, App(p, Zero()), x), erased(fuel, ctx, z, valid)),
                            ),
                            trans(
                                has_type_is(fuel, ctx, s, step_type(p), level, step_typed(ctx, p, level, dp), infer(fuel, ctx, s, valid)),
                                cong(lambda x: fits_in(fuel, step_type(p), x), erased(fuel, ctx, s, valid)),
                            ),
                            trans(
                                has_type_is(fuel, ctx, n, Num(), 0, OfNum(), infer(fuel, ctx, n, valid)),
                                cong(lambda x: fits_in(fuel, Num(), x), erased(fuel, ctx, n, valid)),
                            ),
                        ),
                    )
                case Nothing():
                    return cong(
                        lambda x: rec_kind(
                            p, n, x, fits_in(fuel, App(p, Zero()), type_of(fuel, ctx, z)), fits_in(fuel, step_type(p), type_of(fuel, ctx, s)),
                            fits_in(fuel, Num(), type_of(fuel, ctx, n)),
                        ),
                        motive,
                    )


# -- so the quick answers are right ------------------------------------------


def answered[ctx: List[Term], t: Term](c: Term, found: Maybe[Found[ctx, t]], e: Eq[kind(found), Just(c)]) -> Typed[ctx, t, c]:
    match found:
        case Just(Pair(_, d)):
            match e:
                case Refl():
                    return d
        case Nothing():
            return impossible(e)


def in_universe_answered[ctx: List[Term], t: Term](n: Nat, found: Maybe[Universe[ctx, t]], e: Eq[level_of(found), Just(n)]) -> Typed[ctx, t, Sort(n)]:
    match found:
        case Just(Pair(_, d)):
            match e:
                case Refl():
                    return d
        case Nothing():
            return impossible(e)


def from_just[u: Level, A: Type[u]](x: Maybe[A], e: Eq[is_just(x), True]) -> A:
    match x:
        case Just(value):
            return value
        case Nothing():
            return impossible(e)


def sound(fuel: Nat, ctx: List[Term], t: Term, c: Term, valid: Valid[ctx], e: Eq[type_of(fuel, ctx, t), Just(c)]) -> Typed[ctx, t, c]:
    """A type that ``type_of`` answers is a type of the term."""
    return answered(c, infer(fuel, ctx, t, valid), trans(erased(fuel, ctx, t, valid), e))


def declines(fuel: Nat, ctx: List[Term], t: Term, valid: Valid[ctx], e: Eq[type_of(fuel, ctx, t), Nothing()]) -> Eq[kind(infer(fuel, ctx, t, valid)), Nothing()]:
    """Where ``type_of`` declines, ``infer`` finds nothing either."""
    return trans(erased(fuel, ctx, t, valid), e)


def in_a_universe(
    fuel: Nat, ctx: List[Term], a: Term, n: Nat, valid: Valid[ctx], e: Eq[level_in(fuel, type_of(fuel, ctx, a)), Just(n)],
) -> Typed[ctx, a, Sort(n)]:
    """A term whose quick type reduces to a universe is a type in that universe."""
    return in_universe_answered(
        n, as_universe(fuel, ctx, a, infer(fuel, ctx, a, valid)),
        trans(as_universe_is(fuel, ctx, a, infer(fuel, ctx, a, valid)), trans(cong(lambda x: level_in(fuel, x), erased(fuel, ctx, a, valid)), e)),
    )


def checked(
    fuel: Nat, ctx: List[Term], t: Term, a: Term, n: Nat, valid: Valid[ctx],
    type_: Eq[level_in(fuel, type_of(fuel, ctx, a)), Just(n)], fits: Eq[fits_in(fuel, a, type_of(fuel, ctx, t)), True],
) -> Typed[ctx, t, a]:
    """What the quick checker accepts as a member of ``a`` is one."""
    return from_just(
        has_type(fuel, ctx, t, a, n, in_a_universe(fuel, ctx, a, n, valid, type_), infer(fuel, ctx, t, valid)),
        trans(
            has_type_is(fuel, ctx, t, a, n, in_a_universe(fuel, ctx, a, n, valid, type_), infer(fuel, ctx, t, valid)),
            trans(cong(lambda x: fits_in(fuel, a, x), erased(fuel, ctx, t, valid)), fits),
        ),
    )
