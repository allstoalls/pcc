"""No collector thread is ever inside a batch once a process has counted objects.

Compiled code changes the counts of its objects with plain loads and stores. A
collector thread takes references while the program runs, so the two must never
overlap. ``pcc_counted_objects_prepare`` ends the thread for good before the
first object exists.

The first part is the protocol. The switch is on, off or barred. A thread may be
started at any time, since whoever starts it can have read the switch long ago.
It reads the switch itself before each batch, and its word says that it lives
until it has left its last batch. ``never_again`` says that after the wait has
seen that word clear with the switch barred, no order of steps leads to a batch.

The second part is about the runtime's source: ``barred_stays`` for the switch,
``ends_quietly`` for the thread, ``waited`` for the wait and ``prepares`` for the
whole preparation.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.collector_counted_memory import Host, swap
from pcc.proof.collector_counted_source import (
    pcc_gc_backend0_full_end_concurrent, pcc_gc_backend0_full_end_concurrent_loop1, pcc_gc_backend0_full_set_concurrent,
    pcc_gc_backend0_full_set_concurrent_loop1, pcc_gc_backend0_full_worker_main, pcc_gc_backend0_full_worker_main_loop1, prepare,
)
from pcc.proof.collector_hold import left_false
from pcc.proof.collector_refinement import branch, look, otherwise, reads_count, step, stores_count
from pcc.proof.memory import Count, Done, Global, Memory, Null, Out, Ptr, Unfinished, World, bind, load_number, put, store
from pcc.proof.prelude import Cons, Eq, Inl, Inr, List, Nil, Refl, Tt, Unit, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, impossible, negsuc, nonneg, suc


# -- the protocol ------------------------------------------------------------

class Switch(Data):
    pass


@dataclass(frozen=True)
class On(Switch):
    pass


@dataclass(frozen=True)
class Off(Switch):
    pass


@dataclass(frozen=True)
class Barred(Switch):
    pass


class Worker(Data):
    pass


@dataclass(frozen=True)
class Absent(Worker):
    pass


@dataclass(frozen=True)
class Checks(Worker):
    """The thread lives and is about to read the switch."""


@dataclass(frozen=True)
class Takes(Worker):
    """The thread has read that it may go on, and takes references until its batch ends."""


@dataclass(frozen=True)
class Leaves(Worker):
    """The thread has read that it must stop. Its word is still set."""


class Scene(Data):
    pass


@dataclass(frozen=True)
class At_(Scene):
    switch: Switch
    worker: Worker
    ready: Bool
    """Whether the preparation is over, so that counted objects may exist."""


class Step(Data):
    pass


@dataclass(frozen=True)
class Start(Step):
    pass


@dataclass(frozen=True)
class Look(Step):
    pass


@dataclass(frozen=True)
class GiveUp(Step):
    """The cycle is over, or the thread has waited too long."""


@dataclass(frozen=True)
class EndBatch(Step):
    pass


@dataclass(frozen=True)
class Exit(Step):
    pass


@dataclass(frozen=True)
class Turn(Step):
    on: Bool


@dataclass(frozen=True)
class Bar(Step):
    pass


@dataclass(frozen=True)
class SeeClear(Step):
    """The preparation reads the thread's word after it has barred the switch."""


def turned(old: Switch, new: Switch) -> Switch:
    match old:
        case Barred():
            return Barred()
        case _:
            return new


def looks(s: Switch) -> Worker:
    match s:
        case On():
            return Takes()
        case _:
            return Leaves()


def works(s: Switch, w: Worker, a: Step) -> Worker:
    match a, w:
        case (Start(), Absent()):
            return Checks()
        case (Look(), Checks()):
            return looks(s)
        case (GiveUp(), Checks()):
            return Leaves()
        case (EndBatch(), Takes()):
            return Checks()
        case (Exit(), Leaves()):
            return Absent()
        case _:
            return w


def switches(s: Switch, a: Step) -> Switch:
    match a:
        case Turn(on):
            return turned(s, On() if on else Off())
        case Bar():
            return Barred()
        case _:
            return s


def clear(s: Switch, w: Worker) -> Bool:
    match s, w:
        case (Barred(), Absent()):
            return True
        case _:
            return False


