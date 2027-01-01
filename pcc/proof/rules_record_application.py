"""Check g q where the argument and domain are indexed by a record.

A family is a type under the field binders. In the one-field instance
its body is Q (box x). Q is arbitrary. A neutral record supplies the
projection of r and a constructor supplies its explicit argument.
"""
from __future__ import annotations
from pcc.proof.prelude import Both, Cons, Eq, Just, Maybe, Nil, Nothing, Pair, Refl, Tt, trans
from pcc.proof.rules_check import Found, as_universe, infer
from pcc.proof.rules_fits import larger
from pcc.proof.rules_quick import declines, erased, in_a_universe, kind, sound
from pcc.proof.rules_record import Declaration, Declare, Member, Pack, Subject, Terms, Value, scope, use, use_typed
from pcc.proof.rules_record_check import check_value, declaration
from pcc.proof.rules_record_equal import Equal, convert, eta
from pcc.proof.rules_record_gap import CONTEXT, valid
from pcc.proof.rules_terms import App, Num, Prod, Sort, Term, Var, Zero, put_in, shift
from pcc.proof.rules_typing import More, OfApp, OfNum, OfProd, OfZero, Typed, Valid, typed_shift
from pcc.proof.runtime import Nat


def apply_equal(
    ctx: Terms, a: Term, types: Terms, readers: Terms, decl: Declaration[ctx, a, types, readers],
    v: Value, w: Value, dw: Member(ctx, a, types, w), e: Equal[readers, v, w],
    b: Term, i: Nat, db: Typed[scope(ctx, types), b, Sort(i)], g: Term, q: Term, result: Term,
    dg: Typed[ctx, g, Prod(use(readers, w, b), result)], dq: Typed[ctx, q, use(readers, v, b)],
) -> Typed[ctx, App(g, q), put_in(result, q)]:
    return OfApp(use(readers, w, b), result, dg, convert(ctx, a, types, readers, decl, v, w, dw, e, b, i, db, q, dq), Refl())


def bindings(ctx: Terms, source: Term, target: Term, result: Term) -> Terms:
    """Introduce q : source and g : (x : target) -> result, in that order."""
    return Cons(shift(Prod(target, result)), Cons(source, ctx))


def introduce(
    ctx: Terms, h: Valid[ctx], source: Term, target: Term, result: Term,
    i: Nat, j: Nat, k: Nat, ds: Typed[ctx, source, Sort(i)], dt: Typed[ctx, target, Sort(j)],
    dr: Typed[Cons(target, ctx), result, Sort(k)],
) -> Valid[bindings(ctx, source, target, result)]:
    return More(larger(j, k), More(i, h, ds), typed_shift(
        ctx, source, Prod(target, result), Sort(larger(j, k)), OfProd(j, k, dt, dr, Refl())
    ))


def opened(ctx: Terms, readers: Terms, v: Value, w: Value, b: Term, result: Term) -> Terms:
    return bindings(ctx, use(readers, v, b), use(readers, w, b), result)


def open_typed(
    ctx: Terms, h: Valid[ctx], a: Term, types: Terms, readers: Terms, decl: Declaration[ctx, a, types, readers],
    v: Value, w: Value, dv: Member(ctx, a, types, v), dw: Member(ctx, a, types, w),
    b: Term, i: Nat, db: Typed[scope(ctx, types), b, Sort(i)], result: Term, j: Nat, dr: Typed[Cons(use(readers, w, b), ctx), result, Sort(j)],
) -> Valid[opened(ctx, readers, v, w, b, result)]:
    return introduce(
        ctx, h, use(readers, v, b), use(readers, w, b), result, i, i, j,
        use_typed(ctx, a, types, readers, decl, v, dv, b, Sort(i), db),
        use_typed(ctx, a, types, readers, decl, w, dw, b, Sort(i), db), dr,
    )


CALL: Term = App(Var(0), Var(1))


