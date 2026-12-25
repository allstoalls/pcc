"""The runtime's sections do what the protocol's steps do.

``world_source.py`` holds the sections as the runtime's source has them. Each
theorem here takes one, for any thread in a state in which the program can
call it, and gives the steps of the protocol that lead to the same words. It
also says what holds when the function returns, and that a thread that waits
does not run. A subtraction below zero is excluded in each. Numbers have no
upper bound here; the epoch would need 2**63 stops to wrap.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.arithmetic import le_refl, nat_eq_of_eq, nat_eq_refl, nat_eq_true, not_of_false, not_of_true
from pcc.proof.collector_refinement import branch, look, otherwise, true_is_false
from pcc.proof.prelude import And, Both, Empty, Eq, Inl, Inr, Refl, absurd, cong, monus, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible, linear, suc
from pcc.proof.world_runs import (
    Admits, Allowed, Begins, ComesBack, Deepens, Forks, Joins, Lessens, Move, Parks, Parts, Reads, Resumes, Run, StepsOut, Stop, Then, Wakes, Writes,
    learn, perform,
)
from pcc.proof.world_sight import Sight, held
from pcc.proof.world_source import ask, await_others, come_in, go_alone, go_out, leave_for_good, let_go, poll, register
from pcc.proof.world_steps import can_sleep, can_wake, may_return, pick, set_here
from pcc.proof.world_stop import (
    Asleep, Away, Counts, Fair, Outside, Running, Status, Stopping, Threads, World, admit, alive, begin, come_back, deepen, fork, join, lessen, moved, only,
    outside, park, part, part_of, ready, resume, sleeps, step_out, total, waits, wake,
)
from pcc.proof.world_words import Fails, Leaves, Own, Private, Refused, Shared, Turn, Waits, Words, onward


def bit_of(b: Bool) -> Nat:
    return 1 if b else 0


def words_of(w: World) -> Shared:
    return Words(bit_of(w.stop), bit_of(w.requested), w.owner, w.depth, w.epoch, w.parked, w.exited, w.live, w.next)


def own_of(t: Nat, s: Status) -> Private:
    match s:
        case Away():
            return Own(0, 0, 0, 0)
        case Running():
            return Own(t, 0, 0, 0)
        case Stopping():
            return Own(t, 0, 0, 0)
        case Asleep(e):
            return Own(t, 1, e, 1)
        case Outside():
            return Own(t, 0, 0, 2)


def pauses(s: Status) -> Bool:
    match s:
        case Running():
            return False
        case _:
            return True


def doer(w: World, m: Move) -> Nat:
    match m:
        case Reads(t):
            return t
        case Writes(t, _):
            return t
        case Parks(t):
            return t
        case Wakes(t):
            return t
        case Begins(t):
            return t
        case StepsOut(t):
            return t
        case ComesBack(t):
            return t
        case Parts(t):
            return t
        case Joins():
            return w.next
        case _:
            return w.owner


class Steps[w: World, t: Nat, v: World](Data):
    """Steps of one thread."""


@dataclass(frozen=True)
class Rests[w: World, t: Nat](Steps[w, t, w]):
    pass


@dataclass(frozen=True)
class Takes[w: World, t: Nat, v: World](Steps[w, t, v]):
    move: Move
    mine: Eq[doer(w, move), t]
    allowed: Allowed(w, move)
    rest: Steps[perform(w, move), t, v]


class Follows[w: World, t: Nat, r: Turn, done: Fn[World, Nat, Status, Bool]](Data):
    """The section ``r`` of thread ``t`` is some steps of the protocol, and ``done`` holds when it returns."""


@dataclass(frozen=True)
class Returns[w: World, t: Nat, r: Turn, done: Fn[World, Nat, Status, Bool]](Follows[w, t, r, done]):
    after: World
    steps: Steps[w, t, after]
    now: Status
    here: Eq[after.status(t), now]
    back: Nat
    same: Eq[r, Leaves(words_of(after), own_of(t, now), back)]
    good: Eq[done(after)(back)(now), True]


@dataclass(frozen=True)
class Refuses[w: World, t: Nat, r: Turn, done: Fn[World, Nat, Status, Bool]](Follows[w, t, r, done]):
    now: Status
    here: Eq[w.status(t), now]
    same: Eq[r, Refused(words_of(w), own_of(t, now))]


@dataclass(frozen=True)
class Sleeps[w: World, t: Nat, r: Turn, done: Fn[World, Nat, Status, Bool]](Follows[w, t, r, done]):
    after: World
    steps: Steps[w, t, after]
    now: Status
    here: Eq[after.status(t), now]
    same: Eq[r, Waits(words_of(after), own_of(t, now))]
    still: Eq[pauses(now), True]


@dataclass(frozen=True)
class Aborts[w: World, t: Nat, r: Turn, done: Fn[World, Nat, Status, Bool]](Follows[w, t, r, done]):
    same: Eq[r, Fails()]


# -- polling -----------------------------------------------------------------


def runs_again() -> Fn[World, Nat, Status, Bool]:
    return lambda _: lambda _: lambda s: not pauses(s)


def below_of(n: Nat, t: Nat, e: Eq[n <= t, False]) -> Eq[t < n, True]:
    return linear(e)


def one_is_none(e: Eq[1, 0]) -> Empty:
    return impossible(e)


def no_life[A: Type](n: Nat, one: Eq[n, 1], none: Eq[n, 0]) -> A:
    return absurd(one_is_none(trans(sym(one), none)))


def known(w: World, t: Nat, s: Status, fair: Fair[w], here: Eq[w.status(t), s], there: Eq[alive(s), 1]) -> Eq[t < w.next, True]:
    match look(w.next <= t), fair:
        case (Inl(never), Counts(_, _, _, fresh, _, _, _, _, _, _)):
            return no_life(alive(s), there, trans(cong(lambda a: alive(a), trans(sym(here), fresh(t)(never))), Refl()))
        case (Inr(yes), _):
            return below_of(w.next, t, yes)


def waker_lives(s: Status, e: Eq[can_wake(s), True]) -> Eq[alive(s), 1]:
    match s:
        case Running():
            return Refl()
        case Asleep(_):
            return Refl()
        case Away():
            return impossible(e)
        case Stopping():
            return impossible(e)
        case Outside():
            return impossible(e)


# -- polling -----------------------------------------------------------------


def wakes(w: World, t: Nat, s: Status, fair: Fair[w], here: Eq[w.status(t), s], there: Eq[can_wake(s), True], stop: Eq[w.stop, False]) -> Steps[
    w, t, wake(w, t)
]:
    return Takes(Wakes(t), Refl(), Both(stop, Both(
        known(w, t, s, fair, here, waker_lives(s, there)), trans(cong(lambda a: can_wake(a), here), there)
    )), Rests())


def parks(w: World, t: Nat, s: Status, fair: Fair[w], here: Eq[w.status(t), s], there: Eq[can_wake(s), True], stop: Eq[w.stop, True], other: Eq[
    w.owner == t, False
], can: Eq[can_sleep(w.epoch, s), True]) -> Steps[w, t, park(w, t)]:
    return Takes(Parks(t), Refl(), Both(Both(stop, other), Both(
        known(w, t, s, fair, here, waker_lives(s, there)), trans(cong(lambda a: can_sleep(w.epoch, a), here), can)
    )), Rests())


def back_awake[r: Turn](w: World, t: Nat, s: Status, fair: Fair[w], here: Eq[w.status(t), s], there: Eq[can_wake(s), True], stop: Eq[
    w.stop, False
], same: Eq[r, Leaves(words_of(wake(w, t)), own_of(t, Running()), 0)]) -> Follows[w, t, r, runs_again()]:
    return Returns(wake(w, t), wakes(w, t, s, fair, here, there, stop), Running(), set_here(w.status, t, Running()), 0, same, Refl())


def now_sleeps[r: Turn, done: Fn[World, Nat, Status, Bool]](w: World, t: Nat, s: Status, fair: Fair[w], here: Eq[w.status(t), s], there: Eq[
    can_wake(s), True
], stop: Eq[w.stop, True], other: Eq[w.owner == t, False], can: Eq[can_sleep(w.epoch, s), True], same: Eq[
    r, Waits(words_of(park(w, t)), own_of(t, Asleep(w.epoch)))
]) -> Follows[w, t, r, done]:
    return Sleeps(
        park(w, t), parks(w, t, s, fair, here, there, stop, other, can), Asleep(w.epoch), set_here(w.status, t, Asleep(w.epoch)), same, Refl()
    )


def still_sleeps[r: Turn, done: Fn[World, Nat, Status, Bool]](w: World, t: Nat, e: Nat, fair: Fair[w], here: Eq[w.status(t), Asleep(e)], same: Eq[
    r, Waits(words_of(w), own_of(t, Asleep(e)))
]) -> Follows[w, t, r, done]:
    return Sleeps(w, Rests(), Asleep(e), here, same, Refl())


def never_owner[A: Type](w: World, t: Nat, e: Nat, fair: Fair[w], here: Eq[w.status(t), Asleep(e)], stop: Eq[w.stop, True], mine: Eq[w.owner, t]) -> A:
    match fair:
        case Counts(_, _, _, _, _, _, _, _, _, awake):
            return absurd(true_is_false(
                sleeps(w.status(w.owner)), cong(lambda s: sleeps(s), trans(cong(lambda u: w.status(u), mine), here)), awake(stop)
            ))


def step[r: And[Shared, Private], x: And[Shared, Private]](e: Eq[r, x]) -> Eq[
    onward(r, lambda w: lambda o: Waits(w, o)), onward(x, lambda w: lambda o: Waits(w, o))
]:
    match e:
        case Refl():
            return Refl()


def poll_follows(barred: Bool, w: World, t: Nat, s: Status, fair: Fair[w], here: Eq[w.status(t), s], there: Eq[can_wake(s), True]) -> Follows[
    w, t, poll(barred, words_of(w), own_of(t, s)), runs_again()
]:
    match w, s:
        case (_, Away()):
            return impossible(there)
        case (_, Stopping()):
            return impossible(there)
        case (_, Outside()):
            return impossible(there)
        case (Threads(False, requested, owner, depth, epoch, parked, exited, live, next, status), Running()):
            return back_awake(w, t, Running(), fair, here, there, Refl(), Refl())
        case (Threads(False, requested, owner, depth, epoch, parked, exited, live, next, status), Asleep(e)):
            return back_awake(w, t, Asleep(e), fair, here, there, Refl(), Refl())
        case (Threads(True, requested, owner, depth, epoch, parked, exited, live, next, status), Running()):
            match barred, look(owner == t):
                case (_, Inl(mine)):
                    return Returns(w, Rests(), Running(), here, 0, otherwise(not_of_true(owner == t, mine), Refl()), Refl())
                case (True, Inr(other)):
                    return Aborts(branch(not_of_false(owner == t, other), Refl()))
                case (False, Inr(other)):
                    return now_sleeps(w, t, Running(), fair, here, there, Refl(), other, Refl(), branch(not_of_false(owner == t, other), Refl()))
        case (Threads(True, requested, owner, depth, epoch, parked, exited, live, next, status), Asleep(e)):
            match barred, look(owner == t), look(e == epoch):
                case (_, Inl(mine), _):
                    return never_owner(w, t, e, fair, here, Refl(), nat_eq_true(owner, t, mine))
                case (True, Inr(other), _):
                    return Aborts(branch(not_of_false(owner == t, other), Refl()))
                case (False, Inr(other), Inl(this)):
                    return still_sleeps(w, t, e, fair, here, branch(not_of_false(owner == t, other), step(otherwise(not_of_true(e == epoch, this), Refl()))))
                case (False, Inr(other), Inr(old)):
                    return now_sleeps(w, t, Asleep(e), fair, here, there, Refl(), other, not_of_false(e == epoch, old), branch(
                        not_of_false(owner == t, other), step(branch(not_of_false(e == epoch, old), Refl()))
                    ))


# -- stopping the world ------------------------------------------------------


def owns_it() -> Fn[World, Nat, Status, Bool]:
    """The world is held, and the thread that returns runs. ``ask_owner`` adds that it is the owner."""
    return lambda w: lambda _: lambda s: held(w) and not pauses(s)


def steps_join(w: World, t: Nat, v: World, x: World, first: Steps[w, t, v], more: Steps[v, t, x]) -> Steps[w, t, x]:
    match first:
        case Rests():
            return more
        case Takes(move, mine, allowed, rest):
            return Takes(move, mine, allowed, steps_join(perform(w, move), t, v, x, rest, more))


def or_right(a: Bool, b: Bool, e: Eq[b, True]) -> Eq[a or b, True]:
    match a:
        case True:
            return Refl()
        case False:
            return e


def or_left(a: Bool, b: Bool, e: Eq[a, True]) -> Eq[a or b, True]:
    match e:
        case Refl():
            return Refl()


def one_off(live: Nat, idle: Nat, e: Eq[idle < live, False]) -> Eq[suc(live) <= suc(idle), True]:
    return linear(e)


def all_but_one(live: Nat, idle: Nat, e: Eq[idle < monus(live, 1), False]) -> Eq[live <= suc(idle), True]:
    match live:
        case 0:
            return Refl()
        case _:
            return one_off(live - 1, idle, e)


def at_most_one_of(live: Nat, e: Eq[1 < live, False]) -> Eq[live <= 1, True]:
    return linear(e)


def second_false(a: Bool, b: Bool, yes: Eq[a, True], e: Eq[a and b, False]) -> Eq[b, False]:
    match yes:
        case Refl():
            return e


def enough_here(live: Nat, parked: Nat, exited: Nat, e: Eq[1 < live and parked + exited < monus(live, 1), False]) -> Eq[
    live <= 1 or live <= suc(parked + exited), True
]:
    match look(1 < live):
        case Inl(many):
            return or_right(live <= 1, live <= suc(parked + exited), all_but_one(live, parked + exited, second_false(1 < live, parked + exited < monus(live, 1), many, e)))
        case Inr(few):
            return or_left(live <= 1, live <= suc(parked + exited), at_most_one_of(live, few))


def not_under(n: Nat) -> Eq[suc(n) < 1, False]:
    return linear()


def above_none(a: Bool, n: Nat) -> Eq[a and suc(n) < 1, False]:
    match a:
        case True:
            return not_under(n)
        case False:
            return Refl()


def never_below(live: Nat) -> Eq[1 < live and live < 1, False]:
    match live:
        case 0:
            return Refl()
        case _:
            return above_none(1 < live, live - 1)


def admits(w: World, t: Nat, here: Eq[w.status(t), Stopping()], stop: Eq[w.stop, True], mine: Eq[w.owner, t], enough: Eq[
    ready(w), True
]) -> Steps[w, t, admit(w, w.owner)]:
    return Takes(Admits(), mine, Both(stop, Both(trans(cong(lambda u: w.status(u), mine), here), enough)), Rests())


def await_follows(barred: Bool, w: World, t: Nat, here: Eq[w.status(t), Stopping()], stop: Eq[w.stop, True], mine: Eq[w.owner, t]) -> Follows[
    w, t, await_others(barred, words_of(w), own_of(t, Stopping())), owns_it()
]:
    match w:
        case Threads(False, requested, owner, depth, epoch, parked, exited, live, next, status):
            return impossible(stop)
        case Threads(True, requested, owner, depth, epoch, parked, exited, live, next, status):
            match look(1 < live and parked + exited < monus(live, 1)), barred:
                case (Inl(more), True):
                    return Aborts(otherwise(never_below(live), branch(more, Refl())))
                case (Inl(more), False):
                    return Sleeps(w, Rests(), Stopping(), here, otherwise(never_below(live), branch(more, Refl())), Refl())
                case (Inr(all_here), _):
                    return Returns(
                        admit(w, w.owner), admits(w, t, here, Refl(), mine, enough_here(live, parked, exited, all_here)), Running(),
                        trans(cong(lambda u: moved(w, owner, Running())(u), sym(mine)), set_here(status, owner, Running())), 0,
                        otherwise(never_below(live), otherwise(all_here, Refl())),
                        cong(lambda s: not waits(s) and True, set_here(status, owner, Running())),
                    )


def begins(u: World, t: Nat, stop: Eq[u.stop, False], known: Eq[t < u.next, True], runs: Eq[u.status(t), Running()]) -> Steps[u, t, begin(u, t)]:
    return Takes(Begins(t), Refl(), Both(stop, Both(known, runs)), Rests())


def asks(
    barred: Bool, w: World, t: Nat, u: World, first: Steps[w, t, u], runs: Eq[u.status(t), Running()], known: Eq[t < u.next, True], stop: Eq[
        u.stop, False
    ]
) -> Follows[w, t, ask(barred, words_of(u), own_of(t, Running())), owns_it()]:
    match u:
        case Threads(True, requested, owner, depth, epoch, parked, exited, live, next, status):
            return impossible(stop)
        case Threads(False, requested, owner, depth, epoch, parked, exited, live, next, status):
            match look(1 < live and 0 + exited < monus(live, 1)), barred:
                case (Inl(more), True):
                    return Aborts(otherwise(never_below(live), branch(more, Refl())))
                case (Inl(more), False):
                    return Sleeps(
                        begin(u, t), steps_join(w, t, u, begin(u, t), first, begins(u, t, stop, known, runs)), Stopping(),
                        set_here(status, t, Stopping()), otherwise(never_below(live), branch(more, Refl())), Refl(),
                    )
                case (Inr(all_here), _):
                    return Returns(
                        admit(begin(u, t), t), steps_join(w, t, u, admit(begin(u, t), t), first, steps_join(
                            u, t, begin(u, t), admit(begin(u, t), t), begins(u, t, stop, known, runs),
                            admits(begin(u, t), t, set_here(status, t, Stopping()), Refl(), Refl(), enough_here(live, 0, exited, all_here)),
                        )), Running(), set_here(moved(u, t, Stopping()), t, Running()), 0,
                        otherwise(never_below(live), otherwise(all_here, Refl())),
                        cong(lambda s: not waits(s) and True, set_here(moved(u, t, Stopping()), t, Running())),
                    )


def owner_runs(w: World, t: Nat, here: Eq[w.status(t), Running()], mine: Eq[w.owner, t]) -> Eq[w.status(w.owner), Running()]:
    return trans(cong(lambda u: w.status(u), mine), here)


# -- resuming ----------------------------------------------------------------


def ask_follows(barred: Bool, w: World, t: Nat, s: Status, fair: Fair[w], here: Eq[w.status(t), s], there: Eq[can_wake(s), True]) -> Follows[
    w, t, ask(barred, words_of(w), own_of(t, s)), owns_it()
]:
    """What ``pcc_stop_the_world`` does until its first wait, and after each wait for another owner."""
    match w, s:
        case (_, Away()):
            return impossible(there)
        case (_, Stopping()):
            return impossible(there)
        case (_, Outside()):
            return impossible(there)
        case (Threads(False, requested, owner, depth, epoch, parked, exited, live, next, status), Running()):
            return asks(barred, w, t, w, Rests(), here, known(w, t, Running(), fair, here, Refl()), Refl())
        case (Threads(False, requested, owner, depth, epoch, parked, exited, live, next, status), Asleep(e)):
            return asks(
                barred, w, t, wake(w, t), wakes(w, t, Asleep(e), fair, here, there, Refl()), set_here(status, t, Running()),
                known(w, t, Asleep(e), fair, here, Refl()), Refl(),
            )
        case (Threads(True, requested, owner, depth, epoch, parked, exited, live, next, status), Running()):
            match barred, look(owner == t):
                case (_, Inl(mine)):
                    return Returns(
                        deepen(w), Takes(Deepens(), nat_eq_true(owner, t, mine), owner_runs(w, t, here, nat_eq_true(owner, t, mine)), Rests()),
                        Running(), here, 0, otherwise(not_of_true(owner == t, mine), Refl()),
                        cong(lambda s: not waits(s) and True, owner_runs(w, t, here, nat_eq_true(owner, t, mine))),
                    )
                case (True, Inr(other)):
                    return Aborts(branch(not_of_false(owner == t, other), Refl()))
                case (False, Inr(other)):
                    return now_sleeps(w, t, Running(), fair, here, there, Refl(), other, Refl(), branch(not_of_false(owner == t, other), Refl()))
        case (Threads(True, requested, owner, depth, epoch, parked, exited, live, next, status), Asleep(e)):
            match barred, look(owner == t), look(e == epoch):
                case (_, Inl(mine), _):
                    return never_owner(w, t, e, fair, here, Refl(), nat_eq_true(owner, t, mine))
                case (True, Inr(other), _):
                    return Aborts(branch(not_of_false(owner == t, other), Refl()))
                case (False, Inr(other), Inl(this)):
                    return still_sleeps(w, t, e, fair, here, branch(
                        not_of_false(owner == t, other), step(otherwise(not_of_true(e == epoch, this), Refl()))
                    ))
                case (False, Inr(other), Inr(old)):
                    return now_sleeps(w, t, Asleep(e), fair, here, there, Refl(), other, not_of_false(e == epoch, old), branch(
                        not_of_false(owner == t, other), step(branch(not_of_false(e == epoch, old), Refl()))
                    ))


def some_depth(n: Nat, e: Eq[1 < n, True]) -> Eq[n < 1, False]:
    return linear(e)


# -- blocking calls ----------------------------------------------------------


def let_go_follows(barred: Bool, w: World, t: Nat, here: Eq[w.status(t), Running()]) -> Follows[
    w, t, let_go(barred, words_of(w), own_of(t, Running())), runs_again()
]:
    match w:
        case Threads(False, requested, owner, depth, epoch, parked, exited, live, next, status):
            return Refuses(Running(), here, Refl())
        case Threads(True, requested, owner, depth, epoch, parked, exited, live, next, status):
            match look(owner == t), look(1 < depth):
                case (Inr(other), _):
                    return Refuses(Running(), here, branch(not_of_false(owner == t, other), Refl()))
                case (Inl(mine), Inl(nested)):
                    return Returns(
                        lessen(w), Takes(Lessens(), nat_eq_true(owner, t, mine), owner_runs(w, t, here, nat_eq_true(owner, t, mine)), Rests()),
                        Running(), here, 0, otherwise(not_of_true(owner == t, mine), branch(nested, otherwise(some_depth(depth, nested), Refl()))), Refl(),
                    )
                case (Inl(mine), Inr(last)):
                    return Returns(
                        resume(w), Takes(Resumes(), nat_eq_true(owner, t, mine), owner_runs(w, t, here, nat_eq_true(owner, t, mine)), Rests()),
                        Running(), here, 0, otherwise(not_of_true(owner == t, mine), otherwise(last, Refl())), Refl(),
                    )


def is_out() -> Fn[World, Nat, Status, Bool]:
    return lambda _: lambda _: lambda s: outside(s) == 1


def go_out_follows(barred: Bool, w: World, t: Nat, fair: Fair[w], here: Eq[w.status(t), Running()]) -> Follows[
    w, t, go_out(barred, words_of(w), own_of(t, Running())), is_out()
]:
    return Returns(
        step_out(w, t), Takes(StepsOut(t), Refl(), Both(known(w, t, Running(), fair, here, Refl()), here), Rests()), Outside(),
        set_here(w.status, t, Outside()), 1, Refl(), Refl(),
    )


def nested_follows(barred: Bool, w: World, t: Nat, here: Eq[w.status(t), Outside()]) -> Follows[
    w, t, go_out(barred, words_of(w), own_of(t, Outside())), is_out()
]:
    """A blocking call inside another one is not counted again."""
    return Returns(w, Rests(), Outside(), here, 0, Refl(), Refl())


def some_out(n: Nat, a: Nat, x: Nat, e: Eq[n, a], part: Eq[x <= a, True], one: Eq[x, 1]) -> Eq[n < 1, False]:
    return linear(e, part, one)


def one_is_out(w: World, t: Nat, fair: Fair[w], here: Eq[w.status(t), Outside()]) -> Eq[w.exited < 1, False]:
    match fair:
        case Counts(_, exited, _, _, _, _, _, _, _, _):
            return some_out(w.exited, total(w.next, lambda u: outside(w.status(u))), outside(w.status(t)), exited, part_of(
                w.next, lambda u: outside(w.status(u)), t, known(w, t, Outside(), fair, here, Refl())
            ), cong(lambda s: outside(s), here))


def comes(w: World, t: Nat, fair: Fair[w], here: Eq[w.status(t), Outside()], may: Eq[may_return(w, t), True]) -> Steps[w, t, come_back(w, t)]:
    return Takes(ComesBack(t), Refl(), Both(known(w, t, Outside(), fair, here, Refl()), Both(here, may)), Rests())


def come_in_follows(barred: Bool, w: World, t: Nat, fair: Fair[w], here: Eq[w.status(t), Outside()]) -> Follows[
    w, t, come_in(barred, words_of(w), own_of(t, Outside())), runs_again()
]:
    match w:
        case Threads(False, requested, owner, depth, epoch, parked, exited, live, next, status):
            return Returns(
                come_back(w, t), comes(w, t, fair, here, Refl()), Running(), set_here(status, t, Running()), 0,
                otherwise(one_is_out(w, t, fair, here), Refl()), Refl(),
            )
        case Threads(True, requested, owner, depth, epoch, parked, exited, live, next, status):
            match look(owner == t):
                case Inl(mine):
                    return Returns(
                        come_back(w, t), comes(w, t, fair, here, mine), Running(), set_here(status, t, Running()), 0,
                        otherwise(not_of_true(owner == t, mine), otherwise(one_is_out(w, t, fair, here), Refl())), Refl(),
                    )
                case Inr(other):
                    return Sleeps(w, Rests(), Outside(), here, branch(not_of_false(owner == t, other), Refl()), Refl())


# -- joining and leaving -----------------------------------------------------


def joined(first: Nat) -> Fn[World, Nat, Status, Bool]:
    """The function returns the thread's number."""
    return lambda _: lambda back: lambda s: back == first and not pauses(s)