def sees(s: Switch, w: Worker, r: Bool, a: Step) -> Bool:
    match a:
        case SeeClear():
            return r or clear(s, w)
        case _:
            return r


def act(x: Scene, a: Step) -> Scene:
    """What one step leads to. A step that is not possible changes nothing."""
    return At_(switches(x.switch, a), works(x.switch, x.worker, a), sees(x.switch, x.worker, x.ready, a))


def play(x: Scene, steps: List[Step]) -> Scene:
    match steps:
        case Nil():
            return x
        case Cons(a, rest):
            return play(act(x, a), rest)


def shut(s: Switch, w: Worker) -> Bool:
    """The switch is barred and no batch is under way."""
    match s, w:
        case (Barred(), Takes()):
            return False
        case (Barred(), _):
            return True
        case _:
            return False


def takes(w: Worker) -> Bool:
    match w:
        case Takes():
            return True
        case _:
            return False


def shut_stays(s: Switch, w: Worker, a: Step, e: Eq[shut(s, w), True]) -> Eq[shut(switches(s, a), works(s, w, a)), True]:
    match s, w, a:
        case (On(), _, _):
            return impossible(e)
        case (Off(), _, _):
            return impossible(e)
        case (Barred(), Takes(), _):
            return impossible(e)
        case (Barred(), _, Start()):
            return Refl()
        case (Barred(), _, _):
            return Refl()


def already(s: Switch, w: Worker, a: Step, e: Eq[shut(s, w), True]) -> Eq[
    shut(switches(s, a), works(s, w, a)) if sees(s, w, True, a) else True, True
]:
    match a:
        case SeeClear():
            return shut_stays(s, w, SeeClear(), e)
        case _:
            return shut_stays(s, w, a, e)


def ready_shut(r: Bool, s: Switch, w: Worker) -> Bool:
    """If counted objects may exist, the collector thread is shut out."""
    return shut(s, w) if r else True


def clear_is_shut(s: Switch, w: Worker, e: Eq[clear(s, w), True]) -> Eq[shut(s, w), True]:
    match s, w:
        case (Barred(), Absent()):
            return Refl()
        case (Barred(), _):
            return impossible(e)
        case (On(), _):
            return impossible(e)
        case (Off(), _):
            return impossible(e)


def sees_keeps(s: Switch, w: Worker, r: Bool, a: Step, e: Eq[ready_shut(r, s, w), True]) -> Eq[
    ready_shut(sees(s, w, r, a), switches(s, a), works(s, w, a)), True
]:
    match r:
        case True:
            return already(s, w, a, e)
        case False:
            match a:
                case SeeClear():
                    match look(clear(s, w)):
                        case Inl(yes):
                            return trans(cong(lambda c: ready_shut(c, s, w), yes), clear_is_shut(s, w, yes))
                        case Inr(no):
                            return cong(lambda c: ready_shut(c, s, w), no)
                case _:
                    return Refl()


def step_keeps(x: Scene, a: Step, e: Eq[ready_shut(x.ready, x.switch, x.worker), True]) -> Eq[
    ready_shut(act(x, a).ready, act(x, a).switch, act(x, a).worker), True
]:
    return sees_keeps(x.switch, x.worker, x.ready, a, e)


def play_keeps(x: Scene, steps: List[Step], e: Eq[ready_shut(x.ready, x.switch, x.worker), True]) -> Eq[
    ready_shut(play(x, steps).ready, play(x, steps).switch, play(x, steps).worker), True
]:
    match steps:
        case Nil():
            return e
        case Cons(a, rest):
            return play_keeps(act(x, a), rest, step_keeps(x, a, e))


def shut_takes_none(s: Switch, w: Worker, e: Eq[shut(s, w), True]) -> Eq[takes(w), False]:
    match s, w:
        case (_, Absent()):
            return Refl()
        case (_, Checks()):
            return Refl()
        case (_, Leaves()):
            return Refl()
        case (Barred(), Takes()):
            return impossible(e)
        case (On(), Takes()):
            return impossible(e)
        case (Off(), Takes()):
            return impossible(e)


