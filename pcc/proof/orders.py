"""What the memory orders of a lock word and of a reference count buy.

A write is seen by another thread only when one publishes it and the other
takes it over: an atomic with ``release`` publishes all that its thread has
seen, and an atomic with ``acquire`` takes over what was published there.
Nothing is assumed of ``relaxed``. An atomic read-modify-write keeps what was
published before it, as in C11.

``holder_sees``: who takes a lock has seen all that was done under it.
``last_sees``: who drops the last reference has seen every use of the object,
so freeing it races with none.

``order_source.py`` lists the orders that the runtime's source has, and
``runtime_orders`` shows that they are the ones these theorems ask for.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.arithmetic import nat_eq_of_eq, nat_eq_refl, nat_eq_true
from pcc.proof.collector_refinement import look, true_is_false
from pcc.proof.order_source import counts_first, counts_last, gives, takes
from pcc.proof.order_words import Order, acquires, all_acquire, all_release, releases
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Or, Refl, absurd, cong, monus, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible, linear, suc
from pcc.proof.world_sight import both_true, left_of, one_of, or_first, or_second, right_of
from pcc.proof.world_stop import setting, total, total_changed, two_of


def runtime_orders() -> And[And[Eq[all_acquire(takes()), True], Eq[all_release(gives()), True]], And[
    Eq[all_release(counts_first()), True], And[Eq[all_release(counts_last()), True], Eq[all_acquire(counts_last()), True]]
]]:
    """The orders of the source, by computation."""
    return Both(Both(Refl(), Refl()), Both(Refl(), Both(Refl(), Refl())))


# -- a lock ------------------------------------------------------------------


class Lock(Data):
    pass


@dataclass(frozen=True)
class Word(Lock):
    taken: Bool
    holder: Nat
    knows: Fn[Nat, Nat, Bool]
    mail: Fn[Nat, Bool]
    done: Fn[Nat, Bool]
    """The writes made under the lock."""


class LockMove(Data):
    pass


@dataclass(frozen=True)
class Take(LockMove):
    """A compare-and-swap from 0 to 1 that succeeds. One that fails changes nothing."""
    thread: Nat
    order: Order


@dataclass(frozen=True)
class Give(LockMove):
    order: Order


@dataclass(frozen=True)
class Work(LockMove):
    write: Nat


@dataclass(frozen=True)
class Learn(LockMove):
    """A thread sees more, by any other lock."""
    thread: Nat
    more: Fn[Nat, Bool]


def LockAllowed(w: Lock, m: LockMove) -> Type:
    match m:
        case Take(_, o):
            return And[Eq[w.taken, False], Eq[acquires(o), True]]
        case Give(o):
            return And[Eq[w.taken, True], Eq[releases(o), True]]
        case Work(_):
            return Eq[w.taken, True]
        case Learn(_, _):
            return Eq[True, True]


def lock_after(w: Lock, m: LockMove) -> Lock:
    match m:
        case Take(t, o):
            return Word(True, t, lambda u: lambda e: w.knows(u)(e) or (u == t and (acquires(o) and w.mail(e))), w.mail, w.done)
        case Give(o):
            return Word(False, w.holder, w.knows, lambda e: releases(o) and w.knows(w.holder)(e), w.done)
        case Work(x):
            return Word(
                w.taken, w.holder, lambda u: lambda e: w.knows(u)(e) or (u == w.holder and e == x), w.mail, lambda e: w.done(e) or e == x
            )
        case Learn(t, more):
            return Word(w.taken, w.holder, lambda u: lambda e: w.knows(u)(e) or (u == t and more(e)), w.mail, w.done)


class LockGood[w: Lock](Data):
    pass


@dataclass(frozen=True)
class LockSeen[w: Lock](LockGood[w]):
    held: Fn[Eq[w.taken, True], Pi[Nat, lambda e: Fn[Eq[w.done(e), True], Eq[w.knows(w.holder)(e), True]]]]
    free: Fn[Eq[w.taken, False], Pi[Nat, lambda e: Fn[Eq[w.done(e), True], Eq[w.mail(e), True]]]]


def not_both[A: Type](b: Bool, yes: Eq[b, True], no: Eq[b, False]) -> A:
    return absurd(true_is_false(b, yes, no))


def work_seen(w: Lock, x: Nat, held: Pi[Nat, lambda e: Fn[Eq[w.done(e), True], Eq[w.knows(w.holder)(e), True]]], e: Nat, made: Eq[
    w.done(e) or e == x, True
]) -> Eq[w.knows(w.holder)(e) or (w.holder == w.holder and e == x), True]:
    match one_of(w.done(e), e == x, made):
        case Inl(old):
            return or_first(w.knows(w.holder)(e), w.holder == w.holder and e == x, held(e)(old))
        case Inr(new):
            return or_second(w.knows(w.holder)(e), w.holder == w.holder and e == x, both_true(
                w.holder == w.holder, e == x, nat_eq_refl(w.holder), new
            ))


def lock_step(w: Lock, m: LockMove, allowed: LockAllowed(w, m), good: LockGood[w]) -> LockGood[lock_after(w, m)]:
    match m, allowed, good:
        case (Take(t, o), Both(empty, strong), LockSeen(_, free)):
            return LockSeen(
                lambda _: lambda e: lambda made: or_second(w.knows(t)(e), t == t and (acquires(o) and w.mail(e)), both_true(
                    t == t, acquires(o) and w.mail(e), nat_eq_refl(t), both_true(acquires(o), w.mail(e), strong, free(empty)(e)(made))
                )),
                lambda no: not_both(True, Refl(), no),
            )
        case (Give(o), Both(full, strong), LockSeen(held, _)):
            return LockSeen(
                lambda yes: not_both(False, yes, Refl()),
                lambda _: lambda e: lambda made: both_true(releases(o), w.knows(w.holder)(e), strong, held(full)(e)(made)),
            )
        case (Work(x), full, LockSeen(held, _)):
            return LockSeen(
                lambda _: lambda e: lambda made: work_seen(w, x, held(full), e, made), lambda no: not_both(w.taken, full, no)
            )
        case (Learn(t, more), _, LockSeen(held, free)):
            return LockSeen(
                lambda yes: lambda e: lambda made: or_first(w.knows(w.holder)(e), w.holder == t and more(e), held(yes)(e)(made)), free
            )


class LockRun[w: Lock, v: Lock](Data):
    pass


@dataclass(frozen=True)
class LockStop[w: Lock](LockRun[w, w]):
    pass


@dataclass(frozen=True)
class LockThen[w: Lock, v: Lock](LockRun[w, v]):
    move: LockMove
    allowed: LockAllowed(w, move)
    rest: LockRun[lock_after(w, move), v]


def lock_run_good(w: Lock, v: Lock, run: LockRun[w, v], good: LockGood[w]) -> LockGood[v]:
    match run:
        case LockStop():
            return good
        case LockThen(move, allowed, rest):
            return lock_run_good(lock_after(w, move), v, rest, lock_step(w, move, allowed, good))


def new_lock() -> Lock:
    return Word(False, 0, lambda _: lambda _: False, lambda _: False, lambda _: False)


def holder_sees(v: Lock, run: LockRun[new_lock(), v], taken: Eq[v.taken, True], e: Nat, made: Eq[v.done(e), True]) -> Eq[
    v.knows(v.holder)(e), True
]:
    """In every run, the thread that has the lock has seen every write that was made under it."""
    match lock_run_good(new_lock(), v, run, LockSeen(lambda no: not_both(False, no, Refl()), lambda _: lambda _: lambda no: no)):
        case LockSeen(held, _):
            return held(taken)(e)(made)


# -- a reference count -------------------------------------------------------


class Shared(Data):
    pass


@dataclass(frozen=True)
class Object(Shared):
    threads: Nat
    count: Nat
    refs: Fn[Nat, Nat]
    """How many of the references are the thread's."""
    knows: Fn[Nat, Nat, Bool]
    mail: Fn[Nat, Bool]
    used: Fn[Nat, Bool]
    """The reads and writes of the object."""
    keeper: Fn[Nat, Nat]
    """A thread that holds a reference and has seen the use, until the use is published."""