def both_hold(a: Bool, e: Eq[a, True]) -> Eq[a and True, True]:
    match e:
        case Refl():
            return Refl()


def register_follows(barred: Bool, w: World, fair: Fair[w]) -> Follows[w, w.next, register(barred, words_of(w), own_of(w.next, Away())), joined(w.next)]:
    match w, fair:
        case (Threads(True, requested, owner, depth, epoch, parked, exited, live, next, status), Counts(_, _, _, fresh, _, _, _, _, _, _)):
            return Sleeps(w, Rests(), Away(), fresh(next)(le_refl(next)), Refl(), Refl())
        case (Threads(False, requested, owner, depth, epoch, parked, exited, live, next, status), _):
            return Returns(
                join(w), Takes(Joins(), Refl(), Refl(), Rests()), Running(), set_here(status, next, Running()), next, Refl(),
                both_hold(next == next, nat_eq_refl(next)),
            )


def is_away() -> Fn[World, Nat, Status, Bool]:
    return lambda _: lambda _: lambda s: alive(s) == 0


def parted(w: World, t: Nat, fair: Fair[w], here: Eq[w.status(t), Running()]) -> Steps[w, t, part(w, t)]:
    return Takes(Parts(t), Refl(), Both(known(w, t, Running(), fair, here, Refl()), here), Rests())