def never_again(first: Switch, worker: Worker, steps: List[Step], ready: Eq[play(At_(first, worker, False), steps).ready, True]) -> Eq[
    takes(play(At_(first, worker, False), steps).worker), False
]:
    """Whatever the steps before and after the preparation were, no batch is under way while counted objects exist."""
    return shut_takes_none(
        play(At_(first, worker, False), steps).switch, play(At_(first, worker, False), steps).worker, trans(
            sym(cong(lambda r: ready_shut(r, play(At_(first, worker, False), steps).switch, play(At_(first, worker, False), steps).worker), ready)),
            play_keeps(At_(first, worker, False), steps, Refl()),
        ),
    )


# -- the source: the switch --------------------------------------------------

def negative(p: Int) -> Bool:
    return p < nonneg(0)


def below(p: Int, e: Eq[negative(p), True]) -> Eq[nonneg(0) <= p, False]:
    match p:
        case nonneg(_):
            return impossible(e)
        case _:
            return Refl()


def not_above(p: Int, e: Eq[negative(p), True]) -> Eq[nonneg(0) < p, False]:
    match p:
        case nonneg(_):
            return impossible(e)
        case _:
            return Refl()


def is_other(p: Int, q: Int, e: Eq[negative(p), True], f: Eq[nonneg(0) <= q, True]) -> Eq[p == q, False]:
    match p, q:
        case (nonneg(_), _):
            return impossible(e)
        case (_, nonneg(_)):
            return Refl()
        case (_, _):
            return impossible(f)


def round_ends(fuel: Nat, w: World, h: Host, m: Memory, value: Int, p: Int, settled: Int, low: Eq[negative(p), True]) -> Eq[
    pcc_gc_backend0_full_set_concurrent_loop1(suc(fuel), w, h, m, Global(12), value, p, settled), Done(m, p)
]:
    return otherwise(left_false(nonneg(0) <= p, settled == nonneg(0), below(p, low)), Refl())


def swap_fails(m: Memory, value: Int, stale: Int, p: Int, word: Eq[m.globals(12), Count(p)], other: Eq[p == stale, False]) -> Eq[
    swap(m, Global(12), 0, stale, value), Done(m, p)
]:
    return step(reads_count(m, Global(12), 0, p, word), otherwise(other, Refl()))


def and_first(a: Bool, b: Bool, e: Eq[a and b, True]) -> Eq[a, True]:
    match a:
        case True:
            return Refl()
        case False:
            return impossible(e)


def barred_round(
    fuel: Nat, w: World, h: Host, m: Memory, value: Int, stale: Int, p: Int, settled: Int, word: Eq[m.globals(12), Count(p)],
    low: Eq[negative(p), True],
) -> Eq[
    pcc_gc_backend0_full_set_concurrent_loop1(suc(suc(fuel)), w, h, m, Global(12), value, stale, settled),
    Done(m, p if nonneg(0) <= stale and settled == nonneg(0) else stale),
]:
    """The loop never writes over a barred switch, however old the number is that it compares with."""
    match look(nonneg(0) <= stale and settled == nonneg(0)):
        case Inr(no):
            return otherwise(no, cong(lambda x: Done(m, x), sym(otherwise(no, Refl()))))
        case Inl(yes):
            return branch(yes, step(
                swap_fails(m, value, stale, p, word, is_other(p, stale, low, and_first(nonneg(0) <= stale, settled == nonneg(0), yes))),
                step(
                    otherwise(is_other(p, stale, low, and_first(nonneg(0) <= stale, settled == nonneg(0), yes)), Refl()),
                    trans(round_ends(fuel, w, h, m, value, p, settled, low), cong(lambda x: Done(m, x), sym(branch(yes, Refl())))),
                ),
            ))


def asked(enabled: Int) -> Int:
    return nonneg(0) - nonneg(1) if enabled < nonneg(0) else (nonneg(1) if nonneg(0) < enabled else nonneg(0))


def asks(m: Memory, enabled: Int, then: Fn[Memory, Int, Out[Int]]) -> Eq[
    bind(
        bind(Done(m, nonneg(1)), lambda m: lambda value: Done(m, value)) if nonneg(0) < enabled else Done(m, nonneg(0)),
        lambda m: lambda value: bind(
            bind(Done(m, nonneg(0) - nonneg(1)), lambda m: lambda value: Done(m, value)) if enabled < nonneg(0) else Done(m, value), then
        ),
    ),
    then(m)(asked(enabled)),
]:
    match enabled:
        case nonneg(0):
            return Refl()
        case nonneg(_):
            return Refl()
        case _:
            return Refl()


