"""While one thread runs a transaction on a container needs no lock.

``pcc_container_lock`` keeps the other threads out of a list, a dict, a set or
the fields of an object while one of them reads or changes it. While
``pcc_one_runs`` says that one thread runs it leaves the lock alone, and
``pcc_container_unlock`` asks the word again. ``one_runs.py`` says that the word
is then the one of a process that has one thread, and that it changes back only
outside of a transaction; each time that it is 1 is a run of the model here.

The transaction is the plain operation of ``sole_thread.py``: a thread asks the
word, loads, and stores last. It starts no thread and runs no foreign code
before its end, which is the rule for the holder of this lock anyway, so its
moves are the ones that are allowed there. Then

* ``no_other``: until its end every thread is the thread that runs it, and
  ``undisturbed`` of ``sole_thread.py`` says that what it loaded is still there;
* ``released_as_taken`` and ``left_as_left``: the unlock finds the answer that
  the lock found. It releases a lock that was taken, and only such a one;
* ``nothing_to_wait_for``: ``pcc_container_lock_drain`` waits for the
  transactions that other threads have begun, and there are none.

``lone_transaction_source.py`` has what the lock and the unlock ask, translated.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collector_refinement import look
from pcc.proof.lone_transaction_source import releases, releases_both, takes, takes_both
from pcc.proof.orders import at_nat, not_both, off_nat
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, bnot, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, linear
from pcc.proof.sole_thread import Good, Kept, Leave, Load, Move, Process, Run, Start, Stop, Store, Swap, Test, Then, after, entered, run_good
from pcc.proof.world_stop import setting


def ask_alike(alone: Bool) -> And[Eq[releases(alone), takes(alone)], Eq[releases_both(alone), takes_both(alone)]]:
    """The unlock asks what the lock asks."""
    return Both(Refl(), Refl())


def takes_unless_alone(alone: Bool) -> And[Eq[takes(alone), bnot(alone)], Eq[takes_both(alone), bnot(alone)]]:
    return Both(Refl(), Refl())


# -- the word does not change under a transaction -------------------------------

class Holds[s: Process](Data):
    pass


@dataclass(frozen=True)
class Held[s: Process](Holds[s]):
    """A thread that began with the lock began when the process had more threads, and it still says so."""
    more: Pi[Nat, lambda t: Fn[Eq[s.locked(t), True], Eq[s.alone, False]]]


def not_alone(b: Bool, yes: Eq[bnot(b), True]) -> Eq[b, False]:
    if b:
        return not_both(False, yes, Refl())
    return Refl()


def test_more(s: Process, t: Nat, u: Nat, more: Fn[Eq[s.locked(u), True], Eq[s.alone, False]], holds: Eq[
    setting(s.locked, t, bnot(s.alone))(u), True
]) -> Eq[s.alone, False]:
    match look(u == t):
        case Inl(e):
            return not_alone(s.alone, trans(sym(at_nat(s.locked, t, bnot(s.alone), u, e)), holds))
        case Inr(e):
            return more(trans(sym(off_nat(s.locked, t, bnot(s.alone), u, e)), holds))


def swap_more(s: Process, t: Nat, u: Nat, more: Fn[Eq[s.locked(u), True], Eq[s.alone, False]], holds: Eq[
    setting(s.locked, t, False)(u), True
]) -> Eq[s.alone, False]:
    match look(u == t):
        case Inl(e):
            return not_both(setting(s.locked, t, False)(u), holds, at_nat(s.locked, t, False, u, e))
        case Inr(e):
            return more(trans(sym(off_nat(s.locked, t, False, u, e)), holds))


def step_holds(s: Process, m: Move, held: Holds[s]) -> Holds[after(s, m)]:
    match m, held:
        case (Test(t), Held(more)):
            return Held(lambda u: lambda holds: test_more(s, t, u, more(u), holds))
        case (Load(_), Held(more)):
            return Held(more)
        case (Store(_, _), Held(more)):
            return Held(more)
        case (Swap(t, _), Held(more)):
            return Held(lambda u: lambda holds: swap_more(s, t, u, more(u), holds))
        case (Leave(_), Held(_)):
            return Held(lambda _: lambda _: Refl())
        case (Start(), Held(more)):
            return Held(more)


def run_holds(s: Process, v: Process, run: Run[s, v], held: Holds[s]) -> Holds[v]:
    match run:
        case Stop():
            return held
        case Then(move, _, rest):
            return run_holds(after(s, move), v, rest, step_holds(s, move, held))


def good_from_entry(cell: Nat, v: Process, run: Run[entered(cell), v]) -> Good[v]:
    return run_good(entered(cell), v, run, Kept(
        lambda _: Refl(), lambda _: lambda no: not_both(False, no, Refl()), lambda _: lambda no: not_both(False, no, Refl()),
        lambda _: lambda no: lambda _: not_both(False, no, Refl()),
    ))


# -- the lock and the unlock ----------------------------------------------------

def taken_when_more(b: Bool, no: Eq[b, False]) -> Eq[releases(b), True]:
    match no:
        case Refl():
            return Refl()


def left_when_alone(b: Bool, yes: Eq[b, True]) -> Eq[releases(b), False]:
    match yes:
        case Refl():
            return Refl()


def begins(s: Process, t: Nat) -> And[Eq[after(s, Test(t)).locked(t), takes(s.alone)], Eq[after(s, Test(t)).plain(t), s.alone]]:
    """In the model a transaction is ``locked`` or ``plain`` as the lock was taken or not."""
    return Both(at_nat(s.locked, t, bnot(s.alone), t, nat_eq_refl(t)), at_nat(s.plain, t, s.alone, t, nat_eq_refl(t)))


def released_as_taken(cell: Nat, v: Process, run: Run[entered(cell), v], t: Nat, locked: Eq[v.locked(t), True]) -> Eq[releases(v.alone), True]:
    match run_holds(entered(cell), v, run, Held(lambda _: lambda no: not_both(False, no, Refl()))):
        case Held(more):
            return taken_when_more(v.alone, more(t)(locked))


def left_as_left(cell: Nat, v: Process, run: Run[entered(cell), v], t: Nat, plain: Eq[v.plain(t), True]) -> Eq[releases(v.alone), False]:
    match good_from_entry(cell, v, run):
        case Kept(_, here, _, _):
            match here(t)(plain):
                case Both(yes, _):
                    return left_when_alone(v.alone, yes)


def the_one(n: Nat, t: Nat, u: Nat, one: Eq[n, 1], mine: Eq[t < n, True], other: Eq[u < n, True]) -> Eq[u, t]:
    return linear(one, mine, other)


def no_other(cell: Nat, v: Process, run: Run[entered(cell), v], t: Nat, plain: Eq[v.plain(t), True], u: Nat, exists: Eq[
    u < v.threads, True
]) -> Eq[u, t]:
    match good_from_entry(cell, v, run):
        case Kept(single, here, _, _):
            match here(t)(plain):
                case Both(yes, mine):
                    return the_one(v.threads, t, u, single(yes), mine, exists)


def nothing_to_wait_for(cell: Nat, v: Process, run: Run[entered(cell), v], t: Nat, mine: Eq[t < v.threads, True], alone: Eq[
    v.alone, True
], u: Nat, exists: Eq[u < v.threads, True]) -> Eq[u, t]:
    match good_from_entry(cell, v, run):
        case Kept(single, _, _, _):
            return the_one(v.threads, t, u, single(alone), mine, exists)
