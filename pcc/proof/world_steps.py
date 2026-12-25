"""Every section under the world mutex keeps the counts right and the holder alone."""
from __future__ import annotations
from pcc.proof.arithmetic import nat_eq_of_eq, nat_eq_refl, nat_eq_true
from pcc.proof.collector_refinement import look, true_is_false
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, absurd, cong, monus, subst, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, Pi, Type, impossible, linear, suc
from pcc.proof.world_stop import (
    Asleep, Away, Counts, Fair, Outside, Running, Status, Stopping, World, acts, admit, alive, all_in, asleep, away_rests, begin, below_more,
    come_back, deepen, fork, join, lessen, moved, not_below, only, outside, park, part, part_of, ready, resume, setting, sleeps, step_out, total, total_changed,
    total_same, waiting_acts, waits, wake,
)


# -- one thread's status changes ---------------------------------------------


def pick(b: Bool, x: Status, y: Status, e: Eq[b, True]) -> Eq[x if b else y, x]:
    match e:
        case Refl():
            return Refl()


def set_here(f: Fn[Nat, Status], t: Nat, x: Status) -> Eq[setting(f, t, x)(t), x]:
    return pick(t == t, x, f(t), nat_eq_refl(t))


def skip(b: Bool, x: Status, y: Status, e: Eq[b, False]) -> Eq[x if b else y, y]:
    match e:
        case Refl():
            return Refl()


def set_there(f: Fn[Nat, Status], t: Nat, x: Status, u: Nat, no: Eq[u == t, False]) -> Eq[setting(f, t, x)(u), f(u)]:
    return skip(u == t, x, f(u), no)


def either(
    p: Fn[Status, Type], f: Fn[Nat, Status], t: Nat, x: Status, u: Nat, here: Fn[Eq[u, t], p(x)], there: Fn[Eq[u == t, False], p(f(u))],
) -> p(setting(f, t, x)(u)):
    match look(u == t):
        case Inl(same):
            return subst(lambda s: p(s), sym(pick(u == t, x, f(u), same)), here(nat_eq_true(u, t, same)))
        case Inr(no):
            return subst(lambda s: p(s), sym(skip(u == t, x, f(u), no)), there(no))


def recount(n: Nat, h: Fn[Status, Nat], f: Fn[Nat, Status], t: Nat, x: Status, e: Eq[t < n, True]) -> Eq[
    total(n, lambda u: h(setting(f, t, x)(u))) + h(f(t)), total(n, lambda u: h(f(u))) + h(x)
]:
    return total_changed(
        n, lambda u: h(f(u)), lambda u: h(setting(f, t, x)(u)), t, h(x), e, cong(lambda s: h(s), set_here(f, t, x)),
        lambda u: lambda no: cong(lambda s: h(s), set_there(f, t, x, u, no)),
    )


def same_count(c: Nat, a: Nat, b: Nat, x: Nat, y: Nat, z: Nat, e: Eq[c, a], f: Eq[b + x, a + y], p: Eq[x, z], q: Eq[y, z]) -> Eq[c, b]:
    return linear(e, f, p, q)


def one_more(c: Nat, a: Nat, b: Nat, x: Nat, y: Nat, e: Eq[c, a], f: Eq[b + x, a + y], p: Eq[x, 0], q: Eq[y, 1]) -> Eq[suc(c), b]:
    return linear(e, f, p, q)


def nothing_less(a: Nat, b: Nat, x: Nat, y: Nat, e: Eq[0, a], f: Eq[b + x, a + y], p: Eq[x, 1], q: Eq[y, 0]) -> Eq[0, b]:
    return linear(e, f, p, q)


def some_less(c: Nat, a: Nat, b: Nat, x: Nat, y: Nat, e: Eq[suc(c), a], f: Eq[b + x, a + y], p: Eq[x, 1], q: Eq[y, 0]) -> Eq[c, b]:
    return linear(e, f, p, q)


def one_less(c: Nat, a: Nat, b: Nat, x: Nat, y: Nat, e: Eq[c, a], f: Eq[b + x, a + y], p: Eq[x, 1], q: Eq[y, 0]) -> Eq[monus(c, 1), b]:
    match c:
        case 0:
            return nothing_less(a, b, x, y, e, f, p, q)
        case _:
            return some_less(c - 1, a, b, x, y, e, f, p, q)


def both_zero(a: Nat, b: Nat, p: Eq[0, a], q: Eq[b, 0]) -> Eq[0, a + b]:
    return linear(p, q)


def total_zero(n: Nat, f: Fn[Nat, Nat], e: Pi[Nat, lambda u: Eq[f(u), 0]]) -> Eq[0, total(n, f)]:
    match n:
        case 0:
            return Refl()
        case _:
            return both_zero(total(n - 1, f), f(n - 1), total_zero(n - 1, f, e), e(n - 1))