def told(p: Int) -> Int:
    return nonneg(1) if nonneg(0) < p else nonneg(0)


def rest(fuel: Nat, w: World, h: Host) -> Fn[Memory, Int, Out[Int]]:
    """The source of the switch after the argument is read."""
    return lambda m: lambda value: bind(load_number(m, Global(12), 0), lambda m: lambda previous: bind(
        pcc_gc_backend0_full_set_concurrent_loop1(fuel, w, h, m, Global(12), value, previous, nonneg(0)),
        lambda m: lambda previous: Done(m, nonneg(1) if nonneg(0) < previous else nonneg(0)),
    ))


def barred_stays(
    fuel: Nat, w: World, h: Host, m: Memory, enabled: Int, p: Int, word: Eq[m.globals(12), Count(p)], low: Eq[negative(p), True],
) -> Eq[pcc_gc_backend0_full_set_concurrent(suc(fuel), w, h, m, enabled), Done(m, nonneg(0))]:
    """Nobody can turn the thread on again."""
    return trans(asks(m, enabled, rest(suc(fuel), w, h)), step(
        reads_count(m, Global(12), 0, p, word), step(round_ends(fuel, w, h, m, asked(enabled), p, nonneg(0), low), cong(
            lambda c: Done(m, nonneg(1) if c else nonneg(0)), not_above(p, low)
        ))
    ))


def second_false(a: Bool, b: Bool, e: Eq[b, False]) -> Eq[a and b, False]:
    match a:
        case True:
            return e
        case False:
            return Refl()


def itself(p: Int) -> Eq[p == p, True]:
    match p:
        case nonneg(n):
            return nat_eq_refl(n)
        case negsuc(_):
            return nat_eq_refl(~p)


def at_least(p: Int, e: Eq[negative(p), False]) -> Eq[nonneg(0) <= p and nonneg(0) == nonneg(0), True]:
    match p:
        case nonneg(_):
            return Refl()
        case _:
            return impossible(e)


def swaps(m: Memory, value: Int, p: Int, word: Eq[m.globals(12), Count(p)]) -> Eq[
    swap(m, Global(12), 0, p, value), Done(put(m, Global(12), 0, Count(value)), p)
]:
    return step(reads_count(m, Global(12), 0, p, word), branch(itself(p), step(stores_count(m, Global(12), 0, p, value, word), Refl())))


def turns(
    fuel: Nat, w: World, h: Host, m: Memory, enabled: Int, p: Int, word: Eq[m.globals(12), Count(p)], free: Eq[negative(p), False],
) -> Eq[
    pcc_gc_backend0_full_set_concurrent(suc(suc(fuel)), w, h, m, enabled), Done(put(m, Global(12), 0, Count(asked(enabled))), told(p))
]:
    """A switch that is not barred gets the new value, which can be the bar."""
    return trans(asks(m, enabled, rest(suc(suc(fuel)), w, h)), step(
        reads_count(m, Global(12), 0, p, word), step(
            branch(at_least(p, free), step(swaps(m, asked(enabled), p, word), step(branch(itself(p), Refl()), otherwise(
                second_false(nonneg(0) <= p, nonneg(1) == nonneg(0), Refl()), Refl()
            )))),
            Refl(),
        ),
    ))


# -- the source: the thread --------------------------------------------------

def may_go(m: Memory, waited: Int, stop: Int, p: Int, word: Eq[m.globals(12), Count(p)], low: Eq[negative(p), True]) -> Eq[
    bind(load_number(m, Global(12), 0), lambda m: lambda t2: bind(
        bind(load_number(m, Global(13), 0), lambda m: lambda t3: Done(m, not (t3 == nonneg(0)) and waited < nonneg(20000)))
        if nonneg(0) < t2 else Done(m, False), lambda m: lambda t4: Done(m, t4),
    )) if stop == nonneg(0) else Done(m, False),
    Done(m, False),
]:
    """The thread's own question before a batch."""
    match look(stop == nonneg(0)):
        case Inl(yes):
            return branch(yes, step(reads_count(m, Global(12), 0, p, word), step(otherwise(not_above(p, low), Refl()), Refl())))
        case Inr(no):
            return otherwise(no, Refl())