def infer_call(
    fuel: Nat, ctx: Terms, h: Valid[ctx], a: Term, types: Terms, readers: Terms,
    v: Value, w: Value, b: Term, result: Term,
) -> Maybe[Found[opened(ctx, readers, v, w, b, result), CALL]]:
    """Check both indices before asking core inference about the application."""
    match declaration(fuel, ctx, h, a, types, readers):
        case Nothing():
            return Nothing()
        case Just(Declare(level, da, size, inner, getters)):
            decl = Declare(level, da, size, inner, getters)
            match (
                check_value(fuel, ctx, h, a, types, readers, decl, v), check_value(fuel, ctx, h, a, types, readers, decl, w),
                as_universe(fuel, scope(ctx, types), b, infer(fuel, scope(ctx, types), b, inner)),
            ):
                case (Just(dv), Just(dw), Just(Pair(i, db))):
                    target = use(readers, w, b)
                    outer = Cons(target, ctx)
                    good = More(i, h, use_typed(ctx, a, types, readers, decl, w, dw, b, Sort(i), db))
                    match as_universe(fuel, outer, result, infer(fuel, outer, result, good)):
                        case Just(Pair(j, dr)):
                            return infer(fuel, opened(ctx, readers, v, w, b, result), CALL, open_typed(
                                ctx, h, a, types, readers, decl, v, w, dv, dw, b, i, db, result, j, dr
                            ))
                        case Nothing():
                            return Nothing()
                case (_, _, _):
                    return Nothing()


# R, get, box, r as in the opaque counterexample, then Q : R -> Sort 0.
FAMILY: Term = Prod(Var(3), Sort(0))
BASE: Terms = Cons(FAMILY, CONTEXT)
CARRIER: Term = Var(4)
TYPES: Terms = Cons(Num(), Nil())
READER: Term = App(Var(4), Var(0))
READERS: Terms = Cons(READER, Nil())
BODY: Term = App(Var(1), App(Var(3), Var(0)))
ORIGINAL: Value = Subject(Var(1))
REBUILT: Value = Pack(Cons(App(Var(3), Var(1)), Nil()))
OTHER: Value = Pack(Cons(Zero(), Nil()))
EXAMPLE: Terms = opened(BASE, READERS, ORIGINAL, REBUILT, BODY, Num())
CONTROL: Terms = opened(BASE, READERS, ORIGINAL, OTHER, BODY, Num())


def base() -> Valid[BASE]:
    return More(1, valid(), in_a_universe(0, CONTEXT, FAMILY, 1, valid(), Refl()))


def box() -> Declaration[BASE, CARRIER, TYPES, READERS]:
    carrier = in_a_universe(0, BASE, CARRIER, 0, base(), Refl())
    x = sound(0, Cons(CARRIER, BASE), READER, Num(), More(0, base(), carrier), Refl())
    return Declare(0, carrier, Tt(), More(0, base(), OfNum()), Both(x, Tt()))


def one_field() -> Equal[READERS, ORIGINAL, REBUILT]:
    return eta(READERS, ORIGINAL)


def checked_context(w: Value, dw: Member(BASE, CARRIER, TYPES, w)) -> Valid[opened(BASE, READERS, ORIGINAL, w, BODY, Num())]:
    return open_typed(
        BASE, base(), CARRIER, TYPES, READERS, box(), ORIGINAL, w,
        sound(0, BASE, Var(1), CARRIER, base(), Refl()), dw,
        BODY, 0, in_a_universe(0, scope(BASE, TYPES), BODY, 0, More(0, base(), OfNum()), Refl()), Num(), 0, OfNum(),
    )


def example() -> Valid[EXAMPLE]:
    return checked_context(REBUILT, Both(sound(0, BASE, App(Var(3), Var(1)), Num(), base(), Refl()), Tt()))


def control() -> Valid[CONTROL]:
    return checked_context(OTHER, Both(OfZero(), Tt()))


def application() -> Typed[EXAMPLE, CALL, Num()]:
    return sound(0, EXAMPLE, CALL, Num(), example(), Refl())


def inferred() -> Eq[kind(infer(0, EXAMPLE, CALL, example())), Just(Num())]:
    return trans(erased(0, EXAMPLE, CALL, example()), Refl())


def different_index() -> Eq[kind(infer(0, CONTROL, CALL, control())), Nothing()]:
    return declines(0, CONTROL, CALL, control(), Refl())


def accepted() -> Eq[kind(infer_call(0, BASE, base(), CARRIER, TYPES, READERS, ORIGINAL, REBUILT, BODY, Num())), Just(Num())]:
    return Refl()


def refused() -> Eq[kind(infer_call(0, BASE, base(), CARRIER, TYPES, READERS, ORIGINAL, OTHER, BODY, Num())), Nothing()]:
    return Refl()
