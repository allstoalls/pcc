"""The word that every short way of one thread asks first says all that it stands for.

A count needs no lock when one thread runs, and no other work when no
count is probed, the log is off and the debug checks are off. ``pcc_counts_alone``
says the four in one word. ``word_means``: after any moves of the runtime, if the
word is 1, all four hold. Only the asking thread runs then (``one_runs.py``), so
nothing happens between the word and the steps of a short way: ``sole_thread.py``.

The settings get their values one after another, each at its first use, and the
log is quiet while it reads its own. ``counts_word_source.py`` has the word's
value as the runtime computes it, and says that the runtime makes no other move.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.counts_word_source import nobody_else_writes, off_before_a_thread, one_is_said, published, settings_are_published
from pcc.proof.orders import not_both
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Data


class Runtime(Data):
    """The four words, each as its question, and the word that stands for them."""


@dataclass(frozen=True)
class Words(Runtime):
    one: Bool
    counted: Bool
    quiet: Bool
    unchecked: Bool
    word: Bool


class Move(Data):
    pass


@dataclass(frozen=True)
class Entry(Move):
    """The process begins, with one thread."""


@dataclass(frozen=True)
class Alone(Move):
    """On macOS the system has entered the process, and what a setting needs may
    have run. Then main says that there is one thread, and publishes the word. A
    thread that begins to run alone among others does the same."""


@dataclass(frozen=True)
class Hush(Move):
    """The log is quiet while it reads its settings."""


@dataclass(frozen=True)
class Collector(Move):
    """The collector has its settings, and publishes the word."""

    value: Bool


@dataclass(frozen=True)
class Log(Move):
    value: Bool


@dataclass(frozen=True)
class Check(Move):
    value: Bool


@dataclass(frozen=True)
class Off(Move):
    """A thread is about to start, or code that may start one: the word is 0."""


@dataclass(frozen=True)
class More(Move):
    """And then the process has more than one."""


def begun() -> Runtime:
    return Words(False, False, False, False, False)


def after(s: Runtime, m: Move) -> Runtime:
    match s:
        case Words(one, counted, quiet, unchecked, word):
            match m:
                case Entry():
                    return Words(True, counted, quiet, unchecked, word)
                case Alone():
                    return Words(True, counted, quiet, unchecked, published(True, counted, quiet, unchecked))
                case Hush():
                    return Words(one, counted, True, unchecked, word)
                case Collector(value):
                    return Words(one, value, quiet, unchecked, published(one, value, quiet, unchecked))
                case Log(value):
                    return Words(one, counted, value, unchecked, published(one, counted, value, unchecked))
                case Check(value):
                    return Words(one, counted, quiet, value, published(one, counted, quiet, value))
                case Off():
                    return Words(one, counted, quiet, unchecked, False)
                case More():
                    return Words(False, counted, quiet, unchecked, False)


def run(s: Runtime, moves: list[Move]) -> Runtime:
    match moves:
        case []:
            return s
        case [m, *rest]:
            return run(after(s, m), rest)


def all_four(s: Runtime) -> Bool:
    return s.one and s.counted and s.quiet and s.unchecked


def stands(s: Runtime) -> Bool:
    """If the word is 1, the four are true."""
    return all_four(s) if s.word else True


def itself(b: Bool) -> Eq[b if b else True, True]:
    if b:
        return Refl()
    return Refl()


def one_more_true(counted: Bool, quiet: Bool, unchecked: Bool, one: Bool, word: Bool, yes: Eq[(one and counted and quiet and unchecked) if word else True, True]) -> And[
    Eq[(True and counted and quiet and unchecked) if word else True, True], Eq[(one and counted and True and unchecked) if word else True, True]
]:
    match one, counted, quiet, unchecked, word:
        case (True, True, True, True, True):
            return Both(Refl(), Refl())
        case (False, _, _, _, True):
            return not_both(False, yes, Refl())
        case (True, False, _, _, True):
            return not_both(False, yes, Refl())
        case (True, True, False, _, True):
            return not_both(False, yes, Refl())
        case (True, True, True, False, True):
            return not_both(False, yes, Refl())
        case (_, _, _, _, False):
            return Both(Refl(), Refl())


def one_move(s: Runtime, m: Move, yes: Eq[stands(s), True]) -> Eq[stands(after(s, m)), True]:
    match s:
        case Words(one, counted, quiet, unchecked, word):
            match m:
                case Entry():
                    match one_more_true(counted, quiet, unchecked, one, word, yes):
                        case Both(entered, _):
                            return entered
                case Alone():
                    return itself(published(True, counted, quiet, unchecked))
                case Hush():
                    match one_more_true(counted, quiet, unchecked, one, word, yes):
                        case Both(_, hushed):
                            return hushed
                case Collector(value):
                    return itself(published(one, value, quiet, unchecked))
                case Log(value):
                    return itself(published(one, counted, value, unchecked))
                case Check(value):
                    return itself(published(one, counted, quiet, value))
                case Off():
                    return Refl()
                case More():
                    return Refl()


def always(s: Runtime, moves: list[Move], yes: Eq[stands(s), True]) -> Eq[stands(run(s, moves)), True]:
    match moves:
        case []:
            return yes
        case [m, *rest]:
            return always(after(s, m), rest, one_move(s, m, yes))


def said(s: Runtime, yes: Eq[stands(s), True], one: Eq[s.word, True]) -> Eq[all_four(s), True]:
    match s:
        case Words(_, _, _, _, word):
            match word:
                case True:
                    return yes
                case False:
                    return not_both(False, one, Refl())


def word_means(moves: list[Move], one: Eq[run(begun(), moves).word, True]) -> Eq[all_four(run(begun(), moves)), True]:
    """Whenever the word is 1, there is one thread, no probe, no log and no check."""
    return said(run(begun(), moves), always(begun(), moves, Refl()), one)


def as_written() -> And[
    And[Eq[settings_are_published(), True], Eq[one_is_said(), True]], And[Eq[off_before_a_thread(), True], Eq[nobody_else_writes(), True]]
]:
    """The runtime makes these moves and no other."""
    return Both(Both(Refl(), Refl()), Both(Refl(), Refl()))
