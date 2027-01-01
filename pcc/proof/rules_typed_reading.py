"""Total inspection of a well-typed field in a replayed frame.

Only normalization is requested from outside the inspection. The
requests carry typing evidence. Nested descent is by the cost of the
normal domain. An earlier family's dependent kind is the least type
of the application prefix, not an independently supplied telescope.
"""
from __future__ import annotations

from pcc.proof.prelude import (
    Both, Cons, Empty, Eq, Exists, Inl, Inr, Just, Nil, Pair, Refl, Tt, Unit, absurd, subst as transport, sym,
)
from pcc.proof.arithmetic import band_right
from pcc.proof.rules_check import Least, app_least, argument, as_function_type, var_type
from pcc.proof.rules_decide import prod_normal
from pcc.proof.rules_extensional import turn
from pcc.proof.rules_falsity import AppPart, IsAt, IsSort, app_parts, prod_type, var_place
from pcc.proof.rules_fits import Equivalent, Small, alike_fits, larger, one_less, prod_fits, prod_fits_no_sort, sort_fits_no_prod, small_same, small_then
from pcc.proof.rules_kind_prefix import Correct, Counted, Prefix, consume, enter, reduced
from pcc.proof.rules_normal import Halts, Normal
from pcc.proof.rules_observe import (
    Absent, Application, Arrow, Blocked, Bound, Done, Forbidden, Frame, Head, Local, Named, Nested, Next, Observation,
    Occupied, Prior, Recursive, Reduced, Role, Sibling, Slot, Slots, Vacant, Views, argument as position,
    domains, ends_in_sort, opened, prior, role, truth, under, variable,
)
from pcc.proof.rules_open_depth import cost, open_normal, smaller
from pcc.proof.rules_record import Terms
from pcc.proof.rules_record_declaration import apply
from pcc.proof.rules_record_occurrence import free, occurrence
from pcc.proof.rules_reduction import Pars, Stay, alike_reduct, alike_turn
from pcc.proof.rules_run_total import end, opening
from pcc.proof.rules_schedule import Ask, Done as Ready, Plan, bind
from pcc.proof.rules_spine import NormalArgs, Opened, member, split
from pcc.proof.rules_strict import Other, Through, Unused, View
from pcc.proof.rules_terms import App, Prod, Sort, Term, Var, put_in
from pcc.proof.rules_typing import (
    Convert, More, OfApp, OfVar, ProdPart, Typed, Valid, in_place, prod_parts, type_sort, typed_pars,
)
from pcc.proof.runtime import Bool, Fn, Nat, Pi, Type, impossible, suc


def initial(ctx: Terms, u: Term, xs: Terms, c: Term, d: Typed[ctx, apply(u, xs), c]) -> Exists[
    Term, lambda k: Typed[ctx, u, k]
]:
    match xs:
        case Nil():
            return Pair(c, d)
        case Cons(x, more):
            match initial(ctx, App(u, x), more, c, d):
                case Pair(k, app):
                    match app_parts(ctx, u, x, k, app):
                        case AppPart(a, b, fn):
                            return Pair(Prod(a, b), fn)


def actual(
    ctx: Terms, valid: Valid[ctx], f: Term, x: Term, k: Term, a: Term, b: Term, r: Pars[k, Prod(a, b)],
    least: Least[ctx, f, k], fn: Typed[ctx, f, Prod(a, b)], c: Term, d: Typed[ctx, App(f, x), c],
) -> Typed[ctx, x, a]:
    match d:
        case OfApp(p, q, df, dx, _):
            eq = prod_fits(a, b, p, q, alike_fits(Prod(a, b), k, Prod(p, q), alike_turn(alike_reduct(k, r)), least(Prod(p, q))(df)))
            return argument(ctx, f, x, a, b, p, valid, fn, dx, Equivalent(turn(eq.left)))
        case Convert(old, _, before, _, _):
            return actual(ctx, valid, f, x, k, a, b, r, least, fn, old, before)


type Seen[f: Frame, t: Term] = Exists[View, lambda v: Head[f, t, v]]
type Inspect[n: Nat] = Pi[Frame, lambda f: Pi[Term, lambda t: Pi[Nat, lambda level: Fn[
    Correct[f], Valid[f.ctx], Typed[f.ctx, t, Sort(level)], Normal[t], Small[suc(cost(f.target, t)), n], Plan[Seen[f, t]]
]]]]