def leaves_live(live: Nat) -> Eq[suc(live) < 1, False]:
    return linear()


def leave_follows(barred: Bool, w: World, t: Nat, fair: Fair[w], here: Eq[w.status(suc(t)), Running()]) -> Follows[
    w, suc(t), leave_for_good(barred, words_of(w), own_of(suc(t), Running())), is_away()
]:
    """Thread numbers begin at 1."""
    match barred, w:
        case (True, _):
            return Aborts(Refl())
        case (False, Threads(True, requested, owner, depth, epoch, parked, exited, live, next, status)):
            match look(owner == suc(t)), live:
                case (Inl(mine), _):
                    return Aborts(branch(mine, Refl()))
                case (Inr(other), 0):
                    return Returns(part(w, suc(t)), parted(w, suc(t), fair, here), Away(), set_here(status, suc(t), Away()), 0, otherwise(other, Refl()), Refl())
                case (Inr(other), _):
                    return Returns(part(w, suc(t)), parted(w, suc(t), fair, here), Away(), set_here(status, suc(t), Away()), 0, otherwise(other, Refl()), Refl())
        case (False, Threads(False, requested, owner, depth, epoch, parked, exited, live, next, status)):
            match live:
                case 0:
                    return Returns(part(w, suc(t)), parted(w, suc(t), fair, here), Away(), set_here(status, suc(t), Away()), 0, Refl(), Refl())
                case _:
                    return Returns(part(w, suc(t)), parted(w, suc(t), fair, here), Away(), set_here(status, suc(t), Away()), 0, Refl(), Refl())


