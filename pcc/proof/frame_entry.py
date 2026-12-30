"""A function that links the record of its frame itself does what the runtime does.

A thread has the address of its innermost frame record and a count of the
activations that it is in. ``py_recursion_enter`` compares the count with a
limit, which is 0 while a signal waits for its handler, and may refuse there.
Otherwise it counts the activation and links its record: the record keeps the
address that the thread had. ``py_recursion_leave`` gives that address back and
counts down, unless the count is 0 already, which is an error of the compiler.

Code for ELF x86-64 (``self_backend_x86_mir_emit.link_frame``) does the entry
itself and calls the runtime where the count has reached the limit:
``entered_alike``. It leaves without a look at the count (``unlink_frame``).
``never_below``: whatever a function calls between the two, the count is not 0
then, so the runtime's look at it would find nothing. ``restores``: the thread
is as it was before the call. Both are about activations that end in the
opposite order to that of their beginning, write no record but their own and
do not leave where they were refused the entry, as compiled functions do;
``_where_refused`` of the instruction selection looks for the last. The machine
instructions are not part of the proof.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import And, Both, Eq, Refl, band, decided, monus
from pcc.proof.runtime import Bool, Data, Nat, rewrite


class Entry(Data):
    pass


@dataclass(frozen=True)
class Refused(Entry):
    pass


@dataclass(frozen=True)
class Entered(Entry):
    """The thread's record and count then, and the address that the record keeps."""

    top: Nat
    depth: Nat
    back: Nat


def enters(place: Nat, top: Nat, depth: Nat, limit: Nat, refuses: Bool) -> Entry:
    """``py_recursion_enter`` with the record at ``place``. ``refuses``: what ``_entry_refused`` answers."""
    if limit <= depth:
        if refuses:
            return Refused()
    return Entered(place, depth + 1, top)


def enters_here(place: Nat, top: Nat, depth: Nat, limit: Nat, refuses: Bool) -> Entry:
    """The code of the function, which calls the runtime at the limit."""
    if limit <= depth:
        return enters(place, top, depth, limit, refuses)
    return Entered(place, depth + 1, top)


def entered_alike(place: Nat, top: Nat, depth: Nat, limit: Nat, refuses: Bool) -> Eq[
        enters_here(place, top, depth, limit, refuses), enters(place, top, depth, limit, refuses)]:
    return decided(limit <= depth,
        lambda reached: rewrite(reached, rewrite(reached, Refl())),
        lambda below: rewrite(below, Refl()))


class Calls(Data):
    """What a function calls, one after the other."""


@dataclass(frozen=True)
class Ends(Calls):
    pass


@dataclass(frozen=True)
class Goes(Calls):
    """A call of a function with its record at ``place``, which is refused or
    calls ``inner``, and the calls ``after`` it."""

    place: Nat
    refused: Bool
    inner: Calls
    after: Calls


def run(calls: Calls, top: Nat, depth: Nat) -> And[Nat, Nat]:
    """The thread's record and count after the calls."""
    match calls:
        case Ends():
            return Both(top, depth)
        case Goes(place, refused, inner, after):
            if refused:
                return run(after, top, depth)
            match run(inner, place, depth + 1):
                case Both(_, count):
                    return run(after, top, monus(count, 1))


def restores(calls: Calls, top: Nat, depth: Nat) -> Eq[run(calls, top, depth), Both(top, depth)]:
    match calls:
        case Ends():
            return Refl()
        case Goes(place, refused, inner, after):
            match refused:
                case True:
                    return restores(after, top, depth)
                case False:
                    return rewrite(restores(inner, place, depth + 1), restores(after, top, depth))


def counted(calls: Calls, top: Nat, depth: Nat) -> Bool:
    """Whether no activation leaves with a count of 0."""
    match calls:
        case Ends():
            return True
        case Goes(place, refused, inner, after):
            if refused:
                return counted(after, top, depth)
            match run(inner, place, depth + 1):
                case Both(_, count):
                    return band(counted(inner, place, depth + 1), band(1 <= count, counted(after, top, monus(count, 1))))


def never_below(calls: Calls, top: Nat, depth: Nat) -> Eq[counted(calls, top, depth), True]:
    match calls:
        case Ends():
            return Refl()
        case Goes(place, refused, inner, after):
            match refused:
                case True:
                    return never_below(after, top, depth)
                case False:
                    return rewrite(restores(inner, place, depth + 1), rewrite(
                        never_below(inner, place, depth + 1), rewrite(never_below(after, top, depth), Refl())))