def beyond(t: Nat, n: Nat, e: Eq[t < n, True]) -> Eq[n <= t, False]:
    return linear(e)


def fresh_kept(w: World, t: Nat, x: Status, below: Eq[t < w.next, True], fresh: Pi[Nat, lambda u: Fn[Eq[w.next <= u, True], Eq[
    w.status(u), Away()
]]], u: Nat, e: Eq[w.next <= u, True]) -> Eq[moved(w, t, x)(u), Away()]:
    match look(u == t):
        case Inl(same):
            return absurd(true_is_false(w.next <= t, trans(cong(lambda v: w.next <= v, sym(nat_eq_true(u, t, same))), e), beyond(t, w.next, below)))
        case Inr(no):
            return trans(set_there(w.status, t, x, u, no), fresh(u)(e))


def too_big(n: Nat, e: Nat, same: Eq[e, suc(n)], le: Eq[e <= n, True]) -> Eq[True, False]:
    return linear(same, le)


def old_enough(e: Nat, n: Nat, le: Eq[e <= n, True]) -> Eq[e == suc(n), False]:
    match look(e == suc(n)):
        case Inl(same):
            return absurd(true_is_false(True, Refl(), too_big(n, e, nat_eq_true(e, suc(n), same), le)))
        case Inr(no):
            return no


def zero_unless(b: Bool, e: Eq[b, False]) -> Eq[1 if b else 0, 0]:
    match e:
        case Refl():
            return Refl()


def not_yet(epoch: Nat, s: Status, later: Pi[Nat, lambda e: Fn[Eq[s, Asleep(e)], Eq[e <= epoch, True]]]) -> Eq[asleep(suc(epoch), s), 0]:
    """No thread sleeps for a stop that has not begun."""
    match s:
        case Asleep(e):
            return zero_unless(e == suc(epoch), old_enough(e, epoch, later(e)(Refl())))
        case Away():
            return Refl()
        case Running():
            return Refl()
        case Stopping():
            return Refl()
        case Outside():
            return Refl()


def le_up(e: Nat, n: Nat, le: Eq[e <= n, True]) -> Eq[e <= suc(n), True]:
    return linear(le)


def no_stop[A: Type](b: Bool, no: Eq[b, False], yes: Eq[b, True]) -> A:
    return absurd(true_is_false(b, yes, no))


def is_one(b: Bool, yes: Eq[b, True], z: Eq[1 if b else 0, 0]) -> Eq[True, False]:
    match yes:
        case Refl():
            return impossible(z)


# -- the sections ------------------------------------------------------------


def one_zero(e: Nat, z: Eq[1 if e == e else 0, 0]) -> Eq[True, False]:
    match look(e == e):
        case Inl(yes):
            return is_one(e == e, yes, z)
        case Inr(no):
            return absurd(true_is_false(e == e, nat_eq_refl(e), no))


def never_asleep(x: Status, epoch: Nat, awake: Pi[Nat, lambda e: Eq[asleep(e, x), 0]], e: Nat, same: Eq[x, Asleep(e)]) -> Eq[e <= epoch, True]:
    return absurd(true_is_false(True, Refl(), one_zero(e, trans(sym(cong(lambda s: asleep(e, s), same)), awake(e)))))


def can_sleep(epoch: Nat, s: Status) -> Bool:
    """It runs, or sleeps since an earlier stop."""
    match s:
        case Running():
            return True
        case Asleep(e):
            return not (e == epoch)
        case _:
            return False


def sleeper_alive(epoch: Nat, s: Status, e: Eq[can_sleep(epoch, s), True]) -> And[Eq[alive(s), 1], And[Eq[outside(s), 0], Eq[asleep(epoch, s), 0]]]:
    match s:
        case Running():
            return Both(Refl(), Both(Refl(), Refl()))
        case Asleep(n):
            match n == epoch:
                case True:
                    return impossible(e)
                case False:
                    return Both(Refl(), Both(Refl(), Refl()))
        case Away():
            return impossible(e)
        case Stopping():
            return impossible(e)
        case Outside():
            return impossible(e)


def one_if_true(b: Bool, e: Eq[b, True]) -> Eq[1 if b else 0, 1]:
    match e:
        case Refl():
            return Refl()


def self_asleep(n: Nat) -> Eq[asleep(n, Asleep(n)), 1]:
    return one_if_true(n == n, nat_eq_refl(n))


def le_self(n: Nat) -> Eq[n <= n, True]:
    return linear()


def this_epoch(n: Nat, e: Nat, same: Eq[Asleep(n), Asleep(e)]) -> Eq[e <= n, True]:
    match same:
        case Refl():
            return le_self(n)