def no_batch(
    fuel: Nat, w: World, h: Host, m: Memory, waited: Int, stop: Int, p: Int, shutdown: Eq[m.globals(11), Count(stop)],
    word: Eq[m.globals(12), Count(p)], low: Eq[negative(p), True],
) -> Eq[pcc_gc_backend0_full_worker_main_loop1(suc(fuel), w, h, m, waited), Done(m, Tt())]:
    """Behind the bar the loop ends, whatever a batch would do and however long the thread has waited."""
    return step(reads_count(m, Global(11), 0, stop, shutdown), step(may_go(m, waited, stop, p, word, low), Refl()))


def ends_quietly(
    fuel: Nat, w: World, h: Host, m: Memory, arg: Ptr, stop: Int, p: Int, alive: Int, shutdown: Eq[m.globals(11), Count(stop)],
    word: Eq[m.globals(12), Count(p)], low: Eq[negative(p), True], lives: Eq[m.globals(14), Count(alive)],
) -> Eq[pcc_gc_backend0_full_worker_main(suc(fuel), w, h, m, arg), Done(put(m, Global(14), 0, Count(nonneg(0))), Null())]:
    """A thread that starts late, or comes back from a batch, reads the bar and clears its word. No batch runs."""
    return step(
        no_batch(fuel, w, h, m, nonneg(0), stop, p, shutdown, word, low),
        step(stores_count(m, Global(14), 0, alive, nonneg(0), lives), Refl()),
    )


# -- the source: the preparation ---------------------------------------------

class Kept[m: Memory](Data):
    """The switch is barred, and the words of the thread and of the preparation are numbers."""


@dataclass(frozen=True)
class Keeps[m: Memory](Kept[m]):
    switch: Int
    alive: Int
    ready: Int
    word: Eq[m.globals(12), Count(switch)]
    low: Eq[negative(switch), True]
    lives: Eq[m.globals(14), Count(alive)]
    flag: Eq[m.globals(16), Count(ready)]


def Fair(h: Host) -> Type:
    """What the rest of the process does at a gate. ``barred_stays`` shows it for every caller of the switch."""
    return Pi[Memory, lambda m: Fn[Kept[m], Kept[h.gate(m)]]]


class Waited[out: Out[Unit]](Data):
    pass


@dataclass(frozen=True)
class StillWaits[out: Out[Unit]](Waited[out]):
    """The bound on the number of steps was too small."""
    ended: Eq[out, Unfinished()]


@dataclass(frozen=True)
class SawClear[out: Out[Unit]](Waited[out]):
    after: Memory
    ended: Eq[out, Done(after, Tt())]
    kept: Kept[after]
    clear: Eq[after.globals(14), Count(nonneg(0))]


def is_nothing(n: Int, e: Eq[n == nonneg(0), True]) -> Eq[n, nonneg(0)]:
    match n:
        case nonneg(k):
            return cong(lambda k: nonneg(k), nat_eq_true(k, 0, e))
        case _:
            return impossible(e)


def more_waiting(out: Out[Unit], other: Out[Unit], same: Eq[out, other], more: Waited[other]) -> Waited[out]:
    match more:
        case StillWaits(ended):
            return StillWaits(trans(same, ended))
        case SawClear(after, ended, kept, clear):
            return SawClear(after, trans(same, ended), kept, clear)


def waits(fuel: Nat, w: World, h: Host, m: Memory, fair: Fair(h), kept: Kept[m]) -> Waited[
    pcc_gc_backend0_full_end_concurrent_loop1(fuel, w, h, m)
]:
    """The wait ends only when the thread's word is clear, with the switch still barred."""
    match fuel, kept:
        case (0, _):
            return StillWaits(Refl())
        case (_, Keeps(switch, alive, ready, word, low, lives, flag)):
            match look(alive == nonneg(0)):
                case Inl(yes):
                    return SawClear(m, step(reads_count(m, Global(14), 0, alive, lives), otherwise(cong(
                        lambda c: not c, yes
                    ), Refl())), kept, trans(lives, cong(lambda n: Count(n), is_nothing(alive, yes))))
                case Inr(no):
                    return more_waiting(
                        pcc_gc_backend0_full_end_concurrent_loop1(fuel, w, h, m),
                        pcc_gc_backend0_full_end_concurrent_loop1(fuel - 1, w, h, h.gate(m)),
                        step(reads_count(m, Global(14), 0, alive, lives), branch(cong(lambda c: not c, no), Refl())),
                        waits(fuel - 1, w, h, h.gate(m), fair, fair(m)(kept)),
                    )