class CountMove(Data):
    pass


@dataclass(frozen=True)
class Use(CountMove):
    thread: Nat
    use: Nat


@dataclass(frozen=True)
class Gain(CountMove):
    """An increment. Its order does not matter: the thread has a reference already."""
    thread: Nat


@dataclass(frozen=True)
class Pass(CountMove):
    """A reference goes to another thread, by a lock, a stop or a slot that one publishes and the other acquires."""
    source: Nat
    target: Nat


@dataclass(frozen=True)
class Drop(CountMove):
    """A decrement of a count above one."""
    thread: Nat
    order: Order


def CountAllowed(s: Shared, m: CountMove) -> Type:
    match m:
        case Use(t, _):
            return And[Eq[t < s.threads, True], Eq[1 <= s.refs(t), True]]
        case Gain(t):
            return And[Eq[t < s.threads, True], Eq[1 <= s.refs(t), True]]
        case Pass(t, u):
            return And[And[Eq[t < s.threads, True], Eq[u < s.threads, True]], And[Eq[1 <= s.refs(t), True], Eq[u == t, False]]]
        case Drop(t, o):
            return And[And[Eq[t < s.threads, True], Eq[1 <= s.refs(t), True]], Eq[releases(o) or 2 <= s.refs(t), True]]


def count_after(s: Shared, m: CountMove) -> Shared:
    match m:
        case Use(t, x):
            return Object(
                s.threads, s.count, s.refs, lambda u: lambda e: s.knows(u)(e) or (u == t and e == x), s.mail, lambda e: s.used(e) or e == x,
                setting(s.keeper, x, t),
            )
        case Gain(t):
            return Object(s.threads, suc(s.count), setting(s.refs, t, suc(s.refs(t))), s.knows, s.mail, s.used, s.keeper)
        case Pass(t, u):
            return Object(
                s.threads, s.count, setting(setting(s.refs, t, monus(s.refs(t), 1)), u, suc(s.refs(u))),
                lambda v: lambda e: s.knows(v)(e) or (v == u and s.knows(t)(e)), s.mail, s.used, lambda e: u if s.keeper(e) == t else s.keeper(e),
            )
        case Drop(t, o):
            return Object(
                s.threads, monus(s.count, 1), setting(s.refs, t, monus(s.refs(t), 1)), s.knows,
                lambda e: s.mail(e) or (releases(o) and s.knows(t)(e)), s.used, s.keeper,
            )


