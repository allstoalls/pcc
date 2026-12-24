"""Freeing a dead instance in one step does what the three steps did.

``free_source`` is the end of ``py_instance_dealloc`` with the functions that
it calls, translated from the runtime's source. Before the one step existed,
that end was ``three_steps``: note the death, untrack the object, free its
memory. ``one_step_frees`` says that whenever ``pcc_gc_free_dead_instance``
answers yes, the state it leaves is exactly the state that ``three_steps``
leaves. ``dealloc_ends_as_before`` adds the other answer: ``three_steps`` then
runs, from the first state, from the untracked one, or from what a failed try
to retire the storage left. A second untracking finds nothing to do, and a try
that fails writes nothing.

Nothing is assumed about the questions or the steps, so untracking may wait
and other threads may change every answer meanwhile.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.collection import look
from pcc.proof.collector_refinement import branch, otherwise
from pcc.proof.free_source import Steps, end_of_dealloc, free_dead_instance, free_object_memory, note_object_freeing, tried
from pcc.proof.prelude import And, Both, Empty, Eq, Inl, Inr, Refl, absurd, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Type, impossible


def three_steps[S: Type](r: Steps[S], s: S) -> S:
    return free_object_memory(r, r.untrack(note_object_freeing(r, s)))


def answer_of[S: Type](out: And[Bool, S]) -> Bool:
    match out:
        case Both(done, _):
            return done


def state_of[S: Type](out: And[Bool, S]) -> S:
    match out:
        case Both(_, s):
            return s


# -- what one try answered ---------------------------------------------------

class Answer[S: Type, out: And[Bool, S]](Data):
    pass


@dataclass(frozen=True)
class Yes[S: Type, out: And[Bool, S]](Answer[S, out]):
    state: S
    is_so: Eq[out, Both(True, state)]


@dataclass(frozen=True)
class No[S: Type, out: And[Bool, S]](Answer[S, out]):
    state: S
    is_so: Eq[out, Both(False, state)]


def answer[S: Type](out: And[Bool, S]) -> Answer[S, out]:
    match out:
        case Both(True, s):
            return Yes(s, Refl())
        case Both(False, s):
            return No(s, Refl())


# -- the one step, by what it was told ---------------------------------------

def no_note[S: Type](watched: Bool, plain: Bool, s: S, other: S, quiet: Eq[watched, False], yes: Eq[plain, True]) -> Eq[
    s if (not watched) and plain else other, s
]:
    match quiet, yes:
        case (Refl(), Refl()):
            return Refl()


def no_record[S: Type](watched: Bool, noted: Bool, s: S, other: S, quiet: Eq[watched, False]) -> Eq[
    other if watched and (not noted) else s, s
]:
    match quiet:
        case Refl():
            return Refl()


def retired[S: Type](r: Steps[S], a: S, s: S, e: Eq[r.retire(a), Both(True, s)]) -> Eq[
    tried(
        r.retire(a), lambda s: r.release(s),
        lambda s: tried(r.unregister(s), lambda s: r.release(s), lambda s: s),
    ), r.release(s)
]:
    return cong(lambda out: tried(out, lambda s: r.release(s), lambda s: tried(
        r.unregister(s), lambda s: r.release(s), lambda s: s
    )), e)


def frees_at_once[S: Type](
    r: Steps[S], a: S, s: S, quiet: Eq[r.watched(a), False], plain: Eq[r.plain(a), True], e: Eq[r.retire(a), Both(True, s)],
) -> Eq[free_object_memory(r, a), r.release(s)]:
    return branch(plain, trans(
        cong(
            lambda b: tried(r.retire(b), lambda s: r.release(s), lambda s: tried(r.unregister(s), lambda s: r.release(s), lambda s: s)),
            no_record(r.watched(a), r.noted(a), a, r.record(a), quiet),
        ),
        retired(r, a, s, e),
    ))


def three_steps_then[S: Type](
    r: Steps[S], s: S, last: S, quiet: Eq[r.watched(s), False], plain: Eq[r.plain(s), True],
    quiet2: Eq[r.watched(r.untrack(s)), False], plain2: Eq[r.plain(r.untrack(s)), True],
    e: Eq[r.retire(r.untrack(s)), Both(True, last)],
) -> Eq[three_steps(r, s), r.release(last)]:
    return trans(
        cong(lambda b: free_object_memory(r, r.untrack(b)), no_note(r.watched(s), r.plain(s), s, r.note_by_index(s), quiet, plain)),
        frees_at_once(r, r.untrack(s), last, quiet2, plain2, e),
    )


def negated(b: Bool, e: Eq[b, True]) -> Eq[not b, False]:
    return cong(lambda b: not b, e)


def refuted(b: Bool, e: Eq[b, False]) -> Eq[not b, True]:
    return cong(lambda b: not b, e)


class Outcome[S: Type, r: Steps[S], s: S](Data):
    """What ``pcc_gc_free_dead_instance`` did from the state ``s``."""


@dataclass(frozen=True)
class Freed[S: Type, r: Steps[S], s: S](Outcome[S, r, s]):
    """It freed the object, and the three steps leave the same state."""
    last: S
    ends: Eq[free_dead_instance(r, s), Both(True, last)]
    same: Eq[three_steps(r, s), last]


@dataclass(frozen=True)
class Untouched[S: Type, r: Steps[S], s: S](Outcome[S, r, s]):
    ends: Eq[free_dead_instance(r, s), Both(False, s)]


@dataclass(frozen=True)
class Untracked[S: Type, r: Steps[S], s: S](Outcome[S, r, s]):
    ends: Eq[free_dead_instance(r, s), Both(False, r.untrack(s))]


@dataclass(frozen=True)
class NotRetired[S: Type, r: Steps[S], s: S](Outcome[S, r, s]):
    """The storage was not live: its state is the one that the failed try left."""
    left: S
    failed: Eq[r.retire(r.untrack(s)), Both(False, left)]
    ends: Eq[free_dead_instance(r, s), Both(False, left)]


def answered[S: Type](r: Steps[S], out: And[Bool, S], known: And[Bool, S], e: Eq[out, known]) -> Eq[
    tried(out, lambda s: Both(True, r.release(s)), lambda s: Both(False, s)),
    tried(known, lambda s: Both(True, r.release(s)), lambda s: Both(False, s)),
]:
    return cong(lambda out: tried(out, lambda s: Both(True, r.release(s)), lambda s: Both(False, s)), e)


def after_retiring[S: Type](r: Steps[S], s: S, quiet: Eq[r.watched(s), False], plain: Eq[r.plain(s), True], quiet2: Eq[
    r.watched(r.untrack(s)), False
], plain2: Eq[r.plain(r.untrack(s)), True]) -> Eq[
    free_dead_instance(r, s),
    tried(r.retire(r.untrack(s)), lambda s: Both(True, r.release(s)), lambda s: Both(False, s)),
]:
    return otherwise(quiet, otherwise(negated(r.plain(s), plain), otherwise(
        quiet2, otherwise(negated(r.plain(r.untrack(s)), plain2), Refl())
    )))


def retiring[S: Type](r: Steps[S], s: S, quiet: Eq[r.watched(s), False], plain: Eq[r.plain(s), True], quiet2: Eq[
    r.watched(r.untrack(s)), False
], plain2: Eq[r.plain(r.untrack(s)), True]) -> Outcome[S, r, s]:
    match answer(r.retire(r.untrack(s))):
        case Yes(last, e):
            return Freed(
                r.release(last),
                trans(after_retiring(r, s, quiet, plain, quiet2, plain2), answered(r, r.retire(r.untrack(s)), Both(True, last), e)),
                three_steps_then(r, s, last, quiet, plain, quiet2, plain2, e),
            )
        case No(left, e):
            return NotRetired(
                left, e,
                trans(after_retiring(r, s, quiet, plain, quiet2, plain2), answered(r, r.retire(r.untrack(s)), Both(False, left), e)),
            )


def outcome[S: Type](r: Steps[S], s: S) -> Outcome[S, r, s]:
    match look(r.watched(s)):
        case Inl(armed):
            return Untouched(branch(armed, Refl()))
        case Inr(quiet):
            match look(r.plain(s)):
                case Inr(recorded):
                    return Untouched(otherwise(quiet, branch(refuted(r.plain(s), recorded), Refl())))
                case Inl(plain):
                    match look(r.watched(r.untrack(s))):
                        case Inl(armed):
                            return Untracked(otherwise(quiet, otherwise(negated(r.plain(s), plain), branch(armed, Refl()))))
                        case Inr(quiet2):
                            match look(r.plain(r.untrack(s))):
                                case Inr(recorded):
                                    return Untracked(otherwise(quiet, otherwise(negated(r.plain(s), plain), otherwise(
                                        quiet2, branch(refuted(r.plain(r.untrack(s)), recorded), Refl())
                                    ))))
                                case Inl(plain2):
                                    return retiring(r, s, quiet, plain, quiet2, plain2)


def dealloc_ends_as_before_when_freed[S: Type](r: Steps[S], s: S, last: S, ends: Eq[free_dead_instance(r, s), Both(True, last)], same: Eq[
    three_steps(r, s), last
]) -> Eq[end_of_dealloc(r, s), three_steps(r, s)]:
    return trans(cong(lambda out: tried(out, lambda s: s, lambda s: three_steps(r, s)), ends), sym(same))


def then_three_steps[S: Type](r: Steps[S], s: S, t: S, ends: Eq[free_dead_instance(r, s), Both(False, t)]) -> Eq[
    end_of_dealloc(r, s), three_steps(r, t)
]:
    return cong(lambda out: tried(out, lambda s: s, lambda s: three_steps(r, s)), ends)


class Ending[S: Type, r: Steps[S], s: S](Data):
    """The three steps ran, or left the same state, from one of these states."""


@dataclass(frozen=True)
class FromFirst[S: Type, r: Steps[S], s: S](Ending[S, r, s]):
    same: Eq[end_of_dealloc(r, s), three_steps(r, s)]


@dataclass(frozen=True)
class FromUntracked[S: Type, r: Steps[S], s: S](Ending[S, r, s]):
    same: Eq[end_of_dealloc(r, s), three_steps(r, r.untrack(s))]


@dataclass(frozen=True)
class FromFailedTry[S: Type, r: Steps[S], s: S](Ending[S, r, s]):
    left: S
    failed: Eq[r.retire(r.untrack(s)), Both(False, left)]
    same: Eq[end_of_dealloc(r, s), three_steps(r, left)]


def same_state[S: Type](s: S, t: S, e: Eq[Both(True, s), Both(True, t)]) -> Eq[s, t]:
    return cong(lambda out: state_of(out), e)


def same_answer[S: Type](s: S, t: S, e: Eq[Both(False, s), Both(True, t)]) -> Eq[False, True]:
    return cong(lambda out: answer_of(out), e)


def no_is_not_yes(e: Eq[False, True]) -> Empty:
    return impossible(e)


def other_answer[S: Type](r: Steps[S], s: S, last: S, left: S, ends: Eq[free_dead_instance(r, s), Both(False, left)], yes: Eq[
    free_dead_instance(r, s), Both(True, last)
]) -> Empty:
    return no_is_not_yes(same_answer(left, last, trans(sym(ends), yes)))


def one_step_frees[S: Type](r: Steps[S], s: S, last: S, yes: Eq[free_dead_instance(r, s), Both(True, last)]) -> Eq[
    three_steps(r, s), last
]:
    match outcome(r, s):
        case Freed(state, ends, same):
            return trans(same, same_state(state, last, trans(sym(ends), yes)))
        case Untouched(ends):
            return absurd(other_answer(r, s, last, s, ends, yes))
        case Untracked(ends):
            return absurd(other_answer(r, s, last, r.untrack(s), ends, yes))
        case NotRetired(left, _, ends):
            return absurd(other_answer(r, s, last, left, ends, yes))


def dealloc_ends_as_before[S: Type](r: Steps[S], s: S) -> Ending[S, r, s]:
    match outcome(r, s):
        case Freed(last, ends, same):
            return FromFirst(dealloc_ends_as_before_when_freed(r, s, last, ends, same))
        case Untouched(ends):
            return FromFirst(then_three_steps(r, s, s, ends))
        case Untracked(ends):
            return FromUntracked(then_three_steps(r, s, r.untrack(s), ends))
        case NotRetired(left, failed, ends):
            return FromFailedTry(left, failed, then_three_steps(r, s, left, ends))
