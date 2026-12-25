"""Stopping the world, for any number of threads.

The runtime counts threads instead of naming them: how many are registered,
how many sleep for the present stop, and how many are inside a blocking call.
One thread may collect once the second and the third number reach the first
less one. The theorem ``alone`` says that then no other thread runs.

Each step below is what one thread does while it holds the world mutex.
``world_source.py`` has the same sections, translated from the runtime.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import le_step, nat_eq_of_eq, nat_eq_refl, nat_eq_true, suc_le_self
from pcc.proof.collector_refinement import branch, differ, look, otherwise, true_is_false
from pcc.proof.prelude import And, Both, Empty, Eq, Inl, Inr, Or, Refl, absurd, cong, monus, subst, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible, linear, suc


# -- threads and what they do ------------------------------------------------

class Status(Data):
    pass


@dataclass(frozen=True)
class Away(Status):
    """Not registered."""


@dataclass(frozen=True)
class Running(Status):
    pass


@dataclass(frozen=True)
class Stopping(Status):
    """Asked the world to stop, and waits until the others are in."""


@dataclass(frozen=True)
class Asleep(Status):
    """Waits for the end of a stop, and was counted in this one."""
    epoch: Nat


@dataclass(frozen=True)
class Outside(Status):
    """In a blocking call. It comes back only while the world runs, or as the one that stopped it."""


def alive(s: Status) -> Nat:
    match s:
        case Away():
            return 0
        case _:
            return 1


def asleep(epoch: Nat, s: Status) -> Nat:
    match s:
        case Asleep(e):
            return 1 if e == epoch else 0
        case _:
            return 0


def outside(s: Status) -> Nat:
    match s:
        case Outside():
            return 1
        case _:
            return 0


def acts(s: Status) -> Bool:
    """The thread runs or will run without asking again."""
    match s:
        case Running():
            return True
        case Stopping():
            return True
        case _:
            return False


def waits(s: Status) -> Bool:
    match s:
        case Stopping():
            return True
        case _:
            return False


def sleeps(s: Status) -> Bool:
    match s:
        case Asleep(_):
            return True
        case _:
            return False


# -- sums over the threads ---------------------------------------------------

def total(n: Nat, f: Fn[Nat, Nat]) -> Nat:
    match n:
        case 0:
            return 0
        case _:
            return total(n - 1, f) + f(n - 1)


def setting[A: Type](f: Fn[Nat, A], t: Nat, x: A) -> Fn[Nat, A]:
    return lambda u: x if u == t else f(u)


def below_more(u: Nat, n: Nat, e: Eq[u < n, True]) -> Eq[u < suc(n), True]:
    return linear(e)


def below_next(n: Nat) -> Eq[n < suc(n), True]:
    return linear()


def both_sums(a: Nat, b: Nat, c: Nat, d: Nat, p: Eq[a, b], q: Eq[c, d]) -> Eq[a + c, b + d]:
    match p, q:
        case (Refl(), Refl()):
            return Refl()


def total_same(n: Nat, f: Fn[Nat, Nat], g: Fn[Nat, Nat], same: Pi[Nat, lambda u: Fn[Eq[u < n, True], Eq[f(u), g(u)]]]) -> Eq[
    total(n, f), total(n, g)
]:
    match n:
        case 0:
            return Refl()
        case _:
            return both_sums(
                total(n - 1, f), total(n - 1, g), f(n - 1), g(n - 1),
                total_same(n - 1, f, g, lambda u: lambda e: same(u)(below_more(u, n - 1, e))), same(n - 1)(below_next(n - 1)),
            )


def suc_not_self(n: Nat, e: Eq[suc(n) <= n, True]) -> Empty:
    return true_is_false(True, Refl(), suc_le_self(n, e))


def below_self(u: Nat, n: Nat, same: Eq[u, n], e: Eq[u < n, True]) -> Eq[suc(n) <= n, True]:
    return linear(same, e)


def not_below(u: Nat, n: Nat, same: Eq[u, n], e: Eq[u < n, True]) -> Empty:
    return suc_not_self(n, below_self(u, n, same, e))


def swap_last(s: Nat, s2: Nat, a: Nat, x: Nat, c: Nat, e: Eq[s2 + a, s + x]) -> Eq[(s2 + c) + a, (s + c) + x]:
    return linear(e)


def swap_here(s: Nat, s2: Nat, a: Nat, x: Nat, c: Nat, e: Eq[s2, s], f: Eq[c, x]) -> Eq[(s2 + c) + a, (s + a) + x]:
    return linear(e, f)


def squeezed(t: Nat, n: Nat, e: Eq[t < suc(n), True], no: Eq[t < n, False]) -> Eq[n, t]:
    return linear(e, no)


def below_other(t: Nat, n: Nat, e: Eq[t < suc(n), True], other: Eq[n == t, False]) -> Eq[t < n, True]:
    match look(t < n):
        case Inl(yes):
            return yes
        case Inr(no):
            return absurd(true_is_false(n == t, nat_eq_of_eq(n, t, squeezed(t, n, e, no)), other))


def total_changed(n: Nat, f: Fn[Nat, Nat], g: Fn[Nat, Nat], t: Nat, x: Nat, e: Eq[t < n, True], here: Eq[g(t), x], same: Pi[
    Nat, lambda u: Fn[Eq[u == t, False], Eq[g(u), f(u)]]
]) -> Eq[total(n, g) + f(t), total(n, f) + x]:
    """One thread changes its share."""
    match n:
        case 0:
            return impossible(e)
        case _:
            match look(n - 1 == t):
                case Inl(last):
                    return trans(
                        cong(lambda u: total(suc(n - 1), g) + f(u), sym(nat_eq_true(n - 1, t, last))),
                        swap_here(
                            total(n - 1, f), total(n - 1, g), f(n - 1), x, g(n - 1),
                            total_same(n - 1, g, f, lambda u: lambda below: same(u)(differ(u, t, lambda is_t: not_below(
                                u, n - 1, trans(is_t, sym(nat_eq_true(n - 1, t, last))), below
                            )))),
                            trans(cong(lambda u: g(u), nat_eq_true(n - 1, t, last)), here),
                        ),
                    )
                case Inr(other):
                    return trans(
                        swap_last(
                            total(n - 1, f), total(n - 1, g), f(t), x, g(n - 1),
                            total_changed(n - 1, f, g, t, x, below_other(t, n - 1, e, other), here, same),
                        ),
                        cong(lambda c: (total(n - 1, f) + c) + x, same(n - 1)(other)),
                    )


def last_part(a: Nat, b: Nat) -> Eq[b <= a + b, True]:
    return linear()


def first_part(x: Nat, a: Nat, b: Nat, e: Eq[x <= a, True]) -> Eq[x <= a + b, True]:
    return linear(e)


def part_of(n: Nat, f: Fn[Nat, Nat], t: Nat, e: Eq[t < n, True]) -> Eq[f(t) <= total(n, f), True]:
    match n:
        case 0:
            return impossible(e)
        case _:
            match look(n - 1 == t):
                case Inl(last):
                    return trans(
                        cong(lambda u: f(u) <= total(suc(n - 1), f), sym(nat_eq_true(n - 1, t, last))), last_part(total(n - 1, f), f(n - 1))
                    )
                case Inr(other):
                    return first_part(f(t), total(n - 1, f), f(n - 1), part_of(n - 1, f, t, below_other(t, n - 1, e, other)))


def two_parts(x: Nat, y: Nat, a: Nat, c: Nat, e: Eq[x <= a, True], f: Eq[y, c]) -> Eq[x + y <= a + c, True]:
    return linear(e, f)


def two_flipped(x: Nat, y: Nat, a: Nat, c: Nat, e: Eq[y <= a, True], f: Eq[x, c]) -> Eq[x + y <= a + c, True]:
    return linear(e, f)


def three_parts(x: Nat, a: Nat, c: Nat, e: Eq[x <= a, True]) -> Eq[x <= a + c, True]:
    return linear(e)


def two_of(n: Nat, f: Fn[Nat, Nat], t: Nat, u: Nat, et: Eq[t < n, True], eu: Eq[u < n, True], apart: Eq[t == u, False]) -> Eq[
    f(t) + f(u) <= total(n, f), True
]:
    """Two threads have two shares."""
    match n:
        case 0:
            return impossible(et)
        case _:
            match look(n - 1 == t), look(n - 1 == u):
                case (Inl(a), Inl(b)):
                    return absurd(true_is_false(
                        t == u, nat_eq_of_eq(t, u, trans(sym(nat_eq_true(n - 1, t, a)), nat_eq_true(n - 1, u, b))), apart
                    ))
                case (Inl(a), Inr(b)):
                    return two_flipped(
                        f(t), f(u), total(n - 1, f), f(n - 1), part_of(n - 1, f, u, below_other(u, n - 1, eu, b)),
                        cong(lambda x: f(x), sym(nat_eq_true(n - 1, t, a))),
                    )
                case (Inr(a), Inl(b)):
                    return two_parts(
                        f(t), f(u), total(n - 1, f), f(n - 1), part_of(n - 1, f, t, below_other(t, n - 1, et, a)),
                        cong(lambda x: f(x), sym(nat_eq_true(n - 1, u, b))),
                    )
                case (Inr(a), Inr(b)):
                    return three_parts(f(t) + f(u), total(n - 1, f), f(n - 1), two_of(
                        n - 1, f, t, u, below_other(t, n - 1, et, a), below_other(u, n - 1, eu, b), apart
                    ))


def six_parts(f: Nat, a: Nat, b: Nat, c: Nat, x: Nat, p: Nat, q: Nat, r: Nat, e: Eq[f, (a + b) + c], g: Eq[x, (p + q) + r]) -> Eq[
    f + x, ((a + p) + (b + q)) + (c + r)
]:
    return linear(e, g)


def total_split(n: Nat, f: Fn[Nat, Nat], a: Fn[Nat, Nat], b: Fn[Nat, Nat], c: Fn[Nat, Nat], e: Pi[Nat, lambda u: Eq[
    f(u), (a(u) + b(u)) + c(u)
]]) -> Eq[total(n, f), (total(n, a) + total(n, b)) + total(n, c)]:
    match n:
        case 0:
            return Refl()
        case _:
            return six_parts(
                total(n - 1, f), total(n - 1, a), total(n - 1, b), total(n - 1, c), f(n - 1), a(n - 1), b(n - 1), c(n - 1),
                total_split(n - 1, f, a, b, c, e), e(n - 1),
            )


# -- the world ---------------------------------------------------------------

class World(Data):
    pass


@dataclass(frozen=True)
class Threads(World):
    """The words that the mutex guards, and what each thread is doing."""
    stop: Bool
    requested: Bool
    owner: Nat
    depth: Nat
    epoch: Nat
    parked: Nat
    exited: Nat
    live: Nat
    next: Nat
    status: Fn[Nat, Status]


def moved(w: World, t: Nat, s: Status) -> Fn[Nat, Status]:
    return setting(w.status, t, s)


def park(w: World, t: Nat) -> World:
    return Threads(w.stop, w.requested, w.owner, w.depth, w.epoch, suc(w.parked), w.exited, w.live, w.next, moved(w, t, Asleep(w.epoch)))


def wake(w: World, t: Nat) -> World:
    return Threads(w.stop, w.requested, w.owner, w.depth, w.epoch, w.parked, w.exited, w.live, w.next, moved(w, t, Running()))


def begin(w: World, t: Nat) -> World:
    return Threads(True, True, t, 1, suc(w.epoch), 0, w.exited, w.live, w.next, moved(w, t, Stopping()))


def admit(w: World, t: Nat) -> World:
    return Threads(w.stop, False, w.owner, w.depth, w.epoch, w.parked, w.exited, w.live, w.next, moved(w, t, Running()))


def deepen(w: World) -> World:
    return Threads(w.stop, w.requested, w.owner, suc(w.depth), w.epoch, w.parked, w.exited, w.live, w.next, w.status)


def lessen(w: World) -> World:
    return Threads(w.stop, w.requested, w.owner, monus(w.depth, 1), w.epoch, w.parked, w.exited, w.live, w.next, w.status)


def resume(w: World) -> World:
    return Threads(False, False, 0, 0, w.epoch, 0, w.exited, w.live, w.next, w.status)


def step_out(w: World, t: Nat) -> World:
    return Threads(w.stop, w.requested, w.owner, w.depth, w.epoch, w.parked, suc(w.exited), w.live, w.next, moved(w, t, Outside()))


def come_back(w: World, t: Nat) -> World:
    return Threads(w.stop, w.requested, w.owner, w.depth, w.epoch, w.parked, monus(w.exited, 1), w.live, w.next, moved(w, t, Running()))


def join(w: World) -> World:
    return Threads(
        w.stop, w.requested, w.owner, w.depth, w.epoch, w.parked, w.exited, suc(w.live), suc(w.next), moved(w, w.next, Running())
    )


def part(w: World, t: Nat) -> World:
    return Threads(w.stop, w.requested, w.owner, w.depth, w.epoch, w.parked, w.exited, monus(w.live, 1), w.next, moved(w, t, Away()))


def only(t: Nat) -> Fn[Nat, Status]:
    return setting(lambda _: Away(), t, Running())


def fork(w: World) -> World:
    """The new process of a fork. The thread that held the world is its only one."""
    return Threads(False, False, 0, 0, w.epoch, 0, 0, 1, w.next, only(w.owner))


def in_blocking(w: World) -> Fn[Nat, Nat]:
    return lambda t: outside(w.status(t))


def in_sleep(w: World) -> Fn[Nat, Nat]:
    return lambda t: asleep(w.epoch, w.status(t))


def registered(w: World) -> Fn[Nat, Nat]:
    return lambda t: alive(w.status(t))


def ready(w: World) -> Bool:
    """What the thread that stops the world waits for."""
    return w.live <= 1 or w.live <= suc(w.parked + w.exited)


class Fair[w: World](Data):
    """The counts are right, and only one thread acts while the world is held."""


@dataclass(frozen=True)
class Counts[w: World](Fair[w]):
    live: Eq[w.live, total(w.next, registered(w))]
    exited: Eq[w.exited, total(w.next, in_blocking(w))]
    parked: Fn[Eq[w.stop, True], Eq[w.parked, total(w.next, in_sleep(w))]]
    fresh: Pi[Nat, lambda t: Fn[Eq[w.next <= t, True], Eq[w.status(t), Away()]]]
    past: Pi[Nat, lambda t: Eq[asleep(suc(w.epoch), w.status(t)), 0]]
    later: Pi[Nat, lambda t: Pi[Nat, lambda e: Fn[Eq[w.status(t), Asleep(e)], Eq[e <= w.epoch, True]]]]
    waiter: Pi[Nat, lambda t: Fn[Eq[waits(w.status(t)), True], And[Eq[w.stop, True], Eq[t, w.owner]]]]
    owner: Fn[Eq[w.stop, True], Eq[w.owner < w.next, True]]
    alone: Fn[Eq[w.stop, True], Eq[waits(w.status(w.owner)), False], Pi[Nat, lambda t: Fn[Eq[t == w.owner, False], Eq[
        acts(w.status(t)), False
    ]]]]
    awake: Fn[Eq[w.stop, True], Eq[sleeps(w.status(w.owner)), False]]


# -- the count decides -------------------------------------------------------

def busy(s: Status) -> Nat:
    return 1 if acts(s) else 0


def older(epoch: Nat, s: Status) -> Nat:
    """Asleep since an earlier stop, and not counted in this one yet."""
    match s:
        case Asleep(e):
            return 0 if e == epoch else 1
        case _:
            return 0


def each_is_one(epoch: Nat, s: Status) -> Eq[alive(s), (asleep(epoch, s) + outside(s)) + (busy(s) + older(epoch, s))]:
    match s:
        case Away():
            return Refl()
        case Running():
            return Refl()
        case Stopping():
            return Refl()
        case Outside():
            return Refl()
        case Asleep(e):
            match e == epoch:
                case True:
                    return Refl()
                case False:
                    return Refl()


def at_most(live: Nat, parked: Nat, exited: Nat, rest: Nat, e: Eq[live, (parked + exited) + rest], r: Eq[
    live <= suc(parked + exited), True
]) -> Eq[rest <= 1, True]:
    return linear(e, r)


def other_side(a: Bool, b: Bool, no: Eq[a, False], e: Eq[a or b, True]) -> Eq[b, True]:
    match no:
        case Refl():
            return e


def at_most_one(live: Nat, parked: Nat, exited: Nat, rest: Nat, e: Eq[live, (parked + exited) + rest], r: Eq[
    live <= 1 or live <= suc(parked + exited), True
], other: Fn[Eq[live <= 1, True], Eq[rest <= 1, True]]) -> Eq[rest <= 1, True]:
    match look(live <= 1):
        case Inl(few):
            return other(few)
        case Inr(more):
            return at_most(live, parked, exited, rest, e, other_side(live <= 1, live <= suc(parked + exited), more, r))


def small(live: Nat, idle: Nat, rest: Nat, e: Eq[live, idle + rest], few: Eq[live <= 1, True]) -> Eq[rest <= 1, True]:
    return linear(e, few)


def none_left(a: Nat, b: Nat, n: Nat, e: Eq[a + b <= n, True], few: Eq[n <= 1, True], one: Eq[1 <= a, True]) -> Eq[b, 0]:
    return linear(e, few, one)


def no_one(extra: Nat, e: Eq[1 + extra, 0]) -> Empty:
    match extra:
        case 0:
            return impossible(e)
        case _:
            return impossible(e)


def not_busy(s: Status, extra: Nat, e: Eq[busy(s) + extra, 0]) -> Eq[acts(s), False]:
    match s:
        case Running():
            return absurd(no_one(extra, e))
        case Stopping():
            return absurd(no_one(extra, e))
        case Away():
            return Refl()
        case Asleep(_):
            return Refl()
        case Outside():
            return Refl()


def one_plus(n: Nat) -> Eq[1 <= 1 + n, True]:
    return linear()


def one_busy(s: Status, extra: Nat, e: Eq[acts(s), True]) -> Eq[1 <= busy(s) + extra, True]:
    match s:
        case Running():
            return one_plus(extra)
        case Stopping():
            return one_plus(extra)
        case Away():
            return impossible(e)
        case Asleep(_):
            return impossible(e)
        case Outside():
            return impossible(e)


def waiting_acts(s: Status, e: Eq[waits(s), True]) -> Eq[acts(s), True]:
    match s:
        case Stopping():
            return Refl()
        case Running():
            return impossible(e)
        case Away():
            return impossible(e)
        case Asleep(_):
            return impossible(e)
        case Outside():
            return impossible(e)


def away_rests(s: Status, e: Eq[s, Away()]) -> Eq[acts(s), False]:
    match e:
        case Refl():
            return Refl()


def spare_part(w: World) -> Fn[Nat, Nat]:
    return lambda t: busy(w.status(t)) + older(w.epoch, w.status(t))


def is_below(n: Nat, t: Nat, e: Eq[n <= t, False]) -> Eq[t < n, True]:
    return linear(e)


def four_sums(live: Nat, parked: Nat, exited: Nat, l: Nat, p: Nat, x: Nat, r: Nat, a: Eq[live, l], b: Eq[parked, p], c: Eq[exited, x], d: Eq[
    l, (p + x) + r
]) -> Eq[live, (parked + exited) + r]:
    return linear(a, b, c, d)


def all_in(
    w: World, t: Nat, live: Eq[w.live, total(w.next, registered(w))], exited: Eq[w.exited, total(w.next, in_blocking(w))],
    parked: Eq[w.parked, total(w.next, in_sleep(w))], fresh: Pi[Nat, lambda t: Fn[Eq[w.next <= t, True], Eq[w.status(t), Away()]]],
    owner: Eq[w.owner < w.next, True], acting: Eq[acts(w.status(w.owner)), True], enough: Eq[ready(w), True], other: Eq[t == w.owner, False],
) -> Eq[acts(w.status(t)), False]:
    """When the counts say so, every other thread sleeps, is in a blocking call or has left."""
    match look(w.next <= t):
        case Inl(never):
            return away_rests(w.status(t), fresh(t)(never))
        case Inr(known):
            return not_busy(w.status(t), older(w.epoch, w.status(t)), none_left(
                spare_part(w)(w.owner), spare_part(w)(t), total(w.next, spare_part(w)),
                two_of(w.next, spare_part(w), w.owner, t, owner, is_below(w.next, t, known), differ(
                    w.owner, t, lambda e: true_is_false(t == w.owner, nat_eq_of_eq(t, w.owner, sym(e)), other)
                )),
                at_most_one(
                    w.live, w.parked, w.exited, total(w.next, spare_part(w)), four_sums(
                        w.live, w.parked, w.exited, total(w.next, registered(w)), total(w.next, in_sleep(w)), total(w.next, in_blocking(w)),
                        total(w.next, spare_part(w)), live, parked, exited,
                        total_split(w.next, registered(w), in_sleep(w), in_blocking(w), spare_part(w), lambda u: each_is_one(
                            w.epoch, w.status(u)
                        )),
                    ), enough, lambda few: small(
                        w.live, w.parked + w.exited, total(w.next, spare_part(w)), four_sums(
                            w.live, w.parked, w.exited, total(w.next, registered(w)), total(w.next, in_sleep(w)), total(w.next, in_blocking(w)),
                            total(w.next, spare_part(w)), live, parked, exited,
                            total_split(w.next, registered(w), in_sleep(w), in_blocking(w), spare_part(w), lambda u: each_is_one(
                                w.epoch, w.status(u)
                            )),
                        ), few,
                    ),
                ),
                one_busy(w.status(w.owner), older(w.epoch, w.status(w.owner)), acting),
            ))