class Kept[s: Shared, e: Nat](Data):
    """A use is published, or a thread that has seen it holds a reference."""


@dataclass(frozen=True)
class Posted[s: Shared, e: Nat](Kept[s, e]):
    mail: Eq[s.mail(e), True]


@dataclass(frozen=True)
class With[s: Shared, e: Nat](Kept[s, e]):
    known: Eq[s.keeper(e) < s.threads, True]
    holds: Eq[1 <= s.refs(s.keeper(e)), True]
    seen: Eq[s.knows(s.keeper(e))(e), True]


class CountGood[s: Shared](Data):
    pass


@dataclass(frozen=True)
class CountSeen[s: Shared](CountGood[s]):
    exact: Eq[s.count, total(s.threads, s.refs)]
    kept: Pi[Nat, lambda e: Fn[Eq[s.used(e), True], Kept[s, e]]]


def chosen[A: Type](b: Bool, x: A, y: A, e: Eq[b, True]) -> Eq[x if b else y, x]:
    match e:
        case Refl():
            return Refl()


def at_nat[A: Type](f: Fn[Nat, A], t: Nat, x: A, u: Nat, e: Eq[u == t, True]) -> Eq[setting(f, t, x)(u), x]:
    return chosen(u == t, x, f(u), e)


def passed_over[A: Type](b: Bool, x: A, y: A, e: Eq[b, False]) -> Eq[x if b else y, y]:
    match e:
        case Refl():
            return Refl()