def ending(k: Term, h: Eq[ends_in_sort(k), True]) -> Exists[Nat, lambda l: Eq[end(k), Sort(l)]]:
    match k:
        case Sort(l):
            return Pair(l, Refl())
        case Prod(_, b):
            return ending(b, h)
        case _:
            return impossible(h)


def child(
    n: Nat, inspect: Inspect[n], f: Frame, well: Correct[f], valid: Valid[f.ctx], k: Term, x: Term, nf: Normal[x],
    d: Typed[f.ctx, x, k], ok: Small[suc(cost(f.target, x)), n], h: Eq[ends_in_sort(k), True],
) -> Plan[Observation[under(f, domains(k)), opened(k, x)]]:
    match ending(k, h), open_normal(f.ctx, f.target, k, x, nf, valid, d):
        case (Pair(l, e), Pair(y, Both(path, Both(done, same)))):
            scoped = opening(f.ctx, k, x, valid, d)
            head = under(f, domains(k))
            typed = typed_pars(head.ctx, opened(k, x), end(k), scoped.left, scoped.right, path)
            bound = transport(lambda c: Small[suc(c), n], sym(same), ok)
            return bind(inspect(head)(y)(l)(enter(f, well, domains(k)))(scoped.left)(
                transport(lambda u: Typed[head.ctx, y, u], e, typed)
            )(done)(bound), lambda q: Ready(Pair(q.witness, Reduced(y, path, done, q.proof))))


type Argument[f: Frame, a: Term, x: Term, pos: Bool] = Exists[View, lambda v: Slot[f, a, x, pos, v]]


def argument_at(
    n: Nat, inspect: Inspect[n], f: Frame, well: Correct[f], valid: Valid[f.ctx], a: Term, x: Term,
    nf: Normal[x], dx: Typed[f.ctx, x, a], pos: Bool, op: Term, rest: Terms,
    ok: Small[cost(f.target, apply(App(op, x), rest)), n],
) -> Plan[Argument[f, a, x, pos]]:
    match truth(occurrence(f.target, Just(x))):
        case Inr(no):
            return Ready(Pair(Unused(), Vacant(free(f.target, Just(x), no))))
        case Inl(hit):
            match truth(pos and ends_in_sort(a)):
                case Inr(denied):
                    return Ready(Pair(position(f, pos, a, Other()), Forbidden(hit, denied)))
                case Inl(allowed):
                    bound = small_then(suc(cost(f.target, x)), cost(f.target, apply(App(op, x), rest)), n,
                                       smaller(f.target, op, x, rest, hit), ok)
                    return bind(child(n, inspect, f, well, valid, a, x, nf, dx, bound, band_right(pos, ends_in_sort(a), allowed)),
                                lambda r: Ready(Pair(position(f, pos, a, r.witness), Occupied(hit, allowed, r.proof))))


type Arguments[f: Frame, k: Term, xs: Terms, p: Nat, pos: Fn[Nat, Bool]] = Exists[
    Views, lambda vs: Slots[f, k, xs, p, pos, vs]
]


def short(ctx: Terms, op: Term, l: Nat, d: Typed[ctx, op, Sort(l)], k: Term, least: Least[ctx, op, k], p: Nat, h: Prefix(suc(p), k)) -> Empty:
    match k:
        case Prod(a, b):
            return prod_fits_no_sort(a, b, l, least(Sort(l))(d))
        case _:
            return impossible(h)


type Tail[f: Frame, op: Term, rest: Terms, p: Nat, pos: Fn[Nat, Bool]] = Pi[Term, lambda t: Fn[
    Prefix(p, t), Typed[f.ctx, op, t], Least[f.ctx, op, t], Plan[Arguments[f, t, rest, p, pos]]
]]


def next_slot(
    n: Nat, inspect: Inspect[n], f: Frame, well: Correct[f], valid: Valid[f.ctx], op: Term, k: Term,
    df: Typed[f.ctx, op, k], least: Least[f.ctx, op, k], x: Term, rest: Terms, nf: Normal[x], p: Nat,
    pos: Fn[Nat, Bool], enough: Prefix(suc(p), k), level: Nat, d: Typed[f.ctx, apply(App(op, x), rest), Sort(level)],
    ok: Small[cost(f.target, apply(App(op, x), rest)), n], h: Halts[k],
    tail: Tail[f, App(op, x), rest, p, lambda i: pos(suc(i))],
) -> Plan[Arguments[f, k, Cons(x, rest), suc(p), pos]]:
    match h:
        case Pair(Prod(a, b), Both(path, done)):
            fn = as_function_type(f.ctx, op, k, a, b, valid, df, path)
            match initial(f.ctx, App(op, x), rest, Sort(level), d):
                case Pair(c, app):
                    dx = actual(f.ctx, valid, op, x, k, a, b, path, least, fn, c, app)
                    return bind(argument_at(n, inspect, f, well, valid, a, x, nf, dx, pos(0), op, rest, ok),
                                lambda v: bind(tail(put_in(b, x))(consume(p, k, enough, a, b, path, x))(
                                    OfApp(a, b, fn, dx, Refl())
                                )(lambda j: lambda dj: app_least(f.ctx, op, x, k, a, b, path, least, j, dj)),
                                lambda vs: Ready(Pair(Cons(v.witness, vs.witness), Next(a, b, path, done, v.proof, vs.proof)))))
        case Pair(t, Both(path, _)):
            bad = reduced(suc(p), k, enough, t, path)
            return impossible(bad)