def stays_up(w: World, t: Nat, x: Status, up: Eq[sleeps(x), False], before: Eq[sleeps(w.status(w.owner)), False]) -> Eq[
    sleeps(moved(w, t, x)(w.owner)), False
]:
    return either(lambda s: Eq[sleeps(s), False], w.status, t, x, w.owner, lambda _: up, lambda _: before)


def park_fair(w: World, t: Nat, fair: Fair[w], stop: Eq[w.stop, True], other: Eq[w.owner == t, False], below: Eq[t < w.next, True], can: Eq[
    can_sleep(w.epoch, w.status(t)), True
]) -> Fair[park(w, t)]:
    match fair, sleeper_alive(w.epoch, w.status(t), can):
        case (Counts(live, exited, parked, fresh, past, later, waiter, owner, alone, awake), Both(a, Both(o, s))):
            return Counts(
                same_count(
                    w.live, total(w.next, lambda u: alive(w.status(u))), total(w.next, lambda u: alive(moved(w, t, Asleep(w.epoch))(u))),
                    alive(w.status(t)), 1, 1, live, recount(w.next, lambda s: alive(s), w.status, t, Asleep(w.epoch), below), a, Refl(),
                ),
                same_count(
                    w.exited, total(w.next, lambda u: outside(w.status(u))), total(w.next, lambda u: outside(moved(w, t, Asleep(w.epoch))(u))),
                    outside(w.status(t)), 0, 0, exited, recount(w.next, lambda s: outside(s), w.status, t, Asleep(w.epoch), below), o, Refl(),
                ),
                lambda stopped: one_more(
                    w.parked, total(w.next, lambda u: asleep(w.epoch, w.status(u))),
                    total(w.next, lambda u: asleep(w.epoch, moved(w, t, Asleep(w.epoch))(u))), asleep(w.epoch, w.status(t)),
                    asleep(w.epoch, Asleep(w.epoch)), parked(stopped),
                    recount(w.next, lambda s: asleep(w.epoch, s), w.status, t, Asleep(w.epoch), below), s, self_asleep(w.epoch),
                ),
                lambda u: lambda e: fresh_kept(w, t, Asleep(w.epoch), below, fresh, u, e),
                lambda u: either(
                    lambda s: Eq[asleep(suc(w.epoch), s), 0], w.status, t, Asleep(w.epoch), u,
                    lambda _: zero_unless(w.epoch == suc(w.epoch), old_enough(w.epoch, w.epoch, le_self(w.epoch))), lambda _: past(u),
                ),
                lambda u: either(
                    lambda s: Pi[Nat, lambda e: Fn[Eq[s, Asleep(e)], Eq[e <= w.epoch, True]]], w.status, t, Asleep(w.epoch), u,
                    lambda _: lambda e: lambda same: this_epoch(w.epoch, e, same), lambda _: later(u),
                ),
                lambda u: either(
                    lambda s: Fn[Eq[waits(s), True], And[Eq[w.stop, True], Eq[u, w.owner]]], w.status, t, Asleep(w.epoch), u,
                    lambda _: lambda no: absurd(true_is_false(False, no, Refl())), lambda _: waiter(u),
                ),
                owner,
                lambda stopped: lambda held: lambda u: lambda no: either(
                    lambda s: Eq[acts(s), False], w.status, t, Asleep(w.epoch), u, lambda _: Refl(),
                    lambda _: alone(stopped)(trans(sym(cong(lambda s: waits(s), set_there(w.status, t, Asleep(w.epoch), w.owner, other))), held))(u)(no),
                ),
                lambda stopped: trans(cong(lambda s: sleeps(s), set_there(w.status, t, Asleep(w.epoch), w.owner, other)), awake(stopped)),
            )


def can_wake(s: Status) -> Bool:
    match s:
        case Running():
            return True
        case Asleep(_):
            return True
        case _:
            return False


def waker_alive(s: Status, e: Eq[can_wake(s), True]) -> And[Eq[alive(s), 1], Eq[outside(s), 0]]:
    match s:
        case Running():
            return Both(Refl(), Refl())
        case Asleep(_):
            return Both(Refl(), Refl())
        case Away():
            return impossible(e)
        case Stopping():
            return impossible(e)
        case Outside():
            return impossible(e)


def awake_later(w: World, t: Nat, x: Status, awake: Pi[Nat, lambda e: Eq[asleep(e, x), 0]], later: Pi[Nat, lambda u: Pi[
    Nat, lambda e: Fn[Eq[w.status(u), Asleep(e)], Eq[e <= w.epoch, True]]
]], u: Nat) -> Pi[Nat, lambda e: Fn[Eq[moved(w, t, x)(u), Asleep(e)], Eq[e <= w.epoch, True]]]:
    return either(
        lambda s: Pi[Nat, lambda e: Fn[Eq[s, Asleep(e)], Eq[e <= w.epoch, True]]], w.status, t, x, u,
        lambda _: lambda e: lambda same: never_asleep(x, w.epoch, awake, e, same), lambda _: later(u),
    )