# -- a fork ------------------------------------------------------------------


def fork_follows(barred: Bool, w: World, t: Nat, stop: Eq[w.stop, True], here: Eq[w.status(t), Running()], mine: Eq[w.owner, t]) -> Follows[
    w, t, go_alone(barred, words_of(w), own_of(t, Running())), runs_again()
]:
    """The new process of a thread that holds the world: it runs, and nobody else is counted."""
    return Returns(
        fork(w), Takes(Forks(), mine, Both(stop, owner_runs(w, t, here, mine)), Rests()), Running(),
        trans(cong(lambda u: only(u)(t), mine), set_here(lambda _: Away(), t, Running())), 0, Refl(), Refl(),
    )


# -- the steps of a section are part of a run --------------------------------


class Reaches[w: World, s: Sight, v: World](Data):
    """A run that ends in the world ``v``, whatever has been seen by then."""


@dataclass(frozen=True)
class By[w: World, s: Sight, v: World](Reaches[w, s, v]):
    seen: Sight
    run: Run[w, s, v, seen]


def as_run(w: World, s: Sight, t: Nat, v: World, steps: Steps[w, t, v]) -> Reaches[w, s, v]:
    """The sections of any threads, one after the other, make a run, so ``world_runs`` holds for them."""
    match steps:
        case Rests():
            return By(s, Stop())
        case Takes(move, _, allowed, rest):
            match as_run(perform(w, move), learn(w, s, move), t, v, rest):
                case By(seen, run):
                    return By(seen, Then(move, allowed, run))


def go_on(w: World, s: Sight, v: World, z: Sight, x: World, run: Run[w, s, v, z], more: Reaches[v, z, x]) -> Reaches[w, s, x]:
    match run:
        case Stop():
            return more
        case Then(move, allowed, rest):
            match go_on(perform(w, move), learn(w, s, move), v, z, x, rest, more):
                case By(seen, longer):
                    return By(seen, Then(move, allowed, longer))