def slots(
    n: Nat, inspect: Inspect[n], f: Frame, well: Correct[f], valid: Valid[f.ctx], op: Term, k: Term,
    df: Typed[f.ctx, op, k], least: Least[f.ctx, op, k], xs: Terms, nf: NormalArgs(xs), p: Nat,
    pos: Fn[Nat, Bool], enough: Prefix(p, k), level: Nat, d: Typed[f.ctx, apply(op, xs), Sort(level)],
    ok: Small[cost(f.target, apply(op, xs)), n],
) -> Plan[Arguments[f, k, xs, p, pos]]:
    match p, xs:
        case (0, _):
            return Ready(Pair(Nil(), Done()))
        case (_, Nil()):
            return absurd(short(f.ctx, op, level, d, k, least, p - 1, enough))
        case (_, Cons(x, rest)):
            match type_sort(f.ctx, op, k, valid, df):
                case Pair(l, dk):
                    return Ask(f.ctx, k, Sort(l), valid, dk, lambda h: next_slot(
                        n, inspect, f, well, valid, op, k, df, least, x, rest, nf.left, p - 1, pos, enough, level, d, ok, h,
                        lambda t: lambda pre: lambda applied: lambda below: slots(
                            n, inspect, f, well, valid, App(op, x), t, applied, below, rest, nf.right,
                            p - 1, lambda i: pos(suc(i)), pre, level, d, ok,
                        ),
                    ))


def named(
    n: Nat, inspect: Inspect[n], f: Frame, well: Correct[f], valid: Valid[f.ctx], x: Nat, xs: Terms, nf: NormalArgs(xs),
    level: Nat, d: Typed[f.ctx, apply(Var(x), xs), Sort(level)], ok: Small[cost(f.target, apply(Var(x), xs)), n],
    r: Role, equal: Eq[r, role(f, x)],
) -> Plan[Exists[View, lambda v: Named[f, x, xs, nf, r, v]]]:
    match r:
        case Local():
            return Ready(Pair(variable(f, x, xs), Bound(Refl())))
        case Sibling(k):
            return Ready(Pair(member(f.params, k, f.depth, f.target, xs, nf), Recursive(Refl())))
        case Prior(p, k, pos):
            match initial(f.ctx, Var(x), xs, Sort(level), d):
                case Pair(t, head):
                    match var_place(f.ctx, x, t, head):
                        case IsAt(a, place):
                            pre = transport(lambda q: Counted(q, a), sym(equal), well(x)(a)(place))
                            return bind(slots(
                                n, inspect, f, well, valid, Var(x), a, OfVar(place),
                                lambda y: lambda dy: var_type(f.ctx, x, a, place, y, dy), xs, nf, p, pos, pre, level, d, ok,
                            ), lambda z: Ready(Pair(prior(f, p, k, xs, z.witness), Nested(z.witness, Refl(), a, place, z.proof))))


def plain(t: Term) -> Type:
    match t:
        case Prod(_, _):
            return Empty
        case _:
            return Unit


def no_product(
    ctx: Terms, a: Term, b: Term, xs: Terms, level: Nat,
    d: Typed[ctx, apply(Prod(a, b), xs), Sort(level)], h: plain(apply(Prod(a, b), xs)),
) -> Empty:
    match xs:
        case Nil():
            return h
        case Cons(x, rest):
            match initial(ctx, App(Prod(a, b), x), rest, Sort(level), d):
                case Pair(t, app):
                    match app_parts(ctx, Prod(a, b), x, t, app):
                        case AppPart(u, v, fn):
                            match prod_type(ctx, a, b, Prod(u, v), fn):
                                case IsSort(i, fits):
                                    return sort_fits_no_prod(i, u, v, fits)


