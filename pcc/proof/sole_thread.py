"""A process with one thread needs no lock prefix.

The runtime's x86-64 objects test ``pcc_sole_thread`` before each atomic
operation. While it says that the process has one thread, the operation runs
as a plain load and store. Other threads may come to be at any time, so
between the test and the store another one could write the cell and its write
would be lost.

It cannot be. The word says "one thread" only from the process entry on, a
thread says otherwise before it starts another, and it is then not inside
such an operation. ``undisturbed``: what a plain operation loaded is still in
the cell when it stores, in every run, so its load and store are one step.
``sole_thread_source.py`` has the places of the runtime that write the word
and that start threads, and ``as_modelled`` checks them against the moves.

A shared library that the program opens starts its threads at the same place,
because the program's C library is the only one that it can call. Not covered
is a thread that foreign code makes with a system call of its own: it has no
thread pointer of this C library and may not call it.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_of_eq, nat_eq_true
from pcc.proof.collector_refinement import look
from pcc.proof.orders import at_nat, not_both, off_nat
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, bnot, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, linear, suc
from pcc.proof.sole_thread_source import entry_says_one_before_all, foreign_code_starts_them_there, nobody_else_writes, start_says_more_first
from pcc.proof.world_stop import setting


class Process(Data):
    pass


@dataclass(frozen=True)
class State(Process):
    threads: Nat
    alone: Bool
    """The word says that the process has one thread."""
    plain: Fn[Nat, Bool]
    """The thread found that, and runs the plain operation."""
    locked: Fn[Nat, Bool]
    """The thread found the opposite, and runs the locked operation."""
    loaded: Fn[Nat, Bool]
    read: Fn[Nat, Nat]
    cell: Nat


class Move(Data):
    pass


@dataclass(frozen=True)
class Test(Move):
    """A thread reads the word before an atomic operation."""
    thread: Nat


@dataclass(frozen=True)
class Load(Move):
    thread: Nat


@dataclass(frozen=True)
class Store(Move):
    """The plain operation ends with any new value."""
    thread: Nat
    value: Nat


@dataclass(frozen=True)
class Swap(Move):
    """The locked operation, in one step."""
    thread: Nat
    value: Nat


@dataclass(frozen=True)
class Leave(Move):
    """A thread writes the word before it starts another."""
    thread: Nat


@dataclass(frozen=True)
class Start(Move):
    """A thread comes to be. The runtime's ``pthread_create`` starts it, for foreign code too."""


def Allowed(s: Process, m: Move) -> Type:
    match m:
        case Test(t):
            return And[Eq[t < s.threads, True], And[Eq[s.plain(t), False], Eq[s.locked(t), False]]]
        case Load(t):
            return Eq[s.plain(t), True]
        case Store(t, _):
            return And[Eq[s.plain(t), True], Eq[s.loaded(t), True]]
        case Swap(t, _):
            return And[Eq[t < s.threads, True], Eq[s.locked(t), True]]
        case Leave(t):
            return And[Eq[t < s.threads, True], Eq[s.plain(t), False]]
        case Start():
            return Eq[s.alone, False]


def after(s: Process, m: Move) -> Process:
    match m:
        case Test(t):
            return State(
                s.threads, s.alone, setting(s.plain, t, s.alone), setting(s.locked, t, bnot(s.alone)), setting(s.loaded, t, False), s.read, s.cell
            )
        case Load(t):
            return State(s.threads, s.alone, s.plain, s.locked, setting(s.loaded, t, True), setting(s.read, t, s.cell), s.cell)
        case Store(t, x):
            return State(s.threads, s.alone, setting(s.plain, t, False), s.locked, setting(s.loaded, t, False), s.read, x)
        case Swap(t, x):
            return State(s.threads, s.alone, s.plain, setting(s.locked, t, False), s.loaded, s.read, x)
        case Leave(_):
            return State(s.threads, False, s.plain, s.locked, s.loaded, s.read, s.cell)
        case Start():
            return State(suc(s.threads), s.alone, s.plain, s.locked, s.loaded, s.read, s.cell)


class Good[s: Process](Data):
    pass


@dataclass(frozen=True)
class Kept[s: Process](Good[s]):
    single: Fn[Eq[s.alone, True], Eq[s.threads, 1]]
    here: Pi[Nat, lambda t: Fn[Eq[s.plain(t), True], And[Eq[s.alone, True], Eq[t < s.threads, True]]]]
    apart: Pi[Nat, lambda t: Fn[Eq[s.plain(t), True], Eq[s.locked(t), False]]]
    same: Pi[Nat, lambda t: Fn[Eq[s.plain(t), True], Fn[Eq[s.loaded(t), True], Eq[s.read(t), s.cell]]]]


def only_one(n: Nat, t: Nat, u: Nat, one: Eq[n, 1], mine: Eq[t < n, True], other: Eq[u < n, True]) -> Eq[u, t]:
    return linear(one, mine, other)