def off_nat[A: Type](f: Fn[Nat, A], t: Nat, x: A, u: Nat, e: Eq[u == t, False]) -> Eq[setting(f, t, x)(u), f(u)]:
    return passed_over(u == t, x, f(u), e)


def new_total(n: Nat, f: Fn[Nat, Nat], t: Nat, x: Nat, e: Eq[t < n, True]) -> Eq[total(n, setting(f, t, x)) + f(t), total(n, f) + x]:
    return total_changed(n, f, setting(f, t, x), t, x, e, at_nat(f, t, x, t, nat_eq_refl(t)), lambda u: lambda no: off_nat(f, t, x, u, no))


def grows(c: Nat, a: Nat, b: Nat, x: Nat, e: Eq[c, a], f: Eq[b + x, a + suc(x)]) -> Eq[suc(c), b]:
    return linear(e, f)


def none_there(a: Nat, b: Nat, x: Nat, e: Eq[0, a], f: Eq[b + suc(x), a + x]) -> Eq[0, b]:
    return linear(e, f)


def one_there(c: Nat, a: Nat, b: Nat, x: Nat, e: Eq[suc(c), a], f: Eq[b + suc(x), a + x]) -> Eq[c, b]:
    return linear(e, f)


def shrinks(c: Nat, a: Nat, b: Nat, x: Nat, e: Eq[c, a], f: Eq[b + x, a + monus(x, 1)], one: Eq[1 <= x, True]) -> Eq[monus(c, 1), b]:
    match x, c:
        case (0, _):
            return impossible(one)
        case (_, 0):
            return none_there(a, b, x - 1, e, f)
        case (_, _):
            return one_there(c - 1, a, b, x - 1, e, f)


def one_over(c: Nat, a: Nat, b: Nat, d: Nat, x: Nat, y: Nat, e: Eq[c, a], f: Eq[b + suc(x), a + x], g: Eq[d + y, b + suc(y)]) -> Eq[c, d]:
    return linear(e, f, g)


def moves_over(c: Nat, a: Nat, b: Nat, d: Nat, x: Nat, y: Nat, e: Eq[c, a], f: Eq[b + x, a + monus(x, 1)], g: Eq[d + y, b + suc(y)], one: Eq[
    1 <= x, True
]) -> Eq[c, d]:
    match x:
        case 0:
            return impossible(one)
        case _:
            return one_over(c, a, b, d, x - 1, y, e, f, g)


def some_more(n: Nat) -> Eq[1 <= suc(n), True]:
    return linear()


def less_one(n: Nat, e: Eq[2 <= suc(n), True]) -> Eq[1 <= n, True]:
    return linear(e)


def still_some(n: Nat, e: Eq[2 <= n, True]) -> Eq[1 <= monus(n, 1), True]:
    match n:
        case 0:
            return impossible(e)
        case _:
            return less_one(n - 1, e)


def first_one(a: Bool, b: Bool, e: Eq[a or b, True], no: Eq[b, False]) -> Eq[a, True]:
    match one_of(a, b, e):
        case Inl(yes):
            return yes
        case Inr(yes):
            return not_both(b, yes, no)


