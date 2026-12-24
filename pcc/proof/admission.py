"""A thread that has a young log has an ID.

``py_gc_track`` and ``py_gc_untrack`` have to admit a thread that the collector
does not know, which can wait for a stop. A thread with a young log needs no
such question: ``log_means_identity`` says that in every state of a thread, a
log implies an ID. So ``refused`` is the old answer (``same_answer``), and the
lookup that is left out would have read the ID and done nothing else.

Only the thread itself writes the two words. It gets its log in ``py_gc_track``
after the guard let it pass, and it loses both in ``thread_exit``, which is
read from the source with every call that could track an object in between.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.admission_source import DropIdentity, DropLog, Event, MayLog, refused, thread_exit
from pcc.proof.prelude import And, Both, Cons, Empty, Eq, List, Nil, Refl, absurd, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Type, impossible


class Words(Data):
    """The two thread-local words of one thread: whether each is set."""


@dataclass(frozen=True)
class Thread(Words):
    log: Bool
    identity: Bool


def log_of(t: Words) -> Bool:
    match t:
        case Thread(log, _):
            return log


def identity_of(t: Words) -> Bool:
    match t:
        case Thread(_, identity):
            return identity


def LogMeansIdentity(t: Words) -> Type:
    return Fn[Eq[log_of(t), True], Eq[identity_of(t), True]]


class Calls[before: Words, after: Words](Data):
    """Any number of calls of ``py_gc_track`` that returned."""


@dataclass(frozen=True)
class NoCall[t: Words](Calls[t, t]):
    pass


@dataclass(frozen=True)
class OneCall[a: Words, c: Words](Calls[a, c]):
    """The guard let the thread pass, so it has an ID now. It may have a log as well."""
    between: Words
    admitted: Eq[identity_of(between), True]
    rest: Calls[between, c]


class Does[event: Event, before: Words, after: Words](Data):
    pass


@dataclass(frozen=True)
class Logs[a: Words, b: Words](Does[MayLog(), a, b]):
    calls: Calls[a, b]


@dataclass(frozen=True)
class Logless[a: Words, b: Words](Does[DropLog(), a, b]):
    gone: Eq[log_of(b), False]
    same: Eq[identity_of(b), identity_of(a)]


@dataclass(frozen=True)
class Nameless[a: Words, b: Words](Does[DropIdentity(), a, b]):
    gone: Eq[identity_of(b), False]
    same: Eq[log_of(b), log_of(a)]


@dataclass(frozen=True)
class AlreadyNameless[a: Words, b: Words](Does[DropIdentity(), a, b]):
    """The branch around the store was not taken."""
    identity: Eq[identity_of(b), identity_of(a)]
    log: Eq[log_of(b), log_of(a)]


class Reaches[events: List[Event], before: Words, after: Words](Data):
    """``after`` is a state between two of the events, or after the last one."""


@dataclass(frozen=True)
class Now[events: List[Event], t: Words](Reaches[events, t, t]):
    pass


@dataclass(frozen=True)
class Next[event: Event, rest: List[Event], a: Words, c: Words](Reaches[Cons(event, rest), a, c]):
    between: Words
    does: Does[event, a, between]
    later: Reaches[rest, between, c]


def in_order(events: List[Event], log: Bool) -> Bool:
    """No ID is dropped while the thread may have a log."""
    match events:
        case Nil():
            return True
        case Cons(event, rest):
            match event:
                case MayLog():
                    return in_order(rest, True)
                case DropLog():
                    return in_order(rest, False)
                case DropIdentity():
                    return (not log) and in_order(rest, log)


def the_exit_is_in_order() -> Eq[in_order(thread_exit(), True), True]:
    return Refl()


def LoglessUnless(may: Bool, t: Words) -> Type:
    return Fn[Eq[may, False], Eq[log_of(t), False]]


def yes_is_not_no(e: Eq[True, False]) -> Empty:
    return impossible(e)


def no_is_not_yes(e: Eq[False, True]) -> Empty:
    return impossible(e)


def not_may(may: Bool, rest: Bool, e: Eq[(not may) and rest, True]) -> And[Eq[may, False], Eq[rest, True]]:
    match may:
        case False:
            return Both(Refl(), e)
        case True:
            return absurd(no_is_not_yes(e))


def after_calls(a: Words, b: Words, calls: Calls[a, b], good: LogMeansIdentity(a)) -> LogMeansIdentity(b):
    match calls:
        case NoCall():
            return good
        case OneCall(between, admitted, rest):
            return after_calls(between, b, rest, lambda _: admitted)


def exit_keeps(events: List[Event], a: Words, c: Words, may: Bool, run: Reaches[events, a, c], ordered: Eq[in_order(events, may), True], good: LogMeansIdentity(a), known: LoglessUnless(may, a)) -> LogMeansIdentity(c):
    match run:
        case Now():
            return good
        case Next(between, does, later):
            match events:
                case Cons(event, rest):
                    match does:
                        case Logs(calls):
                            return exit_keeps(rest, between, c, True, later, ordered, after_calls(a, between, calls, good), lambda e: absurd(yes_is_not_no(e)))
                        case Logless(gone, same):
                            return exit_keeps(rest, between, c, False, later, ordered, lambda has: absurd(no_is_not_yes(trans(sym(gone), has))), lambda _: gone)
                        case Nameless(gone, same):
                            match not_may(may, in_order(rest, may), ordered):
                                case Both(none, others):
                                    return exit_keeps(
                                        rest, between, c, may, later, others,
                                        lambda has: absurd(no_is_not_yes(trans(sym(trans(same, known(none))), has))), lambda e: trans(same, known(e)),
                                    )
                        case AlreadyNameless(identity, log):
                            match not_may(may, in_order(rest, may), ordered):
                                case Both(none, others):
                                    return exit_keeps(
                                        rest, between, c, may, later, others, lambda has: trans(identity, good(trans(sym(log), has))),
                                        lambda e: trans(log, known(e)),
                                    )


def log_means_identity(born: Words, exiting: Words, t: Words, nothing: Eq[log_of(born), False], life: Calls[born, exiting], run: Reaches[
    thread_exit(), exiting, t
]) -> LogMeansIdentity(t):
    """A thread starts without a log, tracks objects, and exits. A log means an ID in every state on the way."""
    return exit_keeps(
        thread_exit(), exiting, t, True, run, the_exit_is_in_order(),
        after_calls(born, exiting, life, lambda has: absurd(no_is_not_yes(trans(sym(nothing), has)))),
        lambda e: absurd(yes_is_not_no(e)),
    )


def guard_cases(log: Bool, identity: Bool, means: Fn[Eq[log, True], Eq[identity, True]]) -> Eq[refused(log, identity), not identity]:
    match log, identity:
        case (False, _):
            return Refl()
        case (True, True):
            return Refl()
        case (True, False):
            return absurd(no_is_not_yes(means(Refl())))


def same_answer(t: Words, means: LogMeansIdentity(t)) -> Eq[refused(log_of(t), identity_of(t)), not identity_of(t)]:
    """The guard refuses exactly the threads without an ID, as it did when it always asked."""
    return guard_cases(log_of(t), identity_of(t), means)