class Barring[out: Out[Int]](Data):
    pass


@dataclass(frozen=True)
class Bars[out: Out[Int]](Barring[out]):
    after: Memory
    answer: Int
    ended: Eq[out, Done(after, answer)]
    kept: Kept[after]


class Prepared[out: Out[Unit]](Data):
    pass


@dataclass(frozen=True)
class NotYet[out: Out[Unit]](Prepared[out]):
    ended: Eq[out, Unfinished()]


@dataclass(frozen=True)
class IsPrepared[out: Out[Unit]](Prepared[out]):
    """The order of the protocol: barred, then seen clear, then ready."""
    after: Memory
    ended: Eq[out, Done(after, Tt())]
    switch: Int
    word: Eq[after.globals(12), Count(switch)]
    low: Eq[negative(switch), True]
    clear: Eq[after.globals(14), Count(nonneg(0))]
    ready: Eq[after.globals(16), Count(nonneg(1))]


def stops[A: Type, B: Type, first: Out[A], then: Fn[Memory, A, Out[B]]](e: Eq[first, Unfinished()]) -> Eq[bind(first, then), Unfinished()]:
    match e:
        case Refl():
            return Refl()


def fixes(c: Bool, m: Memory) -> Eq[Done(m, Tt()) if c else Done(m, Tt()), Done(m, Tt())]:
    match c:
        case True:
            return Refl()
        case False:
            return Refl()


def bars(
    fuel: Nat, w: World, h: Host, m: Memory, p: Int, alive: Int, ready: Int, word: Eq[m.globals(12), Count(p)],
    lives: Eq[m.globals(14), Count(alive)], flag: Eq[m.globals(16), Count(ready)],
) -> Barring[pcc_gc_backend0_full_set_concurrent(suc(suc(fuel)), w, h, m, nonneg(0) - nonneg(1))]:
    """However the switch was, it is barred now."""
    match look(negative(p)):
        case Inl(low):
            return Bars(m, nonneg(0), barred_stays(suc(fuel), w, h, m, nonneg(0) - nonneg(1), p, word, low), Keeps(
                p, alive, ready, word, low, lives, flag
            ))
        case Inr(free):
            return Bars(
                put(m, Global(12), 0, Count(nonneg(0) - nonneg(1))), told(p), turns(fuel, w, h, m, nonneg(0) - nonneg(1), p, word, free),
                Keeps(nonneg(0) - nonneg(1), alive, ready, Refl(), Refl(), lives, flag),
            )


def prepares(
    fuel: Nat, w: World, h: Host, m: Memory, fair: Fair(h), frozen: Int, p: Int, alive: Int, ready: Int, fixed: Eq[m.globals(15), Count(frozen)],
    word: Eq[m.globals(12), Count(p)], lives: Eq[m.globals(14), Count(alive)], flag: Eq[m.globals(16), Count(ready)],
) -> Prepared[prepare(suc(suc(fuel)), w, h, m)]:
    """If the preparation returns, the switch is barred, the thread has left its last batch, and only then may an object exist."""
    match bars(fuel, w, h, m, p, alive, ready, word, lives, flag):
        case Bars(barred, answer, first, kept):
            match waits(suc(suc(fuel)), w, h, barred, fair, kept):
                case StillWaits(ended):
                    return NotYet(step(reads_count(m, Global(15), 0, frozen, fixed), step(
                        fixes(frozen == nonneg(0), m), stops(step(first, stops(ended)))
                    )))
                case SawClear(after, ended, Keeps(switch, _, ready2, word2, low2, _, flag2), clear):
                    return IsPrepared(
                        put(after, Global(16), 0, Count(nonneg(1))), step(reads_count(m, Global(15), 0, frozen, fixed), step(
                            fixes(frozen == nonneg(0), m), step(
                                step(first, step(ended, Refl())), step(stores_count(after, Global(16), 0, ready2, nonneg(1), flag2), Refl())
                            )
                        )),
                        switch, word2, low2, clear, Refl(),
                    )