def use_kept(s: Shared, t: Nat, x: Nat, known: Eq[t < s.threads, True], holds: Eq[1 <= s.refs(t), True], kept: Pi[Nat, lambda e: Fn[
    Eq[s.used(e), True], Kept[s, e]
]], e: Nat, made: Eq[s.used(e) or e == x, True]) -> Kept[count_after(s, Use(t, x)), e]:
    match look(e == x):
        case Inl(new):
            return With(
                trans(cong(lambda k: k < s.threads, at_nat(s.keeper, x, t, e, new)), known),
                trans(cong(lambda k: 1 <= s.refs(k), at_nat(s.keeper, x, t, e, new)), holds),
                trans(cong(lambda k: s.knows(k)(e) or (k == t and e == x), at_nat(s.keeper, x, t, e, new)), or_second(
                    s.knows(t)(e), t == t and e == x, both_true(t == t, e == x, nat_eq_refl(t), new)
                )),
            )
        case Inr(old):
            match kept(e)(first_one(s.used(e), e == x, made, old)):
                case Posted(mail):
                    return Posted(mail)
                case With(k, h, seen):
                    return With(
                        trans(cong(lambda v: v < s.threads, off_nat(s.keeper, x, t, e, old)), k),
                        trans(cong(lambda v: 1 <= s.refs(v), off_nat(s.keeper, x, t, e, old)), h),
                        trans(cong(lambda v: s.knows(v)(e) or (v == t and e == x), off_nat(s.keeper, x, t, e, old)), or_first(
                            s.knows(s.keeper(e))(e), s.keeper(e) == t and e == x, seen
                        )),
                    )


def gain_kept(s: Shared, t: Nat, e: Nat, kept: Kept[s, e]) -> Kept[count_after(s, Gain(t)), e]:
    match kept:
        case Posted(mail):
            return Posted(mail)
        case With(known, holds, seen):
            match look(s.keeper(e) == t):
                case Inl(same):
                    return With(known, trans(cong(lambda n: 1 <= n, at_nat(s.refs, t, suc(s.refs(t)), s.keeper(e), same)), some_more(s.refs(t))), seen)
                case Inr(no):
                    return With(known, trans(cong(lambda n: 1 <= n, off_nat(s.refs, t, suc(s.refs(t)), s.keeper(e), no)), holds), seen)


def drop_kept(s: Shared, t: Nat, o: Order, e: Nat, kept: Kept[s, e], strong: Eq[releases(o) or 2 <= s.refs(t), True]) -> Kept[
    count_after(s, Drop(t, o)), e
]:
    match kept:
        case Posted(mail):
            return Posted(or_first(s.mail(e), releases(o) and s.knows(t)(e), mail))
        case With(known, holds, seen):
            match look(s.keeper(e) == t), one_of(releases(o), 2 <= s.refs(t), strong):
                case (Inr(no), _):
                    return With(known, trans(cong(lambda n: 1 <= n, off_nat(s.refs, t, monus(s.refs(t), 1), s.keeper(e), no)), holds), seen)
                case (Inl(same), Inl(publishes)):
                    return Posted(or_second(s.mail(e), releases(o) and s.knows(t)(e), both_true(releases(o), s.knows(t)(e), publishes, trans(
                        cong(lambda k: s.knows(k)(e), sym(nat_eq_true(s.keeper(e), t, same))), seen
                    ))))
                case (Inl(same), Inr(two)):
                    return With(known, trans(
                        cong(lambda n: 1 <= n, at_nat(s.refs, t, monus(s.refs(t), 1), s.keeper(e), same)), still_some(s.refs(t), two)
                    ), seen)


def given(s: Shared, t: Nat, u: Nat, e: Nat, now: Eq[count_after(s, Pass(t, u)).keeper(e), u], there: Eq[u < s.threads, True], seen: Eq[
    s.knows(t)(e), True
]) -> Kept[count_after(s, Pass(t, u)), e]:
    return With(
        trans(cong(lambda k: k < s.threads, now), there),
        trans(cong(lambda k: 1 <= count_after(s, Pass(t, u)).refs(k), now), trans(cong(lambda n: 1 <= n, at_nat(
            setting(s.refs, t, monus(s.refs(t), 1)), u, suc(s.refs(u)), u, nat_eq_refl(u)
        )), some_more(s.refs(u)))),
        trans(cong(lambda k: s.knows(k)(e) or (k == u and s.knows(t)(e)), now), or_second(
            s.knows(u)(e), u == u and s.knows(t)(e), both_true(u == u, s.knows(t)(e), nat_eq_refl(u), seen)
        )),
    )


