"""A file that nothing refers to is closed once, whoever comes first, and freeing it closes nothing.

A text file, its buffer and the raw file below name one C stream, and the
lowest open one closes it. All of them can lie in one cycle, and the collector
finalizes them in an order of its own before it empties their slots.

``closed_once``: whatever the order, the finalizers of a chain call ``fclose``
as often as a stream was open: once, or never if the program has closed it.
``freeing_closes_nothing``: what the collector frees has nothing pending, and
then the deallocator only gives back what the file owns. So it needs none of
the slots that the collector has emptied. ``the_exception_stays`` and
``the_error_is_reported``: an exception on its way when the finalizer runs is
the same afterwards, and one of the close goes to sys.unraisablehook.
``the_collector_closes_it`` ties the parts together, and ``another_object``
is about a file whose work another object does.

``file_retirement_source.py`` has the functions as the runtime has them. That
an object with a pending finalizer is not freed is ``late_finalizers.py``.
Taken for granted: the words of a chain change only by these functions while
the collector has it, ``fclose`` closes the stream that it is given, and the
objects behind a library file close themselves once.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, band_right, both
from pcc.proof.file_retirement_source import (
    Alive, Close, CloseLower, CloseOther, CloseStream, Dealloc, Dispatch, DropStream, Dying, Event, Finalize, Free, FreeTexts, Mark, One,
    ReleaseDict, ReleaseLinked, ReleaseLower, Report, Shut, Swap, Zero, close_file, collector_asks, dealloc, dispatch, dispose, finalize, finalize_round,
    new_lower, pending,
)
from pcc.proof.lists import length
from pcc.proof.prelude import And, Both, Eq, Maybe, Nothing, Refl, absurd
from pcc.proof.runtime import Bool, Data, Nat, linear, rewrite


def answer(way: And[Bool, list[Event]]) -> Bool:
    return way.left


def done(way: And[Bool, list[Event]]) -> list[Event]:
    return way.right


# -- a chain of files, the one that open returned first ---------------------------


class Layer(Data):
    pass


@dataclass(frozen=True)
class File(Layer):
    """``ended``: its finalizer has run. ``stream``: it names the C stream."""

    ended: Bool
    closed: Bool
    stream: Bool


def some(files: list[Layer]) -> Bool:
    match files:
        case []:
            return False
        case _:
            return True


def carried(events: list[Event], ended: Bool, closed: Bool, stream: Bool, rest: list[Layer], under: And[list[Layer], Nat], times: Nat) -> And[
        list[Layer], Nat]:
    """The chain after this happened in its first file, with the calls of ``fclose``. ``under`` is what closing the rest of it gives."""
    match events:
        case []:
            return Both([File(ended, closed, stream), *rest], times)
        case [event, *more]:
            match event:
                case Shut():
                    return carried(more, ended, True, stream, rest, under, times)
                case DropStream():
                    return carried(more, ended, closed, False, rest, under, times)
                case CloseLower():
                    return carried(more, ended, closed, stream, under.left, under, times + under.right)
                case CloseStream():
                    return carried(more, ended, closed, stream, rest, under, times + 1)
                case _:
                    return carried(more, ended, closed, stream, rest, under, times)


def shut(files: list[Layer]) -> And[list[Layer], Nat]:
    """``_file_close`` of the first file."""
    match files:
        case []:
            return Both([], 0)
        case [File(ended, closed, stream), *rest]:
            return carried(done(close_file(False, False, False, closed, some(rest), stream)), ended, closed, stream, rest, shut(rest), 0)


def marked(files: list[Layer]) -> list[Layer]:
    match files:
        case []:
            return []
        case [File(_, closed, stream), *rest]:
            return [File(True, closed, stream), *rest]


def run(events: list[Event], files: list[Layer], times: Nat) -> And[list[Layer], Nat]:
    """The chain after the finalizer of its first file."""
    match events:
        case []:
            return Both(files, times)
        case [event, *more]:
            match event:
                case Mark():
                    return run(more, marked(files), times)
                case Close():
                    return run(more, shut(files).left, times + shut(files).right)
                case _:
                    return run(more, files, times)


def end(files: list[Layer]) -> And[list[Layer], Nat]:
    """``py_file_finalize`` of the first file."""
    match files:
        case []:
            return Both([], 0)
        case [File(ended, closed, stream), *rest]:
            return run(done(finalize(ended, False, closed)), [File(ended, closed, stream), *rest], 0)


def end_at(files: list[Layer], place: Nat) -> And[list[Layer], Nat]:
    """That of the file at this place."""
    match files, place:
        case ([], _):
            return Both([], 0)
        case (_, 0):
            return end(files)
        case ([file, *rest], _):
            return Both([file, *end_at(rest, place - 1).left], end_at(rest, place - 1).right)


def end_in(files: list[Layer], order: list[Nat]) -> And[list[Layer], Nat]:
    """One finalizer after the other."""
    match order:
        case []:
            return Both(files, 0)
        case [place, *more]:
            return Both(end_in(end_at(files, place).left, more).left, end_at(files, place).right + end_in(end_at(files, place).left, more).right)


# -- what holds for a chain ----------------------------------------------------------


def held(files: list[Layer]) -> Nat:
    """How many streams the chain has still to close: that of its last file."""
    match files:
        case []:
            return 0
        case [File(_, closed, stream), *rest]:
            return held(rest) if some(rest) else 0 if closed else 1 if stream else 0


def all_closed(files: list[Layer]) -> Bool:
    match files:
        case []:
            return True
        case [File(_, closed, _), *rest]:
            return closed and all_closed(rest)


def orderly(files: list[Layer]) -> Bool:
    """A file whose finalizer ran is closed, and what is below a closed file is closed."""
    match files:
        case []:
            return True
        case [File(ended, closed, _), *rest]:
            return (closed if ended else True) and ((all_closed(rest) if closed else True) and orderly(rest))


def opened_is_orderly(stream: Bool) -> Eq[orderly([File(False, False, stream)]), True]:
    """``open`` makes such a chain."""
    return Refl()


def a_layer_keeps_it_orderly(ended: Bool, closed: Bool, stream: Bool, before: Eq[orderly([File(ended, closed, stream)]), True]) -> Eq[
        orderly([File(ended, closed, stream), File(False, new_lower(closed, stream).left, new_lower(closed, stream).right)]), True]:
    """And ``_new_lower`` below its last file."""
    match ended, closed:
        case (True, True):
            return Refl()
        case (True, False):
            return absurd(linear(before))
        case (False, True):
            return Refl()
        case (False, False):
            return Refl()


def a_layer_holds_as_much(ended: Bool, closed: Bool, stream: Bool) -> Eq[
        held([File(ended, closed, stream), File(False, new_lower(closed, stream).left, new_lower(closed, stream).right)]),
        held([File(ended, closed, stream)])]:
    """The new file names the stream of the one above, and there is still one to close."""
    return Refl()


def closed_is_orderly(files: list[Layer], closed: Eq[all_closed(files), True]) -> Eq[orderly(files), True]:
    match files:
        case []:
            return Refl()
        case [File(ended, shut_, _), *rest]:
            match shut_:
                case True:
                    match ended:
                        case True:
                            return both(closed, closed_is_orderly(rest, closed))
                        case False:
                            return both(closed, closed_is_orderly(rest, closed))
                case False:
                    return absurd(linear(closed))


def closed_holds_nothing(files: list[Layer], closed: Eq[all_closed(files), True]) -> Eq[held(files), 0]:
    match files:
        case []:
            return Refl()
        case [File(_, shut_, _), *rest]:
            match shut_:
                case True:
                    match rest:
                        case []:
                            return Refl()
                        case _:
                            return closed_holds_nothing(rest, closed)
                case False:
                    return absurd(linear(closed))


# -- closing the first file ------------------------------------------------------------


def shut_shape(files: list[Layer]) -> Eq[some(shut(files).left), some(files)]:
    match files:
        case []:
            return Refl()
        case [File(_, closed, stream), *rest]:
            match closed, rest, stream:
                case (True, _, _):
                    return Refl()
                case (False, [], True):
                    return Refl()
                case (False, [], False):
                    return Refl()
                case (False, [_, *_], _):
                    return Refl()


def shut_counts(files: list[Layer]) -> Eq[shut(files).right + held(shut(files).left), held(files)]:
    """Each call of ``fclose`` is for a stream that was still to close."""
    match files:
        case []:
            return Refl()
        case [File(_, closed, stream), *rest]:
            match closed, rest, stream:
                case (True, _, _):
                    return linear()
                case (False, [], True):
                    return Refl()
                case (False, [], False):
                    return Refl()
                case (False, [_, *_], _):
                    return rewrite(shut_shape(rest), linear(shut_counts(rest)))


def shut_closes(
    ended: Bool, closed: Bool, stream: Bool, rest: list[Layer], tidy: Eq[(all_closed(rest) if closed else True) and orderly(rest), True],
) -> Eq[all_closed(shut([File(ended, closed, stream), *rest]).left), True]:
    match closed, rest, stream:
        case (True, _, _):
            return band_left(all_closed(rest), orderly(rest), tidy)
        case (False, [], True):
            return Refl()
        case (False, [], False):
            return Refl()
        case (False, [File(e, c, s), *more], _):
            return shut_closes(e, c, s, more, band_right(c if e else True, (all_closed(more) if c else True) and orderly(more), tidy))


# -- the finalizer of the first file -----------------------------------------------------


def end_shape(files: list[Layer]) -> Eq[some(end(files).left), some(files)]:
    match files:
        case []:
            return Refl()
        case [File(ended, closed, stream), *rest]:
            match ended, closed:
                case (True, _):
                    return Refl()
                case (False, True):
                    return Refl()
                case (False, False):
                    return shut_shape([File(True, False, stream), *rest])


def end_counts(files: list[Layer]) -> Eq[end(files).right + held(end(files).left), held(files)]:
    match files:
        case []:
            return Refl()
        case [File(ended, closed, stream), *rest]:
            match ended, closed:
                case (True, _):
                    return linear()
                case (False, True):
                    return linear()
                case (False, False):
                    return linear(shut_counts([File(True, False, stream), *rest]))


def end_closes(files: list[Layer], tidy: Eq[orderly(files), True]) -> Eq[all_closed(end(files).left), True]:
    match files:
        case []:
            return Refl()
        case [File(ended, closed, stream), *rest]:
            match ended, closed:
                case (True, True):
                    return band_left(all_closed(rest), orderly(rest), tidy)
                case (True, False):
                    return absurd(linear(tidy))
                case (False, True):
                    return band_left(all_closed(rest), orderly(rest), tidy)
                case (False, False):
                    return shut_closes(True, False, stream, rest, tidy)


# -- of any file -----------------------------------------------------------------------------


def end_at_shape(files: list[Layer], place: Nat) -> Eq[some(end_at(files, place).left), some(files)]:
    match files, place:
        case ([], _):
            return Refl()
        case ([_, *_], 0):
            return end_shape(files)
        case ([_, *_], _):
            return Refl()


def end_at_counts(files: list[Layer], place: Nat) -> Eq[end_at(files, place).right + held(end_at(files, place).left), held(files)]:
    match files, place:
        case ([], _):
            return Refl()
        case ([_, *_], 0):
            return end_counts(files)
        case ([File(_, _, _), *rest], _):
            match rest:
                case []:
                    return linear()
                case [_, *_]:
                    return rewrite(end_at_shape(rest, place - 1), linear(end_at_counts(rest, place - 1)))


def end_at_keeps_closed(files: list[Layer], place: Nat, closed: Eq[all_closed(files), True]) -> Eq[all_closed(end_at(files, place).left), True]:
    match files, place:
        case ([], _):
            return Refl()
        case ([File(ended, shut_, _), *_], 0):
            match ended, shut_:
                case (_, False):
                    return absurd(linear(closed))
                case (True, True):
                    return closed
                case (False, True):
                    return closed
        case ([File(_, shut_, _), *rest], _):
            match shut_:
                case True:
                    return end_at_keeps_closed(rest, place - 1, closed)
                case False:
                    return absurd(linear(closed))


def end_at_keeps(files: list[Layer], place: Nat, tidy: Eq[orderly(files), True]) -> Eq[orderly(end_at(files, place).left), True]:
    match files, place:
        case ([], _):
            return Refl()
        case ([_, *_], 0):
            return closed_is_orderly(end(files).left, end_closes(files, tidy))
        case ([File(ended, closed, _), *rest], _):
            match ended, closed:
                case (True, True):
                    return both(
                        end_at_keeps_closed(rest, place - 1, band_left(all_closed(rest), orderly(rest), tidy)),
                        end_at_keeps(rest, place - 1, band_right(all_closed(rest), orderly(rest), tidy)),
                    )
                case (True, False):
                    return absurd(linear(tidy))
                case (False, True):
                    return both(
                        end_at_keeps_closed(rest, place - 1, band_left(all_closed(rest), orderly(rest), tidy)),
                        end_at_keeps(rest, place - 1, band_right(all_closed(rest), orderly(rest), tidy)),
                    )
                case (False, False):
                    return end_at_keeps(rest, place - 1, tidy)


def end_at_holds_nothing(files: list[Layer], place: Nat, inside: Eq[place < length(files), True], tidy: Eq[orderly(files), True]) -> Eq[
        held(end_at(files, place).left), 0]:
    match files, place:
        case ([], _):
            return absurd(linear(inside))
        case ([_, *_], 0):
            return closed_holds_nothing(end(files).left, end_closes(files, tidy))
        case ([File(ended, closed, _), *rest], _):
            match rest:
                case []:
                    return absurd(linear(inside))
                case [_, *_]:
                    under = band_right(
                        all_closed(rest) if closed else True, orderly(rest),
                        band_right(closed if ended else True, (all_closed(rest) if closed else True) and orderly(rest), tidy),
                    )
                    return rewrite(end_at_shape(rest, place - 1), end_at_holds_nothing(rest, place - 1, linear(inside), under))


# -- the theorems ----------------------------------------------------------------------------


def end_in_counts(files: list[Layer], order: list[Nat]) -> Eq[end_in(files, order).right + held(end_in(files, order).left), held(files)]:
    match order:
        case []:
            return linear()
        case [place, *more]:
            return linear(end_at_counts(files, place), end_in_counts(end_at(files, place).left, more))


def closed_once(files: list[Layer], first: Nat, more: list[Nat], inside: Eq[first < length(files), True], tidy: Eq[orderly(files), True]) -> Eq[
        end_in(files, [first, *more]).right, held(files)]:
    """In whatever order the finalizers run, one of them closes the stream, if there is one to close."""
    return linear(
        end_at_counts(files, first), end_at_holds_nothing(files, first, inside, tidy), end_in_counts(end_at(files, first).left, more),
    )


def at_most_one(files: list[Layer]) -> Eq[held(files) <= 1, True]:
    match files:
        case []:
            return Refl()
        case [File(_, closed, stream), *rest]:
            match rest, closed, stream:
                case ([_, *_], _, _):
                    return at_most_one(rest)
                case ([], True, _):
                    return Refl()
                case ([], False, True):
                    return Refl()
                case ([], False, False):
                    return Refl()


def it_stays_orderly(files: list[Layer], order: list[Nat], tidy: Eq[orderly(files), True]) -> Eq[orderly(end_in(files, order).left), True]:
    match order:
        case []:
            return tidy
        case [place, *more]:
            return it_stays_orderly(end_at(files, place).left, more, end_at_keeps(files, place, tidy))


def the_collector_asks_the_file(ended: Bool, detached: Bool, closed: Bool) -> Eq[collector_asks(ended, detached, closed), pending(ended, detached, closed)]:
    return Refl()


def the_finalizer_settles(detached: Bool, closed: Bool) -> Eq[answer(collector_asks(True, detached, closed)), False]:
    """Whatever the close did: the header says first that the finalizer has run."""
    return Refl()


def freeing_closes_nothing(ended: Bool, detached: Bool, closed: Bool, settled: Eq[answer(collector_asks(ended, detached, closed)), False]) -> Eq[
        done(dealloc(ended, detached, closed)), [FreeTexts(), ReleaseLower(), ReleaseDict(), ReleaseLinked(), Free()]]:
    match ended, closed, detached:
        case (True, _, _):
            return Refl()
        case (False, True, _):
            return Refl()
        case (False, False, True):
            return Refl()
        case (False, False, False):
            return absurd(linear(settled))


def the_last_release_closes_first() -> Eq[done(dealloc(False, False, False)), [
        Alive(), One(), Finalize(), Zero(), Dying(), FreeTexts(), ReleaseLower(), ReleaseDict(), ReleaseLinked(), Free()]]:
    """Without the collector the deallocator finalizes the file, which counts one meanwhile."""
    return Refl()


def the_collector_closes_it() -> And[Eq[done(finalize_round()), [Dispatch()]], And[Eq[done(dispatch()), [Finalize()]], Eq[done(dispose()), [Dealloc()]]]]:
    return Both(Refl(), Both(Refl(), Refl()))


def another_object(library: Bool, detached: Bool, closed: Bool, lower: Bool, stream: Bool) -> Eq[
        done(close_file(True, library, detached, closed, lower, stream)), [CloseOther()]]:
    """A direct foreign object dispatches its own close."""
    return Refl()


def native_library_claims_close_once() -> And[
        Eq[done(close_file(False, True, False, False, True, False)), [Shut(), DropStream(), CloseOther()]],
        Eq[done(close_file(False, True, False, True, True, False)), []]]:
    """The published native parent claims closure before calling the retained library layer."""
    return Both(Refl(), Refl())


def what_was_given_away_stays(ended: Bool, closed: Bool) -> Eq[answer(collector_asks(ended, True, closed)), False]:
    """A detached file has no finalizer left, so it does not close the file that it gave away."""
    match ended, closed:
        case (True, _):
            return Refl()
        case (False, True):
            return Refl()
        case (False, False):
            return Refl()


# -- exceptions ----------------------------------------------------------------------------


class Thread(Data):
    pass


@dataclass(frozen=True)
class Exceptions(Thread):
    """The exception on its way, the one that the finalizer keeps, and what sys.unraisablehook got."""

    current: Maybe[Nat]
    kept: Maybe[Nat]
    told: Maybe[Nat]


def after(events: list[Event], current: Maybe[Nat], kept: Maybe[Nat], told: Maybe[Nat], raised: Maybe[Nat]) -> Thread:
    """``raised`` is what the close leaves."""
    match events:
        case []:
            return Exceptions(current, kept, told)
        case [event, *more]:
            match event:
                case Swap():
                    return after(more, kept, current, told, raised)
                case Close():
                    return after(more, raised, kept, told, raised)
                case Report():
                    return after(more, Nothing(), kept, current, raised)
                case _:
                    return after(more, current, kept, told, raised)


def the_error_is_reported(current: Maybe[Nat], raised: Maybe[Nat]) -> Eq[
        after(done(finalize(False, False, False)), current, Nothing(), Nothing(), raised), Exceptions(current, Nothing(), raised)]:
    """The exception that was on its way is there again, and the hook got that of the close."""
    return Refl()


def the_exception_stays(ended: Bool, detached: Bool, closed: Bool, current: Maybe[Nat], raised: Maybe[Nat], settled: Eq[
        answer(pending(ended, detached, closed)), False]) -> Eq[
        after(done(finalize(ended, detached, closed)), current, Nothing(), Nothing(), raised), Exceptions(current, Nothing(), Nothing())]:
    match ended, closed, detached:
        case (True, _, _):
            return Refl()
        case (False, True, _):
            return Refl()
        case (False, False, True):
            return Refl()
        case (False, False, False):
            return absurd(linear(settled))