def awake_past(w: World, t: Nat, x: Status, awake: Pi[Nat, lambda e: Eq[asleep(e, x), 0]], past: Pi[Nat, lambda u: Eq[
    asleep(suc(w.epoch), w.status(u)), 0
]], u: Nat) -> Eq[asleep(suc(w.epoch), moved(w, t, x)(u)), 0]:
    return either(lambda s: Eq[asleep(suc(w.epoch), s), 0], w.status, t, x, u, lambda _: awake(suc(w.epoch)), lambda _: past(u))


def quiet_waiter(w: World, t: Nat, x: Status, quiet: Eq[waits(x), False], waiter: Pi[Nat, lambda u: Fn[Eq[waits(w.status(u)), True], And[
    Eq[w.stop, True], Eq[u, w.owner]
]]], u: Nat) -> Fn[Eq[waits(moved(w, t, x)(u)), True], And[Eq[w.stop, True], Eq[u, w.owner]]]:
    return either(
        lambda s: Fn[Eq[waits(s), True], And[Eq[w.stop, True], Eq[u, w.owner]]], w.status, t, x, u,
        lambda _: lambda yes: absurd(true_is_false(waits(x), yes, quiet)), lambda _: waiter(u),
    )


def live_same(w: World, t: Nat, x: Status, below: Eq[t < w.next, True], live: Eq[w.live, total(w.next, lambda u: alive(w.status(u)))], a: Eq[
    alive(w.status(t)), 1
], b: Eq[alive(x), 1]) -> Eq[w.live, total(w.next, lambda u: alive(moved(w, t, x)(u)))]:
    return same_count(
        w.live, total(w.next, lambda u: alive(w.status(u))), total(w.next, lambda u: alive(moved(w, t, x)(u))), alive(w.status(t)), alive(x), 1,
        live, recount(w.next, lambda s: alive(s), w.status, t, x, below), a, b,
    )


def exited_same(w: World, t: Nat, x: Status, below: Eq[t < w.next, True], exited: Eq[w.exited, total(
    w.next, lambda u: outside(w.status(u))
)], a: Eq[outside(w.status(t)), 0], b: Eq[outside(x), 0]) -> Eq[w.exited, total(w.next, lambda u: outside(moved(w, t, x)(u)))]:
    return same_count(
        w.exited, total(w.next, lambda u: outside(w.status(u))), total(w.next, lambda u: outside(moved(w, t, x)(u))), outside(w.status(t)),
        outside(x), 0, exited, recount(w.next, lambda s: outside(s), w.status, t, x, below), a, b,
    )


def parked_same(w: World, t: Nat, x: Status, below: Eq[t < w.next, True], parked: Eq[w.parked, total(
    w.next, lambda u: asleep(w.epoch, w.status(u))
)], a: Eq[asleep(w.epoch, w.status(t)), 0], b: Eq[asleep(w.epoch, x), 0]) -> Eq[
    w.parked, total(w.next, lambda u: asleep(w.epoch, moved(w, t, x)(u)))
]:
    return same_count(
        w.parked, total(w.next, lambda u: asleep(w.epoch, w.status(u))), total(w.next, lambda u: asleep(w.epoch, moved(w, t, x)(u))),
        asleep(w.epoch, w.status(t)), asleep(w.epoch, x), 0, parked, recount(w.next, lambda s: asleep(w.epoch, s), w.status, t, x, below), a, b,
    )


def wake_fair(w: World, t: Nat, fair: Fair[w], stop: Eq[w.stop, False], below: Eq[t < w.next, True], can: Eq[can_wake(w.status(t)), True]) -> Fair[
    wake(w, t)
]:
    match fair, waker_alive(w.status(t), can):
        case (Counts(live, exited, _, fresh, past, later, waiter, owner, _, _), Both(a, o)):
            return Counts(
                live_same(w, t, Running(), below, live, a, Refl()), exited_same(w, t, Running(), below, exited, o, Refl()),
                lambda yes: no_stop(w.stop, stop, yes), lambda u: lambda e: fresh_kept(w, t, Running(), below, fresh, u, e),
                lambda u: awake_past(w, t, Running(), lambda _: Refl(), past, u),
                lambda u: awake_later(w, t, Running(), lambda _: Refl(), later, u),
                lambda u: quiet_waiter(w, t, Running(), Refl(), waiter, u), owner, lambda yes: no_stop(w.stop, stop, yes),
                lambda yes: no_stop(w.stop, stop, yes),
            )


def by_status(h: Fn[Status, Nat], s: Status, x: Status, n: Nat, e: Eq[s, x], v: Eq[h(x), n]) -> Eq[h(s), n]:
    return trans(cong(lambda a: h(a), e), v)


