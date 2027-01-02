"""While the word says that one thread runs, no other thread runs.

Most threads of a program wait most of the time. ``pcc_one_runs`` is 1 while
all but one do; the one that runs then leaves out the locks of containers and
counts without atomic steps. Unlike ``pcc_sole_thread`` the word goes back to
1 again and again, so this has to be told of any run:

* ``no_other``: in every state in which the word is 1, a thread that runs is
  the thread that set it. So each time that the word is 1 is a run of
  ``sole_thread.py`` from its entry on, and the end of it is ``Leave``;
* ``released_as_taken``: a thread that holds a lock finds the word 0 at the
  unlock, and releases it;
* ``left_as_left``: a thread inside a transaction without the lock finds the
  word 1 at the unlock, and leaves the lock alone.

``one_runs_source.py`` has what the thread kernel asks before each move,
translated from its source.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collector_refinement import look
from pcc.proof.one_runs_source import (
    begins_alone, ends_outside_transactions, lock_asks_the_word, nobody_else_writes, rests_after_the_end, wakes_after_the_end,
)
from pcc.proof.orders import at_nat, not_both, off_nat
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, linear, suc
from pcc.proof.world_stop import setting


class Process(Data):
    pass


@dataclass(frozen=True)
class State(Process):
    runs: Fn[Nat, Bool]
    """The thread is registered and in no blocking region."""
    one: Bool
    """The word."""
    owner: Nat
    """The thread that set the word."""
    locked: Fn[Nat, Bool]
    """The thread holds the lock of a container."""
    holds: Nat
    """How many transactions the owner is in without a lock."""


class Move(Data):
    pass


@dataclass(frozen=True)
class Begin(Move):
    """``_one_runs_begin``."""
    thread: Nat


@dataclass(frozen=True)
class End(Move):
    """``_one_runs_end``."""


@dataclass(frozen=True)
class Wake(Move):
    """A thread leaves its blocking region, or registers."""
    thread: Nat


@dataclass(frozen=True)
class Rest(Move):
    """A thread enters a blocking region, or ends."""
    thread: Nat


@dataclass(frozen=True)
class Lock(Move):
    """The word was 0 when the thread asked for the lock."""
    thread: Nat


@dataclass(frozen=True)
class Unlock(Move):
    thread: Nat


@dataclass(frozen=True)
class LeaveOut(Move):
    """The word was 1 when the thread asked for the lock."""


@dataclass(frozen=True)
class LeaveOutEnd(Move):
    before: Nat


def Allowed(s: Process, m: Move) -> Type:
    match m:
        case Begin(t):
            return And[And[Eq[s.one, False], Eq[s.locked(t), False]], Pi[Nat, lambda u: Fn[Eq[s.runs(u), True], Eq[u, t]]]]
        case End():
            return Eq[s.holds, 0]
        case Wake(_):
            return Eq[s.one, False]
        case Rest(t):
            return And[Eq[s.one, False], Eq[s.locked(t), False]]
        case Lock(t):
            return And[Eq[s.one, False], Eq[s.runs(t), True]]
        case Unlock(t):
            return Eq[s.locked(t), True]
        case LeaveOut():
            return Eq[s.one, True]
        case LeaveOutEnd(n):
            return Eq[s.holds, suc(n)]


def after(s: Process, m: Move) -> Process:
    match m:
        case Begin(t):
            return State(s.runs, True, t, s.locked, s.holds)
        case End():
            return State(s.runs, False, s.owner, s.locked, s.holds)
        case Wake(t):
            return State(setting(s.runs, t, True), s.one, s.owner, s.locked, s.holds)
        case Rest(t):
            return State(setting(s.runs, t, False), s.one, s.owner, s.locked, s.holds)
        case Lock(t):
            return State(s.runs, s.one, s.owner, setting(s.locked, t, True), s.holds)
        case Unlock(t):
            return State(s.runs, s.one, s.owner, setting(s.locked, t, False), s.holds)
        case LeaveOut():
            return State(s.runs, s.one, s.owner, s.locked, suc(s.holds))
        case LeaveOutEnd(n):
            return State(s.runs, s.one, s.owner, s.locked, n)


class Good[s: Process](Data):
    pass


@dataclass(frozen=True)
class Kept[s: Process](Good[s]):
    single: Fn[Eq[s.one, True], Pi[Nat, lambda u: Fn[Eq[s.runs(u), True], Eq[u, s.owner]]]]
    real: Pi[Nat, lambda u: Fn[Eq[s.locked(u), True], And[Eq[s.one, False], Eq[s.runs(u), True]]]]
    """A lock is held by a thread that runs, while the word is 0."""
    inside: Fn[Eq[s.one, False], Eq[s.holds, 0]]
    """A transaction without the lock is one while the word is 1."""


def right_of_both[A: Type, B: Type](p: And[A, B]) -> B:
    match p:
        case Both(_, b):
            return b


def moved(f: Fn[Nat, Bool], t: Nat, u: Nat, e: Eq[u, t], b: Bool, here: Eq[f(u), b]) -> Eq[f(t), b]:
    match e:
        case Refl():
            return here


def moved_back(f: Fn[Nat, Bool], t: Nat, u: Nat, e: Eq[u, t], b: Bool, here: Eq[f(t), b]) -> Eq[f(u), b]:
    match e:
        case Refl():
            return here


def after_begin(s: Process, t: Nat, free: Eq[s.locked(t), False], only: Pi[Nat, lambda u: Fn[Eq[s.runs(u), True], Eq[u, t]]], good: Good[s]) -> Good[
    after(s, Begin(t))
]:
    match good:
        case Kept(_, real, _):
            return Kept(
                lambda _: only,
                lambda u: lambda has: not_both(s.locked(t), moved(s.locked, t, u, only(u)(right_of_both(real(u)(has))), True, has), free),
                lambda no: not_both(True, Refl(), no),
            )


def after_end(s: Process, none: Eq[s.holds, 0], good: Good[s]) -> Good[after(s, End())]:
    match good:
        case Kept(_, real, _):
            return Kept(
                lambda yes: not_both(False, yes, Refl()), lambda u: lambda has: Both(Refl(), right_of_both(real(u)(has))), lambda _: none,
            )


def wake_runs(s: Process, t: Nat, u: Nat, no: Eq[s.one, False], runs: Eq[s.runs(u), True]) -> And[Eq[s.one, False], Eq[setting(s.runs, t, True)(u), True]]:
    match look(u == t):
        case Inl(e):
            return Both(no, at_nat(s.runs, t, True, u, e))
        case Inr(e):
            return Both(no, trans(off_nat(s.runs, t, True, u, e), runs))


def after_wake(s: Process, t: Nat, no: Eq[s.one, False], good: Good[s]) -> Good[after(s, Wake(t))]:
    match good:
        case Kept(_, real, inside):
            return Kept(
                lambda yes: not_both(s.one, yes, no), lambda u: lambda has: wake_runs(s, t, u, no, right_of_both(real(u)(has))), inside,
            )


def rest_runs(s: Process, t: Nat, u: Nat, no: Eq[s.one, False], free: Eq[s.locked(t), False], has: Eq[s.locked(u), True], runs: Eq[
    s.runs(u), True
]) -> And[Eq[s.one, False], Eq[setting(s.runs, t, False)(u), True]]:
    match look(u == t):
        case Inl(e):
            return not_both(s.locked(t), moved(s.locked, t, u, nat_eq_true(u, t, e), True, has), free)
        case Inr(e):
            return Both(no, trans(off_nat(s.runs, t, False, u, e), runs))


def after_rest(s: Process, t: Nat, no: Eq[s.one, False], free: Eq[s.locked(t), False], good: Good[s]) -> Good[after(s, Rest(t))]:
    match good:
        case Kept(_, real, inside):
            return Kept(
                lambda yes: not_both(s.one, yes, no),
                lambda u: lambda has: rest_runs(s, t, u, no, free, has, right_of_both(real(u)(has))), inside,
            )


def lock_runs(s: Process, t: Nat, u: Nat, no: Eq[s.one, False], runs: Eq[s.runs(t), True], real: Fn[
    Eq[s.locked(u), True], And[Eq[s.one, False], Eq[s.runs(u), True]]
], has: Eq[setting(s.locked, t, True)(u), True]) -> And[Eq[s.one, False], Eq[s.runs(u), True]]:
    match look(u == t):
        case Inl(e):
            return Both(no, moved_back(s.runs, t, u, nat_eq_true(u, t, e), True, runs))
        case Inr(e):
            return real(trans(sym(off_nat(s.locked, t, True, u, e)), has))


def after_lock(s: Process, t: Nat, no: Eq[s.one, False], runs: Eq[s.runs(t), True], good: Good[s]) -> Good[after(s, Lock(t))]:
    match good:
        case Kept(single, real, inside):
            return Kept(single, lambda u: lambda has: lock_runs(s, t, u, no, runs, real(u), has), inside)


def unlock_runs(s: Process, t: Nat, u: Nat, real: Fn[Eq[s.locked(u), True], And[Eq[s.one, False], Eq[s.runs(u), True]]], has: Eq[
    setting(s.locked, t, False)(u), True
]) -> And[Eq[s.one, False], Eq[s.runs(u), True]]:
    match look(u == t):
        case Inl(e):
            return not_both(setting(s.locked, t, False)(u), has, at_nat(s.locked, t, False, u, e))
        case Inr(e):
            return real(trans(sym(off_nat(s.locked, t, False, u, e)), has))


def after_unlock(s: Process, t: Nat, good: Good[s]) -> Good[after(s, Unlock(t))]:
    match good:
        case Kept(single, real, inside):
            return Kept(single, lambda u: lambda has: unlock_runs(s, t, u, real(u), has), inside)


def after_leave_out(s: Process, yes: Eq[s.one, True], good: Good[s]) -> Good[after(s, LeaveOut())]:
    match good:
        case Kept(single, real, _):
            return Kept(single, real, lambda no: not_both(s.one, yes, no))


def none_before(h: Nat, n: Nat, some: Eq[h, suc(n)], none: Eq[h, 0]) -> Eq[n, 0]:
    return linear(some, none)


def after_leave_out_end(s: Process, n: Nat, some: Eq[s.holds, suc(n)], good: Good[s]) -> Good[after(s, LeaveOutEnd(n))]:
    match good:
        case Kept(single, real, inside):
            return Kept(single, real, lambda no: none_before(s.holds, n, some, inside(no)))


def step(s: Process, m: Move, allowed: Allowed(s, m), good: Good[s]) -> Good[after(s, m)]:
    match m, allowed:
        case (Begin(t), Both(Both(_, free), only)):
            return after_begin(s, t, free, only, good)
        case (End(), none):
            return after_end(s, none, good)
        case (Wake(t), no):
            return after_wake(s, t, no, good)
        case (Rest(t), Both(no, free)):
            return after_rest(s, t, no, free, good)
        case (Lock(t), Both(no, runs)):
            return after_lock(s, t, no, runs, good)
        case (Unlock(t), _):
            return after_unlock(s, t, good)
        case (LeaveOut(), yes):
            return after_leave_out(s, yes, good)
        case (LeaveOutEnd(n), some):
            return after_leave_out_end(s, n, some, good)


class Run[s: Process, v: Process](Data):
    pass


@dataclass(frozen=True)
class Stop[s: Process](Run[s, s]):
    pass


@dataclass(frozen=True)
class Then[s: Process, v: Process](Run[s, v]):
    move: Move
    allowed: Allowed(s, move)
    rest: Run[after(s, move), v]


def run_good(s: Process, v: Process, run: Run[s, v], good: Good[s]) -> Good[v]:
    match run:
        case Stop():
            return good
        case Then(move, allowed, rest):
            return run_good(after(s, move), v, rest, step(s, move, allowed, good))


def started(first: Nat) -> Process:
    """The first thread has registered, no other one has, and the word is 0."""
    return State(lambda u: u == first, False, first, lambda _: False, 0)


def started_good(first: Nat) -> Good[started(first)]:
    return Kept(lambda yes: not_both(False, yes, Refl()), lambda _: lambda has: not_both(False, has, Refl()), lambda _: Refl())


def no_other(first: Nat, v: Process, run: Run[started(first), v], yes: Eq[v.one, True], u: Nat, runs: Eq[v.runs(u), True]) -> Eq[u, v.owner]:
    """While the word is 1 only the thread that set it runs."""
    match run_good(started(first), v, run, started_good(first)):
        case Kept(single, _, _):
            return single(yes)(u)(runs)


def released_as_taken(first: Nat, v: Process, run: Run[started(first), v], t: Nat, has: Eq[v.locked(t), True]) -> Eq[v.one, False]:
    """The unlock of a lock that was taken finds the word 0."""
    match run_good(started(first), v, run, started_good(first)):
        case Kept(_, real, _):
            match real(t)(has):
                case Both(no, _):
                    return no


def moved_nat(h: Nat, none: Eq[h, 0]) -> Eq[h == 0, True]:
    match none:
        case Refl():
            return Refl()


def suc_is_not(h: Nat, n: Nat, some: Eq[h, suc(n)]) -> Eq[h == 0, False]:
    match some:
        case Refl():
            return Refl()


def some_is_none(h: Nat, n: Nat, b: Bool, some: Eq[h, suc(n)], none: Eq[h, 0]) -> Eq[b, True]:
    return not_both(h == 0, moved_nat(h, none), suc_is_not(h, n, some))


def left_as_left(first: Nat, v: Process, run: Run[started(first), v], n: Nat, some: Eq[v.holds, suc(n)]) -> Eq[v.one, True]:
    """The unlock of a transaction that left the lock out finds the word 1."""
    match look(v.one):
        case Inl(yes):
            return yes
        case Inr(no):
            match run_good(started(first), v, run, started_good(first)):
                case Kept(_, _, inside):
                    return some_is_none(v.holds, n, v.one, some, inside(no))


def as_modelled() -> And[
    And[And[Eq[begins_alone(), True], Eq[ends_outside_transactions(), True]], And[Eq[wakes_after_the_end(), True], Eq[rests_after_the_end(), True]]],
    And[Eq[lock_asks_the_word(), True], Eq[nobody_else_writes(), True]],
]:
    """The thread kernel makes the moves as they are allowed here, and no others."""
    return Both(Both(Both(Refl(), Refl()), Both(Refl(), Refl())), Both(Refl(), Refl()))