def atom(
    n: Nat, inspect: Inspect[n], f: Frame, well: Correct[f], valid: Valid[f.ctx], t: Term, not_prod: plain(t),
    level: Nat, d: Typed[f.ctx, t, Sort(level)], nf: Normal[t], ok: Small[cost(f.target, t), n],
) -> Plan[Seen[f, t]]:
    match truth(occurrence(f.target, Just(t))):
        case Inr(no):
            return Ready(Pair(Unused(), Absent(free(f.target, Just(t), no))))
        case Inl(hit):
            match split(t, nf):
                case Opened(Var(x), xs, _, _, ns, e):
                    return bind(named(
                        n, inspect, f, well, valid, x, xs, ns, level, in_place(e, d),
                        transport(lambda k: Small[cost(f.target, k), n], sym(e), ok), role(f, x), Refl(),
                    ), lambda choice: Ready(Pair(choice.witness, Application(x, xs, ns, e, hit, choice.proof))))
                case Opened(Prod(a, b), xs, _, _, _, e):
                    return absurd(no_product(f.ctx, a, b, xs, level, in_place(e, d), transport(plain, sym(e), not_prod)))
                case Opened(root, xs, bare, _, _, e):
                    return Ready(Pair(Other(), Blocked(root, xs, bare, Refl(), e, hit)))


def visit(
    n: Nat, inspect: Inspect[n], f: Frame, well: Correct[f], valid: Valid[f.ctx], t: Term,
    level: Nat, d: Typed[f.ctx, t, Sort(level)], nf: Normal[t], ok: Small[cost(f.target, t), n],
) -> Plan[Seen[f, t]]:
    match t:
        case Prod(a, b):
            match prod_parts(f.ctx, a, b, Sort(level), d):
                case ProdPart(i, j, da, db):
                    ds = Cons(a, Nil())
                    return bind(inspect(under(f, ds))(b)(j)(enter(f, well, ds))(More(i, valid, da))(db)(
                        prod_normal(a, b, nf).right
                    )(ok), lambda r: Ready(Pair(
                        Through(1, lambda _: occurrence(f.target, Just(a)), r.witness),
                        Arrow(Reduced(b, Stay(), prod_normal(a, b, nf).right, r.proof)),
                    )))
        case _:
            return atom(n, inspect, f, well, valid, t, Tt(), level, d, nf, ok)


def none_below_zero(
    f: Frame, t: Term, level: Nat, well: Correct[f], valid: Valid[f.ctx],
    d: Typed[f.ctx, t, Sort(level)], nf: Normal[t], low: Small[suc(cost(f.target, t)), 0],
) -> Plan[Seen[f, t]]:
    return impossible(low)


def inspect_at(
    n: Nat, f: Frame, t: Term, level: Nat, well: Correct[f], valid: Valid[f.ctx],
    d: Typed[f.ctx, t, Sort(level)], nf: Normal[t], low: Small[cost(f.target, t), n],
) -> Plan[Seen[f, t]]:
    match n:
        case 0:
            return visit(0, lambda g: lambda u: lambda l: lambda w: lambda v: lambda dx: lambda h: lambda lt:
                         none_below_zero(g, u, l, w, v, dx, h, lt), f, well, valid, t, level, d, nf, low)
        case _:
            return visit(n, lambda g: lambda u: lambda l: lambda w: lambda v: lambda dx: lambda h: lambda lt:
                         inspect_at(n - 1, g, u, l, w, v, dx, h, one_less(larger(cost(g.target, u), n - 1), n - 1, lt)),
                         f, well, valid, t, level, d, nf, low)


def normalized(
    f: Frame, well: Correct[f], valid: Valid[f.ctx], t: Term, level: Nat, d: Typed[f.ctx, t, Sort(level)], h: Halts[t],
) -> Plan[Observation[f, t]]:
    match h:
        case Pair(k, Both(path, nf)):
            n = cost(f.target, k)
            return bind(inspect_at(n, f, k, level, well, valid, typed_pars(f.ctx, t, Sort(level), valid, d, path), nf, small_same(n)),
                        lambda r: Ready(Pair(r.witness, Reduced(k, path, nf, r.proof))))


def read(
    f: Frame, well: Correct[f], valid: Valid[f.ctx], t: Term, level: Nat, d: Typed[f.ctx, t, Sort(level)],
) -> Plan[Observation[f, t]]:
    return Ask(f.ctx, t, Sort(level), valid, d, lambda h: normalized(f, well, valid, t, level, d, h))