def idle_world(w: World, u: Nat, t: Nat, stop: Eq[w.stop, False], e: And[Eq[w.stop, True], Eq[u, w.owner]]) -> And[Eq[True, True], Eq[u, t]]:
    match e:
        case Both(yes, _):
            return no_stop(w.stop, stop, yes)


def begin_fair(w: World, t: Nat, fair: Fair[w], stop: Eq[w.stop, False], below: Eq[t < w.next, True], runs: Eq[w.status(t), Running()]) -> Fair[
    begin(w, t)
]:
    match fair:
        case Counts(live, exited, _, fresh, past, later, waiter, _, _, _):
            return Counts(
                live_same(w, t, Stopping(), below, live, by_status(lambda s: alive(s), w.status(t), Running(), 1, runs, Refl()), Refl()),
                exited_same(w, t, Stopping(), below, exited, by_status(lambda s: outside(s), w.status(t), Running(), 0, runs, Refl()), Refl()),
                lambda _: total_zero(w.next, lambda u: asleep(suc(w.epoch), moved(w, t, Stopping())(u)), lambda u: awake_past(
                    w, t, Stopping(), lambda _: Refl(), past, u
                )),
                lambda u: lambda e: fresh_kept(w, t, Stopping(), below, fresh, u, e),
                lambda u: either(
                    lambda s: Eq[asleep(suc(suc(w.epoch)), s), 0], w.status, t, Stopping(), u, lambda _: Refl(),
                    lambda _: not_yet(suc(w.epoch), w.status(u), lambda e: lambda same: le_up(e, w.epoch, later(u)(e)(same))),
                ),
                lambda u: lambda e: lambda same: le_up(e, w.epoch, awake_later(w, t, Stopping(), lambda _: Refl(), later, u)(e)(same)),
                lambda u: either(
                    lambda s: Fn[Eq[waits(s), True], And[Eq[True, True], Eq[u, t]]], w.status, t, Stopping(), u,
                    lambda same: lambda _: Both(Refl(), same), lambda _: lambda yes: idle_world(w, u, t, stop, waiter(u)(yes)),
                ),
                lambda _: below,
                lambda _: lambda held: absurd(true_is_false(
                    waits(moved(w, t, Stopping())(t)), cong(lambda s: waits(s), set_here(w.status, t, Stopping())), held
                )),
                lambda _: cong(lambda s: sleeps(s), set_here(w.status, t, Stopping())),
            )


def admit_fair(w: World, fair: Fair[w], stop: Eq[w.stop, True], waiting: Eq[w.status(w.owner), Stopping()], enough: Eq[ready(w), True]) -> Fair[
    admit(w, w.owner)
]:
    match fair:
        case Counts(live, exited, parked, fresh, past, later, waiter, owner, _, awake):
            return Counts(
                live_same(w, w.owner, Running(), owner(stop), live, by_status(lambda s: alive(s), w.status(w.owner), Stopping(), 1, waiting, Refl()), Refl()),
                exited_same(w, w.owner, Running(), owner(stop), exited, by_status(
                    lambda s: outside(s), w.status(w.owner), Stopping(), 0, waiting, Refl()
                ), Refl()),
                lambda yes: parked_same(w, w.owner, Running(), owner(stop), parked(yes), by_status(
                    lambda s: asleep(w.epoch, s), w.status(w.owner), Stopping(), 0, waiting, Refl()
                ), Refl()),
                lambda u: lambda e: fresh_kept(w, w.owner, Running(), owner(stop), fresh, u, e),
                lambda u: awake_past(w, w.owner, Running(), lambda _: Refl(), past, u),
                lambda u: awake_later(w, w.owner, Running(), lambda _: Refl(), later, u),
                lambda u: quiet_waiter(w, w.owner, Running(), Refl(), waiter, u), owner,
                lambda yes: lambda _: lambda u: lambda no: trans(
                    cong(lambda s: acts(s), set_there(w.status, w.owner, Running(), u, no)),
                    all_in(w, u, live, exited, parked(yes), fresh, owner(yes), cong(lambda s: acts(s), waiting), enough, no),
                ),
                lambda _: cong(lambda s: sleeps(s), set_here(w.status, w.owner, Running())),
            )


def deepen_fair(w: World, fair: Fair[w]) -> Fair[deepen(w)]:
    match fair:
        case Counts(live, exited, parked, fresh, past, later, waiter, owner, alone, awake):
            return Counts(live, exited, parked, fresh, past, later, waiter, owner, alone, awake)


def lessen_fair(w: World, fair: Fair[w]) -> Fair[lessen(w)]:
    match fair:
        case Counts(live, exited, parked, fresh, past, later, waiter, owner, alone, awake):
            return Counts(live, exited, parked, fresh, past, later, waiter, owner, alone, awake)