def the_same_thread(s: Process, good: Good[s], t: Nat, u: Nat, mine: Eq[t < s.threads, True], runs: Eq[s.plain(u), True]) -> Eq[u, t]:
    """While a thread runs a plain operation there is no other."""
    match good:
        case Kept(single, here, _, _):
            match here(u)(runs):
                case Both(alone, known):
                    return only_one(s.threads, t, u, single(alone), mine, known)


def same_answer(f: Fn[Nat, Bool], t: Nat, u: Nat, e: Eq[u, t], b: Bool, runs: Eq[f(u), b]) -> Eq[f(t), b]:
    match e:
        case Refl():
            return runs


def not_locked(b: Bool, yes: Eq[b, True]) -> Eq[bnot(b), False]:
    match yes:
        case Refl():
            return Refl()


def known_too(n: Nat, t: Nat, u: Nat, e: Eq[u, t], known: Eq[t < n, True]) -> Eq[u < n, True]:
    return linear(e, known)


def test_here(s: Process, t: Nat, u: Nat, known: Eq[t < s.threads, True], here: Fn[
    Eq[s.plain(u), True], And[Eq[s.alone, True], Eq[u < s.threads, True]]
], runs: Eq[setting(s.plain, t, s.alone)(u), True]) -> And[Eq[s.alone, True], Eq[u < s.threads, True]]:
    match look(u == t):
        case Inl(e):
            return Both(trans(sym(at_nat(s.plain, t, s.alone, u, e)), runs), known_too(s.threads, t, u, nat_eq_true(u, t, e), known))
        case Inr(e):
            return here(trans(sym(off_nat(s.plain, t, s.alone, u, e)), runs))


def test_apart(s: Process, t: Nat, u: Nat, apart: Fn[Eq[s.plain(u), True], Eq[s.locked(u), False]], runs: Eq[
    setting(s.plain, t, s.alone)(u), True
]) -> Eq[setting(s.locked, t, bnot(s.alone))(u), False]:
    match look(u == t):
        case Inl(e):
            return trans(at_nat(s.locked, t, bnot(s.alone), u, e), not_locked(s.alone, trans(sym(at_nat(s.plain, t, s.alone, u, e)), runs)))
        case Inr(e):
            return trans(off_nat(s.locked, t, bnot(s.alone), u, e), apart(trans(sym(off_nat(s.plain, t, s.alone, u, e)), runs)))


def test_same(s: Process, t: Nat, u: Nat, same: Fn[Eq[s.plain(u), True], Fn[Eq[s.loaded(u), True], Eq[s.read(u), s.cell]]], runs: Eq[
    setting(s.plain, t, s.alone)(u), True
], has: Eq[setting(s.loaded, t, False)(u), True]) -> Eq[s.read(u), s.cell]:
    match look(u == t):
        case Inl(e):
            return not_both(setting(s.loaded, t, False)(u), has, at_nat(s.loaded, t, False, u, e))
        case Inr(e):
            return same(trans(sym(off_nat(s.plain, t, s.alone, u, e)), runs))(trans(sym(off_nat(s.loaded, t, False, u, e)), has))


def after_test(s: Process, t: Nat, known: Eq[t < s.threads, True], good: Good[s]) -> Good[after(s, Test(t))]:
    match good:
        case Kept(single, here, apart, same):
            return Kept(
                single,
                lambda u: lambda runs: test_here(s, t, u, known, here(u), runs),
                lambda u: lambda runs: test_apart(s, t, u, apart(u), runs),
                lambda u: lambda runs: lambda has: test_same(s, t, u, same(u), runs, has),
            )


def load_same(s: Process, t: Nat, u: Nat, same: Fn[Eq[s.loaded(u), True], Eq[s.read(u), s.cell]], has: Eq[
    setting(s.loaded, t, True)(u), True
]) -> Eq[setting(s.read, t, s.cell)(u), s.cell]:
    match look(u == t):
        case Inl(e):
            return at_nat(s.read, t, s.cell, u, e)
        case Inr(e):
            return trans(off_nat(s.read, t, s.cell, u, e), same(trans(sym(off_nat(s.loaded, t, True, u, e)), has)))


def after_load(s: Process, t: Nat, good: Good[s]) -> Good[after(s, Load(t))]:
    match good:
        case Kept(single, here, apart, same):
            return Kept(single, here, apart, lambda u: lambda runs: lambda has: load_same(s, t, u, same(u)(runs), has))


def still_plain(s: Process, t: Nat, u: Nat, runs: Eq[setting(s.plain, t, False)(u), True]) -> And[Eq[u == t, False], Eq[s.plain(u), True]]:
    match look(u == t):
        case Inl(e):
            return not_both(setting(s.plain, t, False)(u), runs, at_nat(s.plain, t, False, u, e))
        case Inr(e):
            return Both(e, trans(sym(off_nat(s.plain, t, False, u, e)), runs))


def right_of_both[A: Type, B: Type](p: And[A, B]) -> B:
    match p:
        case Both(_, b):
            return b