def others_hold(s: Shared, t: Nat, u: Nat, k: Nat, no: Eq[k == t, False], holds: Eq[1 <= s.refs(k), True]) -> Eq[
    1 <= count_after(s, Pass(t, u)).refs(k), True
]:
    match look(k == u):
        case Inl(same):
            return trans(cong(lambda n: 1 <= n, at_nat(setting(s.refs, t, monus(s.refs(t), 1)), u, suc(s.refs(u)), k, same)), some_more(s.refs(u)))
        case Inr(other):
            return trans(cong(lambda n: 1 <= n, trans(
                off_nat(setting(s.refs, t, monus(s.refs(t), 1)), u, suc(s.refs(u)), k, other), off_nat(s.refs, t, monus(s.refs(t), 1), k, no)
            )), holds)


def pass_kept(s: Shared, t: Nat, u: Nat, e: Nat, there: Eq[u < s.threads, True], kept: Kept[s, e]) -> Kept[count_after(s, Pass(t, u)), e]:
    match kept:
        case Posted(mail):
            return Posted(mail)
        case With(known, holds, seen):
            match look(s.keeper(e) == t):
                case Inl(same):
                    return given(s, t, u, e, chosen(s.keeper(e) == t, u, s.keeper(e), same), there, trans(
                        cong(lambda k: s.knows(k)(e), sym(nat_eq_true(s.keeper(e), t, same))), seen
                    ))
                case Inr(no):
                    return With(
                        trans(cong(lambda k: k < s.threads, passed_over(s.keeper(e) == t, u, s.keeper(e), no)), known),
                        trans(cong(lambda k: 1 <= count_after(s, Pass(t, u)).refs(k), passed_over(s.keeper(e) == t, u, s.keeper(e), no)), others_hold(
                            s, t, u, s.keeper(e), no, holds
                        )),
                        trans(cong(lambda k: s.knows(k)(e) or (k == u and s.knows(t)(e)), passed_over(s.keeper(e) == t, u, s.keeper(e), no)), or_first(
                            s.knows(s.keeper(e))(e), s.keeper(e) == u and s.knows(t)(e), seen
                        )),
                    )


def count_step(s: Shared, m: CountMove, allowed: CountAllowed(s, m), good: CountGood[s]) -> CountGood[count_after(s, m)]:
    match m, allowed, good:
        case (Use(t, x), Both(known, holds), CountSeen(exact, kept)):
            return CountSeen(exact, lambda e: lambda made: use_kept(s, t, x, known, holds, kept, e, made))
        case (Gain(t), Both(known, holds), CountSeen(exact, kept)):
            return CountSeen(
                grows(s.count, total(s.threads, s.refs), total(s.threads, setting(s.refs, t, suc(s.refs(t)))), s.refs(t), exact, new_total(
                    s.threads, s.refs, t, suc(s.refs(t)), known
                )), lambda e: lambda made: gain_kept(s, t, e, kept(e)(made)),
            )
        case (Drop(t, o), Both(Both(known, holds), strong), CountSeen(exact, kept)):
            return CountSeen(
                shrinks(s.count, total(s.threads, s.refs), total(s.threads, setting(s.refs, t, monus(s.refs(t), 1))), s.refs(t), exact, new_total(
                    s.threads, s.refs, t, monus(s.refs(t), 1), known
                ), holds), lambda e: lambda made: drop_kept(s, t, o, e, kept(e)(made), strong),
            )
        case (Pass(t, u), Both(Both(known, there), Both(holds, other)), CountSeen(exact, kept)):
            return CountSeen(
                moves_over(
                    s.count, total(s.threads, s.refs), total(s.threads, setting(s.refs, t, monus(s.refs(t), 1))),
                    total(s.threads, setting(setting(s.refs, t, monus(s.refs(t), 1)), u, suc(s.refs(u)))), s.refs(t), s.refs(u), exact,
                    new_total(s.threads, s.refs, t, monus(s.refs(t), 1), known), trans(
                        cong(lambda n: total(s.threads, setting(setting(s.refs, t, monus(s.refs(t), 1)), u, suc(s.refs(u)))) + n, sym(
                            off_nat(s.refs, t, monus(s.refs(t), 1), u, other)
                        )), new_total(s.threads, setting(s.refs, t, monus(s.refs(t), 1)), u, suc(s.refs(u)), there),
                    ), holds,
                ), lambda e: lambda made: pass_kept(s, t, u, e, there, kept(e)(made)),
            )