def none_waits(w: World, u: Nat, held: Eq[waits(w.status(w.owner)), False], yes: Eq[waits(w.status(u)), True], e: And[
    Eq[w.stop, True], Eq[u, w.owner]
]) -> And[Eq[False, True], Eq[u, 0]]:
    match e:
        case Both(_, same):
            return absurd(true_is_false(waits(w.status(u)), yes, trans(cong(lambda v: waits(w.status(v)), same), held)))


def resume_fair(w: World, fair: Fair[w], held: Eq[waits(w.status(w.owner)), False]) -> Fair[resume(w)]:
    match fair:
        case Counts(live, exited, _, fresh, past, later, waiter, _, _, _):
            return Counts(
                live, exited, lambda yes: no_stop(False, Refl(), yes), fresh, past, later,
                lambda u: lambda yes: none_waits(w, u, held, yes, waiter(u)(yes)), lambda yes: no_stop(False, Refl(), yes),
                lambda yes: no_stop(False, Refl(), yes),
                lambda yes: no_stop(False, Refl(), yes),
            )


def held_before(w: World, t: Nat, x: Status, runs: Eq[waits(w.status(t)), False], held: Eq[waits(moved(w, t, x)(w.owner)), False]) -> Eq[
    waits(w.status(w.owner)), False
]:
    match look(w.owner == t):
        case Inl(same):
            return trans(cong(lambda v: waits(w.status(v)), nat_eq_true(w.owner, t, same)), runs)
        case Inr(no):
            return trans(sym(cong(lambda s: waits(s), set_there(w.status, t, x, w.owner, no))), held)


def alone_after(
    w: World, t: Nat, x: Status, rests: Eq[waits(w.status(t)), False], quiet: Fn[Eq[t == w.owner, False], Eq[acts(x), False]],
    alone: Fn[Eq[w.stop, True], Eq[waits(w.status(w.owner)), False], Pi[Nat, lambda u: Fn[Eq[u == w.owner, False], Eq[acts(w.status(u)), False]]]],
    stopped: Eq[w.stop, True], held: Eq[waits(moved(w, t, x)(w.owner)), False], u: Nat, no: Eq[u == w.owner, False],
) -> Eq[acts(moved(w, t, x)(u)), False]:
    return either(
        lambda s: Eq[acts(s), False], w.status, t, x, u, lambda same: quiet(trans(cong(lambda v: v == w.owner, sym(same)), no)),
        lambda _: alone(stopped)(held_before(w, t, x, rests, held))(u)(no),
    )


def running_quiet(s: Status, e: Eq[s, Running()]) -> Eq[waits(s), False]:
    match e:
        case Refl():
            return Refl()


def outside_quiet(s: Status, e: Eq[s, Outside()]) -> Eq[waits(s), False]:
    match e:
        case Refl():
            return Refl()


def step_out_fair(w: World, t: Nat, fair: Fair[w], below: Eq[t < w.next, True], runs: Eq[w.status(t), Running()]) -> Fair[step_out(w, t)]:
    match fair:
        case Counts(live, exited, parked, fresh, past, later, waiter, owner, alone, awake):
            return Counts(
                live_same(w, t, Outside(), below, live, by_status(lambda s: alive(s), w.status(t), Running(), 1, runs, Refl()), Refl()),
                one_more(
                    w.exited, total(w.next, lambda u: outside(w.status(u))), total(w.next, lambda u: outside(moved(w, t, Outside())(u))),
                    outside(w.status(t)), 1, exited, recount(w.next, lambda s: outside(s), w.status, t, Outside(), below),
                    by_status(lambda s: outside(s), w.status(t), Running(), 0, runs, Refl()), Refl(),
                ),
                lambda yes: parked_same(w, t, Outside(), below, parked(yes), by_status(
                    lambda s: asleep(w.epoch, s), w.status(t), Running(), 0, runs, Refl()
                ), Refl()),
                lambda u: lambda e: fresh_kept(w, t, Outside(), below, fresh, u, e),
                lambda u: awake_past(w, t, Outside(), lambda _: Refl(), past, u),
                lambda u: awake_later(w, t, Outside(), lambda _: Refl(), later, u),
                lambda u: quiet_waiter(w, t, Outside(), Refl(), waiter, u), owner,
                lambda yes: lambda held: lambda u: lambda no: alone_after(
                    w, t, Outside(), running_quiet(w.status(t), runs), lambda _: Refl(), alone, yes, held, u, no
                ),
                lambda yes: stays_up(w, t, Outside(), Refl(), awake(yes)),
            )


def may_return(w: World, t: Nat) -> Bool:
    return not w.stop or w.owner == t


def no_return(stop: Bool, mine: Bool, e: Eq[not stop or mine, True], yes: Eq[stop, True]) -> Eq[mine, True]:
    match yes:
        case Refl():
            return e