def another(s: Process, t: Nat, u: Nat, x: Nat, mine: Eq[s.plain(t), True], good: Good[s], p: And[
    Eq[u == t, False], Eq[s.plain(u), True]
]) -> Eq[s.read(u), x]:
    """There is no other thread that could have loaded the old value."""
    match p, good:
        case (Both(other, runs), Kept(_, here, _, _)):
            return not_both(u == t, nat_eq_of_eq(u, t, the_same_thread(s, good, t, u, right_of_both(here(t)(mine)), runs)), other)


def after_store(s: Process, t: Nat, x: Nat, mine: Eq[s.plain(t), True], good: Good[s]) -> Good[after(s, Store(t, x))]:
    match good:
        case Kept(single, here, apart, _):
            return Kept(
                single,
                lambda u: lambda runs: here(u)(right_of_both(still_plain(s, t, u, runs))),
                lambda u: lambda runs: apart(u)(right_of_both(still_plain(s, t, u, runs))),
                lambda u: lambda runs: lambda _: another(s, t, u, x, mine, good, still_plain(s, t, u, runs)),
            )


def swap_apart(s: Process, t: Nat, u: Nat, apart: Eq[s.locked(u), False]) -> Eq[setting(s.locked, t, False)(u), False]:
    match look(u == t):
        case Inl(e):
            return at_nat(s.locked, t, False, u, e)
        case Inr(e):
            return trans(off_nat(s.locked, t, False, u, e), apart)


def after_swap(s: Process, t: Nat, x: Nat, known: Eq[t < s.threads, True], mine: Eq[s.locked(t), True], good: Good[s]) -> Good[after(s, Swap(t, x))]:
    match good:
        case Kept(single, here, apart, _):
            return Kept(
                single, here,
                lambda u: lambda runs: swap_apart(s, t, u, apart(u)(runs)),
                lambda u: lambda runs: lambda _: not_both(
                    s.locked(t), mine, same_answer(s.locked, t, u, the_same_thread(s, good, t, u, known, runs), False, apart(u)(runs))
                ),
            )


def after_leave(s: Process, t: Nat, known: Eq[t < s.threads, True], quiet: Eq[s.plain(t), False], good: Good[s]) -> Good[after(s, Leave(t))]:
    match good:
        case Kept(_, _, apart, same):
            return Kept(
                lambda yes: not_both(False, yes, Refl()),
                lambda u: lambda runs: not_both(
                    s.plain(t), same_answer(s.plain, t, u, the_same_thread(s, good, t, u, known, runs), True, runs), quiet
                ),
                apart, same,
            )


def nobody_runs(s: Process, u: Nat, more: Eq[s.alone, False], p: And[Eq[s.alone, True], Eq[u < s.threads, True]]) -> And[
    Eq[s.alone, True], Eq[u < suc(s.threads), True]
]:
    match p:
        case Both(yes, _):
            return not_both(s.alone, yes, more)


def after_start(s: Process, more: Eq[s.alone, False], good: Good[s]) -> Good[after(s, Start())]:
    match good:
        case Kept(_, here, apart, same):
            return Kept(
                lambda yes: not_both(s.alone, yes, more), lambda u: lambda runs: nobody_runs(s, u, more, here(u)(runs)), apart, same
            )


def step(s: Process, m: Move, allowed: Allowed(s, m), good: Good[s]) -> Good[after(s, m)]:
    match m, allowed:
        case (Test(t), Both(known, _)):
            return after_test(s, t, known, good)
        case (Load(t), _):
            return after_load(s, t, good)
        case (Store(t, x), Both(mine, _)):
            return after_store(s, t, x, mine, good)
        case (Swap(t, x), Both(known, mine)):
            return after_swap(s, t, x, known, mine, good)
        case (Leave(t), Both(known, quiet)):
            return after_leave(s, t, known, quiet, good)
        case (Start(), more):
            return after_start(s, more, good)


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


def entered(cell: Nat) -> Process:
    """The process entry has written the word, and nothing else of the program has run."""
    return State(1, True, lambda _: False, lambda _: False, lambda _: False, lambda _: 0, cell)


def undisturbed(cell: Nat, v: Process, run: Run[entered(cell), v], t: Nat, runs: Eq[v.plain(t), True], has: Eq[v.loaded(t), True]) -> Eq[
    v.read(t), v.cell
]:
    """In every run, what a plain operation loaded is in the cell until it stores."""
    match run_good(entered(cell), v, run, Kept(
        lambda _: Refl(), lambda _: lambda no: not_both(False, no, Refl()), lambda _: lambda no: not_both(False, no, Refl()),
        lambda _: lambda no: lambda _: not_both(False, no, Refl()),
    )):
        case Kept(_, _, _, same):
            return same(t)(runs)(has)


def as_modelled() -> And[
    And[Eq[entry_says_one_before_all(), True], Eq[start_says_more_first(), True]],
    And[Eq[foreign_code_starts_them_there(), True], Eq[nobody_else_writes(), True]],
]:
    """The runtime writes the word where the moves above say."""
    return Both(Both(Refl(), Refl()), Both(Refl(), Refl()))
