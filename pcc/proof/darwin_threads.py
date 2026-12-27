"""On macOS a program has one thread until it says otherwise.

``sole_thread.py`` starts where nothing of the program has run and the word
says "one thread". The system enters a program on macOS without that word, so
the main thread runs a few operations of the runtime with their locks first.
Then ``main`` writes 1. It does so between two operations, before any code of
the program, and no other thread that runs code of pcc exists. What the thread
read before does not matter: ``undisturbed_on_macos`` is ``undisturbed`` for any
such past.

``Start`` is then each new thread that runs code of pcc, whoever starts it, and
``Leave`` comes before it: the runtime writes -1 in front of its own
``pthread_create`` and in front of the first instruction of foreign code that
could be given a function of pcc. ``darwin_threads_source.py`` has these places,
read from the runtime, from pcc's library and from the code generator, and
``as_modelled_on_macos`` checks them.

Not covered is a library that a program did not ask for and that finds a
function of pcc by itself.
"""
from __future__ import annotations

from pcc.proof.darwin_threads_source import (
    main_says_one_before_all, modules_announce_foreign_code, nobody_else_says_one, own_modules_are_quiet, runtime_announces_foreign_code,
    runtime_start_says_more_first,
)
from pcc.proof.orders import not_both
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Fn, Nat
from pcc.proof.sole_thread import Kept, Process, Run, State, run_good


def main_has_spoken(read: Fn[Nat, Nat], cell: Nat) -> Process:
    """One thread, between two operations, after whatever it read before."""
    return State(1, True, lambda _: False, lambda _: False, lambda _: False, read, cell)


def undisturbed_on_macos(read: Fn[Nat, Nat], cell: Nat, v: Process, run: Run[main_has_spoken(read, cell), v], t: Nat, runs: Eq[
    v.plain(t), True
], has: Eq[v.loaded(t), True]) -> Eq[v.read(t), v.cell]:
    """In every run, what a plain operation loaded is in the cell until it stores."""
    match run_good(main_has_spoken(read, cell), v, run, Kept(
        lambda _: Refl(), lambda _: lambda no: not_both(False, no, Refl()), lambda _: lambda no: not_both(False, no, Refl()),
        lambda _: lambda no: lambda _: not_both(False, no, Refl()),
    )):
        case Kept(_, _, _, same):
            return same(t)(runs)(has)


def as_modelled_on_macos() -> And[
    And[Eq[main_says_one_before_all(), True], Eq[nobody_else_says_one(), True]],
    And[
        And[Eq[runtime_start_says_more_first(), True], Eq[runtime_announces_foreign_code(), True]],
        And[Eq[own_modules_are_quiet(), True], Eq[modules_announce_foreign_code(), True]],
    ],
]:
    """The word is written where the moves of ``sole_thread.py`` say."""
    return Both(Both(Refl(), Refl()), Both(Both(Refl(), Refl()), Both(Refl(), Refl())))