def come_back_fair(w: World, t: Nat, fair: Fair[w], below: Eq[t < w.next, True], out: Eq[w.status(t), Outside()], may: Eq[may_return(w, t), True]) -> Fair[
    come_back(w, t)
]:
    match fair:
        case Counts(live, exited, parked, fresh, past, later, waiter, owner, alone, awake):
            return Counts(
                live_same(w, t, Running(), below, live, by_status(lambda s: alive(s), w.status(t), Outside(), 1, out, Refl()), Refl()),
                one_less(
                    w.exited, total(w.next, lambda u: outside(w.status(u))), total(w.next, lambda u: outside(moved(w, t, Running())(u))),
                    outside(w.status(t)), 0, exited, recount(w.next, lambda s: outside(s), w.status, t, Running(), below),
                    by_status(lambda s: outside(s), w.status(t), Outside(), 1, out, Refl()), Refl(),
                ),
                lambda yes: parked_same(w, t, Running(), below, parked(yes), by_status(
                    lambda s: asleep(w.epoch, s), w.status(t), Outside(), 0, out, Refl()
                ), Refl()),
                lambda u: lambda e: fresh_kept(w, t, Running(), below, fresh, u, e),
                lambda u: awake_past(w, t, Running(), lambda _: Refl(), past, u),
                lambda u: awake_later(w, t, Running(), lambda _: Refl(), later, u),
                lambda u: quiet_waiter(w, t, Running(), Refl(), waiter, u), owner,
                lambda yes: lambda held: lambda u: lambda no: alone_after(
                    w, t, Running(), outside_quiet(w.status(t), out), lambda other: absurd(true_is_false(
                        t == w.owner, nat_eq_of_eq(t, w.owner, sym(nat_eq_true(w.owner, t, no_return(w.stop, w.owner == t, may, yes)))), other
                    )), alone, yes, held, u, no,
                ),
                lambda yes: stays_up(w, t, Running(), Refl(), awake(yes)),
            )


def part_fair(w: World, t: Nat, fair: Fair[w], below: Eq[t < w.next, True], runs: Eq[w.status(t), Running()]) -> Fair[part(w, t)]:
    match fair:
        case Counts(live, exited, parked, fresh, past, later, waiter, owner, alone, awake):
            return Counts(
                one_less(
                    w.live, total(w.next, lambda u: alive(w.status(u))), total(w.next, lambda u: alive(moved(w, t, Away())(u))),
                    alive(w.status(t)), 0, live, recount(w.next, lambda s: alive(s), w.status, t, Away(), below),
                    by_status(lambda s: alive(s), w.status(t), Running(), 1, runs, Refl()), Refl(),
                ),
                exited_same(w, t, Away(), below, exited, by_status(lambda s: outside(s), w.status(t), Running(), 0, runs, Refl()), Refl()),
                lambda yes: parked_same(w, t, Away(), below, parked(yes), by_status(
                    lambda s: asleep(w.epoch, s), w.status(t), Running(), 0, runs, Refl()
                ), Refl()),
                lambda u: lambda e: fresh_kept(w, t, Away(), below, fresh, u, e),
                lambda u: awake_past(w, t, Away(), lambda _: Refl(), past, u),
                lambda u: awake_later(w, t, Away(), lambda _: Refl(), later, u),
                lambda u: quiet_waiter(w, t, Away(), Refl(), waiter, u), owner,
                lambda yes: lambda held: lambda u: lambda no: alone_after(
                    w, t, Away(), running_quiet(w.status(t), runs), lambda _: Refl(), alone, yes, held, u, no
                ),
                lambda yes: stays_up(w, t, Away(), Refl(), awake(yes)),
            )


def apart(n: Nat, u: Nat, e: Eq[u < n, True]) -> Eq[u == n, False]:
    match look(u == n):
        case Inl(same):
            return absurd(not_below(u, n, nat_eq_true(u, n, same), e))
        case Inr(no):
            return no


def last_added(c: Nat, v: Nat, a: Nat, b: Nat, z: Nat, e: Eq[c, a], f: Eq[a, b], g: Eq[z, v]) -> Eq[c + v, b + z]:
    return linear(e, f, g)


def grown(n: Nat, h: Fn[Status, Nat], f: Fn[Nat, Status], x: Status, c: Nat, v: Nat, e: Eq[c, total(n, lambda u: h(f(u)))], here: Eq[
    h(x), v
]) -> Eq[c + v, total(suc(n), lambda u: h(setting(f, n, x)(u)))]:
    return last_added(c, v, total(n, lambda u: h(f(u))), total(n, lambda u: h(setting(f, n, x)(u))), h(setting(f, n, x)(n)), e, total_same(
        n, lambda u: h(f(u)), lambda u: h(setting(f, n, x)(u)), lambda u: lambda below: cong(lambda s: h(s), sym(set_there(f, n, x, u, apart(n, u, below))))
    ), trans(cong(lambda s: h(s), set_here(f, n, x)), here))