class CountRun[s: Shared, v: Shared](Data):
    pass


@dataclass(frozen=True)
class CountStop[s: Shared](CountRun[s, s]):
    pass


@dataclass(frozen=True)
class CountThen[s: Shared, v: Shared](CountRun[s, v]):
    move: CountMove
    allowed: CountAllowed(s, move)
    rest: CountRun[count_after(s, move), v]


def count_run_good(s: Shared, v: Shared, run: CountRun[s, v], good: CountGood[s]) -> CountGood[v]:
    match run:
        case CountStop():
            return good
        case CountThen(move, allowed, rest):
            return count_run_good(count_after(s, move), v, rest, count_step(s, move, allowed, good))


def new_object(more: Nat) -> Shared:
    """Thread 0 made it. Any number of other threads exist."""
    return Object(
        suc(more), 1, lambda t: 1 if t == 0 else 0, lambda _: lambda _: False, lambda _: False, lambda _: False, lambda _: 0
    )


def none_after(more: Nat) -> Eq[1, total(suc(more), lambda t: 1 if t == 0 else 0)]:
    match more:
        case 0:
            return Refl()
        case _:
            return none_after(more - 1)


def only_one(a: Nat, b: Nat, n: Nat, e: Eq[a + b <= n, True], one: Eq[n, 1], x: Eq[1 <= a, True], y: Eq[1 <= b, True]) -> Eq[True, False]:
    return linear(e, one, x, y)


def last_sees(
    more: Nat, s: Shared, run: CountRun[new_object(more), s], t: Nat, o: Order, known: Eq[t < s.threads, True], holds: Eq[1 <= s.refs(t), True],
    last: Eq[s.count, 1], strong: Eq[acquires(o), True], e: Nat, made: Eq[s.used(e), True],
) -> Eq[s.knows(t)(e) or (acquires(o) and s.mail(e)), True]:
    """In every run, the thread that drops the last reference has then seen every use of the object."""
    match count_run_good(new_object(more), s, run, CountSeen(none_after(more), lambda _: lambda no: not_both(False, no, Refl()))):
        case CountSeen(exact, kept):
            match kept(e)(made):
                case Posted(mail):
                    return or_second(s.knows(t)(e), acquires(o) and s.mail(e), both_true(acquires(o), s.mail(e), strong, mail))
                case With(there, has, seen):
                    match look(t == s.keeper(e)):
                        case Inl(same):
                            return or_first(s.knows(t)(e), acquires(o) and s.mail(e), trans(
                                cong(lambda k: s.knows(k)(e), nat_eq_true(t, s.keeper(e), same)), seen
                            ))
                        case Inr(other):
                            return not_both(True, Refl(), only_one(
                                s.refs(t), s.refs(s.keeper(e)), total(s.threads, s.refs), two_of(s.threads, s.refs, t, s.keeper(e), known, there, other),
                                trans(sym(exact), last), holds, has,
                            ))
