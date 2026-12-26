"""Two collections never run at once.

A collection lets the world run while its finalizers do, and keeps its batch
and the table of tracked objects meanwhile. Another thread that wants to
collect stops the world just then. If it began too, it would judge the same
objects, free the batch of the first and the nodes that name it.

The word ``py_gc_collecting`` keeps it out, if the thread reads it after it has
stopped the world: an answer from before the stop can be old. ``one_at_a_time``:
in every run two threads that are inside a collection are the same thread, so
``the_batch_is_kept``: nobody else judges or frees while the finalizers run.
``collection_entry_source.py`` has what the runtime does after the stop, and
``as_modelled`` checks the places that write the word.

``heap_safety.py`` proves what one collection may free. It begins one only when
none runs, and this module is why it may.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_of_eq, nat_eq_true
from pcc.proof.collection_entry_source import (
    begins_with_the_world_stopped, ends_before_the_world_runs, enters, keeps_it_while_finalizers_run, nobody_else_writes,
)
from pcc.proof.collector_refinement import look
from pcc.proof.orders import at_nat, not_both, off_nat
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Or, Refl, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type
from pcc.proof.world_stop import setting


class Process(Data):
    pass


@dataclass(frozen=True)
class State(Process):
    stopped: Bool
    owner: Nat
    """The thread that stopped the world last."""
    collecting: Bool
    """The word."""
    holder: Nat
    """The thread that wrote it. The runtime does not keep this."""
    judges: Fn[Nat, Bool]
    """The thread is in its collection with the world stopped."""
    finalizes: Fn[Nat, Bool]
    """The thread is in its collection and lets the world run."""


class Move(Data):
    pass


@dataclass(frozen=True)
class Stop(Move):
    """Any thread stops a running world, whatever it read before."""
    thread: Nat


@dataclass(frozen=True)
class Enter(Move):
    """The thread that has just stopped the world wants to collect: ``enters`` decides."""
    thread: Nat


@dataclass(frozen=True)
class Resume(Move):
    """A stop that was for something else ends."""
    thread: Nat


@dataclass(frozen=True)
class Open(Move):
    """The world runs for the finalizers."""
    thread: Nat


@dataclass(frozen=True)
class Close(Move):
    """The finalizers are done and the thread has the world stopped again."""
    thread: Nat


@dataclass(frozen=True)
class End(Move):
    thread: Nat


def Allowed(s: Process, m: Move) -> Type:
    match m:
        case Stop(_):
            return Eq[s.stopped, False]
        case Enter(t):
            return And[Eq[s.owner, t], And[Eq[s.stopped, True], And[Eq[s.judges(t), False], Eq[s.finalizes(t), False]]]]
        case Resume(t):
            return And[Eq[s.owner, t], Eq[s.judges(t), False]]
        case Open(t):
            return Eq[s.judges(t), True]
        case Close(t):
            return And[Eq[s.owner, t], And[Eq[s.stopped, True], Eq[s.finalizes(t), True]]]
        case End(t):
            return Eq[s.judges(t), True]


def after(s: Process, m: Move) -> Process:
    match m:
        case Stop(t):
            return State(True, t, s.collecting, s.holder, s.judges, s.finalizes)
        case Enter(t):
            if enters(s.collecting):
                return State(True, s.owner, True, t, setting(s.judges, t, True), s.finalizes)
            return State(False, s.owner, s.collecting, s.holder, s.judges, s.finalizes)
        case Resume(_):
            return State(False, s.owner, s.collecting, s.holder, s.judges, s.finalizes)
        case Open(t):
            return State(False, s.owner, s.collecting, s.holder, setting(s.judges, t, False), setting(s.finalizes, t, True))
        case Close(t):
            return State(True, s.owner, s.collecting, s.holder, setting(s.judges, t, True), setting(s.finalizes, t, False))
        case End(t):
            return State(False, s.owner, False, s.holder, setting(s.judges, t, False), s.finalizes)


class Good[s: Process](Data):
    pass


@dataclass(frozen=True)
class Kept[s: Process](Good[s]):
    judged: Pi[Nat, lambda t: Fn[
        Eq[s.judges(t), True], And[And[Eq[s.collecting, True], Eq[s.holder, t]], And[Eq[s.stopped, True], Eq[s.owner, t]]]
    ]]
    finalized: Pi[Nat, lambda t: Fn[
        Eq[s.finalizes(t), True], And[And[Eq[s.collecting, True], Eq[s.holder, t]], Eq[s.judges(t), False]]
    ]]


def first[A: Type, B: Type](p: And[A, B]) -> A:
    match p:
        case Both(a, _):
            return a


def second[A: Type, B: Type](p: And[A, B]) -> B:
    match p:
        case Both(_, b):
            return b


def same_thread(n: Nat, t: Nat, u: Nat, a: Eq[n, t], b: Eq[n, u]) -> Eq[u == t, True]:
    return nat_eq_of_eq(u, t, trans(sym(b), a))


def after_stop(s: Process, t: Nat, runs: Eq[s.stopped, False], good: Good[s]) -> Good[after(s, Stop(t))]:
    match good:
        case Kept(judged, finalized):
            return Kept(lambda u: lambda yes: not_both(s.stopped, first(second(judged(u)(yes))), runs), finalized)


def at_thread(f: Fn[Nat, Bool], t: Nat, u: Nat, e: Eq[u, t], yes: Eq[f(u), True]) -> Eq[f(t), True]:
    match e:
        case Refl():
            return yes


def nobody_judges[A: Type](s: Process, t: Nat, mine: Eq[s.owner, t], not_me: Eq[s.judges(t), False], good: Good[s], u: Nat, yes: Eq[
    s.judges(u), True
]) -> A:
    """Only the thread that has the world stopped judges, and it does not."""
    match good:
        case Kept(judged, _):
            match look(u == t):
                case Inl(e):
                    return not_both(s.judges(t), at_thread(s.judges, t, u, nat_eq_true(u, t, e), yes), not_me)
                case Inr(e):
                    return not_both(u == t, same_thread(s.owner, t, u, mine, second(second(judged(u)(yes)))), e)


def goes_on(stopped: Bool, owner: Nat, collecting: Bool, holder: Nat, judges: Fn[Nat, Bool], finalizes: Fn[Nat, Bool], t: Nat, mine: Eq[
    owner, t
], not_me: Eq[judges(t), False], good: Good[State(stopped, owner, collecting, holder, judges, finalizes)]) -> Good[
    State(False, owner, collecting, holder, judges, finalizes)
]:
    """The world runs again after a stop that began nothing."""
    match good:
        case Kept(judged, finalized):
            return Kept(
                lambda u: lambda yes: nobody_judges(
                    State(stopped, owner, collecting, holder, judges, finalizes), t, mine, not_me, Kept(judged, finalized), u, yes
                ),
                finalized,
            )


def begun(owner: Nat, judges: Fn[Nat, Bool], t: Nat, mine: Eq[owner, t], u: Nat, before: Fn[Eq[judges(u), True], Eq[False, True]], yes: Eq[
    setting(judges, t, True)(u), True
]) -> And[And[Eq[True, True], Eq[t, u]], And[Eq[True, True], Eq[owner, u]]]:
    match look(u == t):
        case Inl(e):
            return Both(Both(Refl(), sym(nat_eq_true(u, t, e))), Both(Refl(), trans(mine, sym(nat_eq_true(u, t, e)))))
        case Inr(e):
            return not_both(False, before(trans(sym(off_nat(judges, t, True, u, e)), yes)), Refl())


def begins(stopped: Bool, owner: Nat, holder: Nat, judges: Fn[Nat, Bool], finalizes: Fn[Nat, Bool], t: Nat, mine: Eq[
    owner, t
], good: Good[State(stopped, owner, False, holder, judges, finalizes)]) -> Good[
    State(True, owner, True, t, setting(judges, t, True), finalizes)
]:
    """Nobody was inside: a thread that is has set the word."""
    match good:
        case Kept(judged, finalized):
            return Kept(
                lambda u: lambda yes: begun(owner, judges, t, mine, u, lambda was: first(first(judged(u)(was))), yes),
                lambda u: lambda yes: not_both(False, first(first(finalized(u)(yes))), Refl()),
            )


def after_enter(s: Process, t: Nat, mine: Eq[s.owner, t], not_me: Eq[s.judges(t), False], good: Good[s]) -> Good[after(s, Enter(t))]:
    match s:
        case State(stopped, owner, collecting, holder, judges, finalizes):
            match collecting:
                case True:
                    return goes_on(stopped, owner, True, holder, judges, finalizes, t, mine, not_me, good)
                case False:
                    return begins(stopped, owner, holder, judges, finalizes, t, mine, good)


def after_resume(s: Process, t: Nat, mine: Eq[s.owner, t], not_me: Eq[s.judges(t), False], good: Good[s]) -> Good[after(s, Resume(t))]:
    match good:
        case Kept(_, finalized):
            return Kept(lambda u: lambda yes: nobody_judges(s, t, mine, not_me, good, u, yes), finalized)


def left(f: Fn[Nat, Bool], t: Nat, u: Nat, yes: Eq[setting(f, t, False)(u), True]) -> And[Eq[u == t, False], Eq[f(u), True]]:
    match look(u == t):
        case Inl(e):
            return not_both(setting(f, t, False)(u), yes, at_nat(f, t, False, u, e))
        case Inr(e):
            return Both(e, trans(sym(off_nat(f, t, False, u, e)), yes))


def alone[A: Type](s: Process, t: Nat, u: Nat, good: Good[s], mine: Eq[s.judges(t), True], p: And[Eq[u == t, False], Eq[s.judges(u), True]]) -> A:
    """No second thread judges."""
    match p, good:
        case (Both(other, yes), Kept(judged, _)):
            return not_both(u == t, same_thread(s.owner, t, u, second(second(judged(t)(mine))), second(second(judged(u)(yes)))), other)


def opened(s: Process, t: Nat, u: Nat, good: Good[s], mine: Eq[s.judges(t), True], yes: Eq[setting(s.finalizes, t, True)(u), True]) -> And[
    And[Eq[s.collecting, True], Eq[s.holder, u]], Eq[setting(s.judges, t, False)(u), False]
]:
    match good:
        case Kept(judged, finalized):
            match look(u == t):
                case Inl(e):
                    return Both(
                        Both(first(first(judged(t)(mine))), trans(second(first(judged(t)(mine))), sym(nat_eq_true(u, t, e)))),
                        at_nat(s.judges, t, False, u, e),
                    )
                case Inr(e):
                    return Both(
                        first(finalized(u)(trans(sym(off_nat(s.finalizes, t, True, u, e)), yes))),
                        trans(off_nat(s.judges, t, False, u, e), second(finalized(u)(trans(sym(off_nat(s.finalizes, t, True, u, e)), yes)))),
                    )


def after_open(s: Process, t: Nat, mine: Eq[s.judges(t), True], good: Good[s]) -> Good[after(s, Open(t))]:
    return Kept(
        lambda u: lambda yes: alone(s, t, u, good, mine, left(s.judges, t, u, yes)),
        lambda u: lambda yes: opened(s, t, u, good, mine, yes),
    )


def closed(s: Process, t: Nat, u: Nat, good: Good[s], owner: Eq[s.owner, t], mine: Eq[s.finalizes(t), True], yes: Eq[
    setting(s.judges, t, True)(u), True
]) -> And[And[Eq[s.collecting, True], Eq[s.holder, u]], And[Eq[True, True], Eq[s.owner, u]]]:
    match good:
        case Kept(judged, finalized):
            match look(u == t):
                case Inl(e):
                    return Both(
                        Both(first(first(finalized(t)(mine))), trans(second(first(finalized(t)(mine))), sym(nat_eq_true(u, t, e)))),
                        Both(Refl(), trans(owner, sym(nat_eq_true(u, t, e)))),
                    )
                case Inr(e):
                    return not_both(
                        u == t, same_thread(s.owner, t, u, owner, second(second(judged(u)(trans(sym(off_nat(s.judges, t, True, u, e)), yes))))), e
                    )


def other_finalizer[A: Type](s: Process, t: Nat, u: Nat, good: Good[s], mine: Eq[s.holder, t], p: And[
    Eq[u == t, False], Eq[s.finalizes(u), True]
]) -> A:
    match p, good:
        case (Both(other, yes), Kept(_, finalized)):
            return not_both(u == t, same_thread(s.holder, t, u, mine, second(first(finalized(u)(yes)))), other)


def holds(s: Process, t: Nat, good: Good[s], mine: Eq[s.finalizes(t), True]) -> Eq[s.holder, t]:
    match good:
        case Kept(_, finalized):
            return second(first(finalized(t)(mine)))


def after_close(s: Process, t: Nat, owner: Eq[s.owner, t], mine: Eq[s.finalizes(t), True], good: Good[s]) -> Good[after(s, Close(t))]:
    return Kept(
        lambda u: lambda yes: closed(s, t, u, good, owner, mine, yes),
        lambda u: lambda yes: other_finalizer(s, t, u, good, holds(s, t, good, mine), left(s.finalizes, t, u, yes)),
    )


def none_left[A: Type](s: Process, t: Nat, u: Nat, good: Good[s], mine: Eq[s.judges(t), True], yes: Eq[s.finalizes(u), True]) -> A:
    """The thread that ends a collection is the one that was inside."""
    match good:
        case Kept(judged, finalized):
            match look(u == t):
                case Inl(e):
                    return not_both(s.judges(t), mine, second(finalized(t)(at_thread(s.finalizes, t, u, nat_eq_true(u, t, e), yes))))
                case Inr(e):
                    return not_both(
                        u == t, same_thread(s.holder, t, u, second(first(judged(t)(mine))), second(first(finalized(u)(yes)))), e
                    )


def after_end(s: Process, t: Nat, mine: Eq[s.judges(t), True], good: Good[s]) -> Good[after(s, End(t))]:
    return Kept(
        lambda u: lambda yes: alone(s, t, u, good, mine, left(s.judges, t, u, yes)),
        lambda u: lambda yes: none_left(s, t, u, good, mine, yes),
    )


def step(s: Process, m: Move, allowed: Allowed(s, m), good: Good[s]) -> Good[after(s, m)]:
    match m, allowed:
        case (Stop(t), runs):
            return after_stop(s, t, runs, good)
        case (Enter(t), Both(mine, Both(_, Both(not_me, _)))):
            return after_enter(s, t, mine, not_me, good)
        case (Resume(t), Both(mine, not_me)):
            return after_resume(s, t, mine, not_me, good)
        case (Open(t), mine):
            return after_open(s, t, mine, good)
        case (Close(t), Both(owner, Both(_, mine))):
            return after_close(s, t, owner, mine, good)
        case (End(t), mine):
            return after_end(s, t, mine, good)


class Run[s: Process, v: Process](Data):
    pass


@dataclass(frozen=True)
class Halt[s: Process](Run[s, s]):
    pass


@dataclass(frozen=True)
class Then[s: Process, v: Process](Run[s, v]):
    move: Move
    allowed: Allowed(s, move)
    rest: Run[after(s, move), v]


def run_good(s: Process, v: Process, run: Run[s, v], good: Good[s]) -> Good[v]:
    match run:
        case Halt():
            return good
        case Then(move, allowed, rest):
            return run_good(after(s, move), v, rest, step(s, move, allowed, good))


def started() -> Process:
    """No collection has begun."""
    return State(False, 0, False, 0, lambda _: False, lambda _: False)


def always(v: Process, run: Run[started(), v]) -> Good[v]:
    return run_good(started(), v, run, Kept(
        lambda _: lambda no: not_both(False, no, Refl()), lambda _: lambda no: not_both(False, no, Refl()),
    ))


def inside(v: Process, t: Nat) -> Bool:
    return v.judges(t) or v.finalizes(t)


def one_of(a: Bool, b: Bool, yes: Eq[a or b, True]) -> Or[Eq[a, True], Eq[b, True]]:
    match a:
        case True:
            return Inl(Refl())
        case False:
            return Inr(yes)


def holder_is(v: Process, t: Nat, good: Good[v], yes: Eq[inside(v, t), True]) -> Eq[v.holder, t]:
    match good, one_of(v.judges(t), v.finalizes(t), yes):
        case (Kept(judged, _), Inl(here)):
            return second(first(judged(t)(here)))
        case (Kept(_, finalized), Inr(here)):
            return second(first(finalized(t)(here)))


def one_at_a_time(v: Process, run: Run[started(), v], t: Nat, u: Nat, here: Eq[inside(v, t), True], there: Eq[inside(v, u), True]) -> Eq[t, u]:
    """In every run, two threads that are inside a collection are the same thread."""
    return trans(sym(holder_is(v, t, always(v, run), here)), holder_is(v, u, always(v, run), there))


def no_judge(v: Process, t: Nat, u: Nat, good: Good[v], here: Eq[v.finalizes(t), True]) -> Eq[v.judges(u), False]:
    match look(v.judges(u)):
        case Inl(yes):
            return none_left(v, u, t, good, yes, here)
        case Inr(no):
            return no


def the_batch_is_kept(v: Process, run: Run[started(), v], t: Nat, here: Eq[v.finalizes(t), True], u: Nat) -> Eq[v.judges(u), False]:
    """While a thread's finalizers run, no thread judges or frees."""
    return no_judge(v, t, u, always(v, run), here)


def as_modelled() -> And[
    And[Eq[begins_with_the_world_stopped(), True], Eq[keeps_it_while_finalizers_run(), True]],
    And[Eq[ends_before_the_world_runs(), True], Eq[nobody_else_writes(), True]],
]:
    """The runtime writes the word where the moves above say."""
    return Both(Both(Refl(), Refl()), Both(Refl(), Refl()))