def newer(n: Nat, u: Nat, e: Eq[suc(n) <= u, True]) -> Eq[n <= u, True]:
    return linear(e)


def too_low(n: Nat, u: Nat, same: Eq[u, n], e: Eq[suc(n) <= u, True]) -> Eq[True, False]:
    return linear(same, e)


def not_newest(n: Nat, u: Nat, e: Eq[suc(n) <= u, True]) -> Eq[u == n, False]:
    match look(u == n):
        case Inl(same):
            return absurd(true_is_false(True, Refl(), too_low(n, u, nat_eq_true(u, n, same), e)))
        case Inr(no):
            return no


def join_fair(w: World, fair: Fair[w], stop: Eq[w.stop, False]) -> Fair[join(w)]:
    match fair:
        case Counts(live, exited, _, fresh, past, later, waiter, _, _, _):
            return Counts(
                grown(w.next, lambda s: alive(s), w.status, Running(), w.live, 1, live, Refl()),
                grown(w.next, lambda s: outside(s), w.status, Running(), w.exited, 0, exited, Refl()),
                lambda yes: no_stop(w.stop, stop, yes),
                lambda u: lambda e: trans(set_there(w.status, w.next, Running(), u, not_newest(w.next, u, e)), fresh(u)(newer(w.next, u, e))),
                lambda u: awake_past(w, w.next, Running(), lambda _: Refl(), past, u),
                lambda u: awake_later(w, w.next, Running(), lambda _: Refl(), later, u),
                lambda u: quiet_waiter(w, w.next, Running(), Refl(), waiter, u), lambda yes: no_stop(w.stop, stop, yes),
                lambda yes: no_stop(w.stop, stop, yes),
                lambda yes: no_stop(w.stop, stop, yes),
            )


# -- a fork ------------------------------------------------------------------


def just_one(v: Nat, a: Nat, b: Nat, x: Nat, y: Nat, e: Eq[0, a], f: Eq[b + x, a + y], p: Eq[x, 0], q: Eq[y, v]) -> Eq[v, b]:
    return linear(e, f, p, q)


def one_there(h: Fn[Status, Nat], n: Nat, t: Nat, v: Nat, known: Eq[t < n, True], away: Eq[h(Away()), 0], runs: Eq[h(Running()), v]) -> Eq[
    v, total(n, lambda u: h(only(t)(u)))
]:
    """In the new process a count over all threads is that of the only one."""
    return just_one(
        v, total(n, lambda _: h(Away())), total(n, lambda u: h(only(t)(u))), h(Away()), h(Running()), total_zero(n, lambda _: h(Away()), lambda _: away),
        recount(n, h, lambda _: Away(), t, Running(), known), away, runs,
    )


def only_known(t: Nat, n: Nat, below: Eq[t < n, True], u: Nat, e: Eq[n <= u, True]) -> Eq[only(t)(u), Away()]:
    match look(u == t):
        case Inl(same):
            return absurd(true_is_false(n <= t, trans(cong(lambda v: n <= v, sym(nat_eq_true(u, t, same))), e), beyond(t, n, below)))
        case Inr(no):
            return set_there(lambda _: Away(), t, Running(), u, no)


def fork_fair(w: World, fair: Fair[w], stop: Eq[w.stop, True]) -> Fair[fork(w)]:
    match fair:
        case Counts(_, _, _, _, _, _, _, owner, _, _):
            return Counts(
                one_there(lambda s: alive(s), w.next, w.owner, 1, owner(stop), Refl(), Refl()),
                one_there(lambda s: outside(s), w.next, w.owner, 0, owner(stop), Refl(), Refl()),
                lambda yes: no_stop(False, Refl(), yes),
                lambda u: lambda e: only_known(w.owner, w.next, owner(stop), u, e),
                lambda u: either(lambda s: Eq[asleep(suc(w.epoch), s), 0], lambda _: Away(), w.owner, Running(), u, lambda _: Refl(), lambda _: Refl()),
                lambda u: lambda e: lambda same: never_asleep(only(w.owner)(u), w.epoch, lambda n: either(
                    lambda s: Eq[asleep(n, s), 0], lambda _: Away(), w.owner, Running(), u, lambda _: Refl(), lambda _: Refl()
                ), e, same),
                lambda u: lambda yes: no_stop(waits(only(w.owner)(u)), either(
                    lambda s: Eq[waits(s), False], lambda _: Away(), w.owner, Running(), u, lambda _: Refl(), lambda _: Refl()
                ), yes),
                lambda yes: no_stop(False, Refl(), yes), lambda yes: no_stop(False, Refl(), yes), lambda yes: no_stop(False, Refl(), yes),
            )
