"""An object dies in a process with one thread on the short way as it does on the long one.

``pcc_dealloc_alone`` takes the death of a str, an int, a float, bytes, a
complex, a tuple, a list, an exception and a dict when the process has one thread and nothing has to be noted.
``dies_as_before``: when it does its work, it has done what ``_finish_dead``
would have done, step by step, and when it declines, it has done nothing, so
that function goes on as before. ``last_as_before``: the last reference gets
there with the same steps.

A tuple or a list lets go of its items from the last one.
``item_as_before``: one round of that does the same without atomic steps, and
leaves the same items to ``py_decref``.

``_free_alone`` frees the cell of a dead object with plain stores. It asks
``pcc_allocator_free_small_alone`` first and then ``pcc_allocator_free_live_alone``,
which both do the same where they do something. The first finds the cache of the
thread in a word that has none at the beginning: the ``unfound`` theorems.
``leaf_as_before`` and ``memory_as_before`` say the same of it and of the two
functions that ask it first, and ``instance_as_before`` that a dead instance is
untracked and freed as by the three steps note, untrack and free.

``leaf_as_note_and_free``: where a leaf is freed in one step, the two steps
note and free, which bytes and a complex took before, do the same.

``_end_alone`` leaves out the two steps between for an object without items.
``ends_as_before``: it does all that those functions do, without the stores of
the count and of the flag of a dead object where the free cell then stores over
both words, or it leaves everything to them.

``lone_death_source.py`` has all of these as the runtime has them. That no
other thread comes between the load and the store of a word is
``lone_transaction.py``.
"""
from __future__ import annotations

from pcc.proof.lists import append
from pcc.proof.lone_death_source import (
    Bytes, Complex, Dead, Dict, Died, Event, Exc, Float, Int, Leaf, List, Other, Poison, Put, Str, Tag, Tuple, Untrack, Whole, Zero, dies, dies_alone, drops_alone,
    ends_alone, frees_alone, frees_alone_unfound, frees_leaf, frees_memory, is_dict, is_exc, is_list, is_tuple, item, item_alone, last, last_alone, notes, written_over,
)
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Or, Refl
from pcc.proof.runtime import Bool, Type


def right(said: And[Bool, list[Event]], whole: And[Bool, list[Event]]) -> Type:
    """The short way has done what the whole one does, or nothing."""
    match said:
        case Both(True, done):
            return Eq[whole, Both(True, done)]
        case Both(False, done):
            return Eq[done, []]


def last_as_before(immortal: Bool, plain: Bool, taken: Bool) -> right(last_alone(immortal, plain, taken), last(immortal, taken)):
    if immortal:
        return Refl()
    if plain:
        return Refl()
    return Refl()


def dies_as_before(
    weak: Bool, tracked: Bool, special: Bool, switching: Bool, exact: Bool, live: Bool, frees: Bool, deep: Bool,
    outermost: Bool, references: Bool, defers: Bool, tag: Tag,
) -> right(
    dies_alone(weak, tracked, special, switching, exact, live, frees, deep, outermost, tag),
    dies(weak, tracked, special, switching, exact, live, frees, deep, outermost, references, defers, tag),
):
    if weak:
        return Refl()
    match tag:
        case Str():
            if tracked:
                return Refl()
            if special:
                return Refl()
            if frees:
                if references:
                    return Refl()
                return Refl()
            return Refl()
        case Int():
            if tracked:
                return Refl()
            if special:
                return Refl()
            if frees:
                if references:
                    return Refl()
                return Refl()
            return Refl()
        case Float():
            if tracked:
                return Refl()
            if special:
                return Refl()
            if frees:
                if references:
                    return Refl()
                return Refl()
            return Refl()
        case Bytes():
            if tracked:
                return Refl()
            if special:
                return Refl()
            if frees:
                if references:
                    return Refl()
                return Refl()
            return Refl()
        case Complex():
            if tracked:
                return Refl()
            if special:
                return Refl()
            if frees:
                if references:
                    return Refl()
                return Refl()
            return Refl()
        case Tuple():
            if deep:
                return Refl()
            if switching:
                return Refl()
            if exact:
                if live:
                    if references:
                        return Refl()
                    return Refl()
                return Refl()
            return Refl()
        case List():
            if deep:
                return Refl()
            if switching:
                return Refl()
            if exact:
                if live:
                    if references:
                        return Refl()
                    return Refl()
                return Refl()
            return Refl()
        case Exc():
            if deep:
                return Refl()
            if switching:
                return Refl()
            if exact:
                if live:
                    if references:
                        return Refl()
                    return Refl()
                return Refl()
            return Refl()
        case Dict():
            if deep:
                return Refl()
            if switching:
                return Refl()
            if exact:
                if live:
                    if references:
                        return Refl()
                    return Refl()
                return Refl()
            return Refl()


def leaf_as_before(
    switching: Bool, near: Bool, legacy: Bool, bound: Bool, live: Bool, magazine: Bool, traced: Bool, poisoned: Bool,
) -> right(
    frees_alone(switching, near, legacy, bound, live, magazine, traced, poisoned),
    frees_leaf(switching, near, legacy, bound, live, magazine, traced, poisoned),
):
    if switching:
        return Refl()
    if magazine:
        if traced:
            if near:
                if live:
                    if poisoned:
                        return Refl()
                    return Refl()
                return Refl()
            if legacy:
                if live:
                    if poisoned:
                        return Refl()
                    return Refl()
                return Refl()
            if bound:
                if live:
                    if poisoned:
                        return Refl()
                    return Refl()
                return Refl()
            return Refl()
        if near:
            if live:
                if poisoned:
                    return Refl()
                return Refl()
            return Refl()
        if legacy:
            if live:
                if poisoned:
                    return Refl()
                return Refl()
            return Refl()
        if bound:
            if live:
                if poisoned:
                    return Refl()
                return Refl()
            return Refl()
        return Refl()
    return Refl()


def memory_as_before(
    switching: Bool, near: Bool, legacy: Bool, bound: Bool, live: Bool, magazine: Bool, traced: Bool, poisoned: Bool,
) -> right(
    frees_alone(switching, near, legacy, bound, live, magazine, traced, poisoned),
    frees_memory(switching, near, legacy, bound, live, magazine, traced, poisoned),
):
    if switching:
        return Refl()
    if magazine:
        if traced:
            if near:
                if live:
                    if poisoned:
                        return Refl()
                    return Refl()
                return Refl()
            if legacy:
                if live:
                    if poisoned:
                        return Refl()
                    return Refl()
                return Refl()
            if bound:
                if live:
                    if poisoned:
                        return Refl()
                    return Refl()
                return Refl()
            return Refl()
        if near:
            if live:
                if poisoned:
                    return Refl()
                return Refl()
            return Refl()
        if legacy:
            if live:
                if poisoned:
                    return Refl()
                return Refl()
            return Refl()
        if bound:
            if live:
                if poisoned:
                    return Refl()
                return Refl()
            return Refl()
        return Refl()
    return Refl()


def unfound_leaf_as_before(
    switching: Bool, near: Bool, legacy: Bool, bound: Bool, live: Bool, magazine: Bool, traced: Bool, poisoned: Bool,
) -> right(
    frees_alone_unfound(switching, near, legacy, bound, live, magazine, traced, poisoned),
    frees_leaf(switching, near, legacy, bound, live, magazine, traced, poisoned),
):
    if switching:
        return Refl()
    if magazine:
        if traced:
            if near:
                if live:
                    if poisoned:
                        return Refl()
                    return Refl()
                return Refl()
            if legacy:
                if live:
                    if poisoned:
                        return Refl()
                    return Refl()
                return Refl()
            if bound:
                if live:
                    if poisoned:
                        return Refl()
                    return Refl()
                return Refl()
            return Refl()
        if near:
            if live:
                if poisoned:
                    return Refl()
                return Refl()
            return Refl()
        if legacy:
            if live:
                if poisoned:
                    return Refl()
                return Refl()
            return Refl()
        if bound:
            if live:
                if poisoned:
                    return Refl()
                return Refl()
            return Refl()
        return Refl()
    return Refl()


def unfound_memory_as_before(
    switching: Bool, near: Bool, legacy: Bool, bound: Bool, live: Bool, magazine: Bool, traced: Bool, poisoned: Bool,
) -> right(
    frees_alone_unfound(switching, near, legacy, bound, live, magazine, traced, poisoned),
    frees_memory(switching, near, legacy, bound, live, magazine, traced, poisoned),
):
    if switching:
        return Refl()
    if magazine:
        if traced:
            if near:
                if live:
                    if poisoned:
                        return Refl()
                    return Refl()
                return Refl()
            if legacy:
                if live:
                    if poisoned:
                        return Refl()
                    return Refl()
                return Refl()
            if bound:
                if live:
                    if poisoned:
                        return Refl()
                    return Refl()
                return Refl()
            return Refl()
        if near:
            if live:
                if poisoned:
                    return Refl()
                return Refl()
            return Refl()
        if legacy:
            if live:
                if poisoned:
                    return Refl()
                return Refl()
            return Refl()
        if bound:
            if live:
                if poisoned:
                    return Refl()
                return Refl()
            return Refl()
        return Refl()
    return Refl()


def noted_and_freed(noted: And[Bool, list[Event]], freed: And[Bool, list[Event]]) -> And[Bool, list[Event]]:
    """The two steps of an object without items: note, free."""
    match noted, freed:
        case Both(_, first), Both(done, last):
            return Both(done, append(first, last))


def leaf_as_note_and_free(
    switching: Bool, near: Bool, legacy: Bool, bound: Bool, live: Bool, magazine: Bool, traced: Bool, poisoned: Bool,
) -> right(
    frees_alone(switching, near, legacy, bound, live, magazine, traced, poisoned),
    noted_and_freed(notes(switching, near, legacy, bound, live), frees_memory(switching, near, legacy, bound, live, magazine, traced, poisoned)),
):
    if switching:
        return Refl()
    if magazine:
        if traced:
            if near:
                if live:
                    if poisoned:
                        return Refl()
                    return Refl()
                return Refl()
            if legacy:
                if live:
                    if poisoned:
                        return Refl()
                    return Refl()
                return Refl()
            if bound:
                if live:
                    if poisoned:
                        return Refl()
                    return Refl()
                return Refl()
            return Refl()
        if near:
            if live:
                if poisoned:
                    return Refl()
                return Refl()
            return Refl()
        if legacy:
            if live:
                if poisoned:
                    return Refl()
                return Refl()
            return Refl()
        if bound:
            if live:
                if poisoned:
                    return Refl()
                return Refl()
            return Refl()
        return Refl()
    return Refl()


def both_ways(noted: And[Bool, list[Event]], freed: And[Bool, list[Event]]) -> And[Bool, list[Event]]:
    """The three steps of a dead instance: note, untrack, free."""
    match noted, freed:
        case Both(_, first), Both(done, last):
            return Both(done, append(first, append([Untrack()], last)))


def three_or_less(said: And[Bool, list[Event]], whole: And[Bool, list[Event]]) -> Type:
    """The one step is the three, or it has at most untracked the object, or it is not taken."""
    match said:
        case Both(True, done):
            return Eq[whole, Both(True, done)]
        case Both(False, done):
            return Or[Eq[done, []], Or[Eq[done, [Untrack()]], Eq[done, [Other()]]]]


def instance_as_before(
    switching: Bool, near: Bool, legacy: Bool, bound: Bool, live: Bool, magazine: Bool, traced: Bool, poisoned: Bool,
) -> three_or_less(
    drops_alone(switching, near, legacy, bound, live, magazine, traced, poisoned),
    both_ways(notes(switching, near, legacy, bound, live), frees_memory(switching, near, legacy, bound, live, magazine, traced, poisoned)),
):
    if switching:
        return Inr(Inr(Refl()))
    if magazine:
        if traced:
            if near:
                if live:
                    if poisoned:
                        return Inr(Inl(Refl()))
                    return Refl()
                return Inr(Inl(Refl()))
            if legacy:
                if live:
                    if poisoned:
                        return Inr(Inl(Refl()))
                    return Refl()
                return Inr(Inl(Refl()))
            if bound:
                if live:
                    if poisoned:
                        return Inr(Inl(Refl()))
                    return Refl()
                return Inr(Inl(Refl()))
            return Inr(Inl(Refl()))
        if near:
            if live:
                if poisoned:
                    return Inr(Inl(Refl()))
                return Refl()
            return Inr(Inl(Refl()))
        if legacy:
            if live:
                if poisoned:
                    return Inr(Inl(Refl()))
                return Refl()
            return Inr(Inl(Refl()))
        if bound:
            if live:
                if poisoned:
                    return Inr(Inl(Refl()))
                return Refl()
            return Inr(Inl(Refl()))
        return Inr(Inl(Refl()))
    return Inr(Inl(Refl()))


def item_as_before(empty: Bool, small: Bool, immortal: Bool, plain: Bool, dead: Bool, shared: Bool) -> Eq[
    item_alone(empty, small, immortal, plain, dead, shared), item(empty, small, immortal, plain, dead, shared)
]:
    if empty:
        return Refl()
    if small:
        return Refl()
    if plain:
        if immortal:
            return Refl()
        if dead:
            return Refl()
        if shared:
            return Refl()
        return Refl()
    return Refl()


# -- a leaf at once --------------------------------------------------------------

def puts(done: list[Event]) -> Bool:
    match done:
        case []:
            return False
        case [step, *rest]:
            match step:
                case Put():
                    return True
                case _:
                    return puts(rest)


def poisons(done: list[Event]) -> Bool:
    match done:
        case []:
            return False
        case [step, *rest]:
            match step:
                case Poison():
                    return True
                case _:
                    return poisons(rest)


def without_written_over(done: list[Event]) -> list[Event]:
    """The steps but for a store of the count before ``Put`` and one of the flags before ``Poison``, which store over it."""
    match done:
        case []:
            return []
        case [step, *rest]:
            match step:
                case Zero():
                    return without_written_over(rest) if puts(rest) else [step, *without_written_over(rest)]
                case Dead():
                    return without_written_over(rest) if poisons(rest) else [step, *without_written_over(rest)]
                case _:
                    return [step, *without_written_over(rest)]


def holds_items(tag: Tag) -> Bool:
    return is_tuple(tag) or is_list(tag) or is_exc(tag) or is_dict(tag)


def the_steps_between(switching: Bool, exact: Bool, live: Bool, deep: Bool, outermost: Bool) -> And[
    Eq[last_alone(False, True, True), Both(True, [Zero(), Dead(), Died()])], And[
        Eq[dies_alone(False, False, False, switching, exact, live, True, deep, outermost, Str()), Both(True, [Leaf()])], And[
            Eq[dies_alone(False, False, False, switching, exact, live, True, deep, outermost, Int()), Both(True, [Leaf()])],
            Eq[dies_alone(False, False, False, switching, exact, live, True, deep, outermost, Float()), Both(True, [Leaf()])],
        ]]]:
    """A leaf without a weak reference, of which nobody keeps a note, dies by ``Zero``, ``Dead`` and what ``Leaf`` is: ``leaf_as_before``."""
    return Both(Refl(), Both(Refl(), Both(Refl(), Refl())))


def the_steps_of_bytes(switching: Bool, exact: Bool, live: Bool, deep: Bool, outermost: Bool) -> And[
    Eq[dies_alone(False, False, False, switching, exact, live, True, deep, outermost, Bytes()), Both(True, [Leaf()])],
    Eq[dies_alone(False, False, False, switching, exact, live, True, deep, outermost, Complex()), Both(True, [Leaf()])],
]:
    return Both(Refl(), Refl())


def in_full(kept: Bool, freed: And[Bool, list[Event]]) -> And[Bool, list[Event]]:
    """These steps, or the long way."""
    if kept:
        return Both(True, [Whole()])
    match freed:
        case Both(done, steps):
            return Both(True, without_written_over([Zero(), Dead(), *steps]) if done else [Whole()])


def over() -> Eq[written_over(), True]:
    return Refl()


def a_cell(live: Bool, traced: Bool, poisoned: Bool) -> Eq[
    ends_alone(False, False, False, False, False, True, False, False, live, True, traced, poisoned, Str()),
    in_full(False, frees_alone(False, True, False, False, live, True, traced, poisoned)),
]:
    if traced:
        if live:
            if poisoned:
                return Refl()
            return Refl()
        return Refl()
    if live:
        if poisoned:
            return Refl()
        return Refl()
    return Refl()


def a_leaf(
    immortal: Bool, weak: Bool, tracked: Bool, special: Bool, switching: Bool, near: Bool, legacy: Bool, bound: Bool,
    live: Bool, magazine: Bool, traced: Bool, poisoned: Bool,
) -> Eq[
    ends_alone(immortal, weak, tracked, special, switching, near, legacy, bound, live, magazine, traced, poisoned, Str()),
    in_full(immortal or weak or tracked or special, frees_alone(switching, near, legacy, bound, live, magazine, traced, poisoned)),
]:
    if immortal:
        return Refl()
    if weak:
        return Refl()
    if tracked:
        return Refl()
    if special:
        return Refl()
    if switching:
        return Refl()
    if magazine:
        if traced:
            if near:
                return a_cell(live, traced, poisoned)
            if legacy:
                return a_cell(live, traced, poisoned)
            if bound:
                return a_cell(live, traced, poisoned)
            return Refl()
        if near:
            return a_cell(live, traced, poisoned)
        if legacy:
            return a_cell(live, traced, poisoned)
        if bound:
            return a_cell(live, traced, poisoned)
        return Refl()
    return Refl()


def ends_as_before(
    immortal: Bool, weak: Bool, tracked: Bool, special: Bool, switching: Bool, near: Bool, legacy: Bool, bound: Bool,
    live: Bool, magazine: Bool, traced: Bool, poisoned: Bool, tag: Tag,
) -> Eq[
    ends_alone(immortal, weak, tracked, special, switching, near, legacy, bound, live, magazine, traced, poisoned, tag),
    in_full(holds_items(tag) or immortal or weak or tracked or special,
            frees_alone(switching, near, legacy, bound, live, magazine, traced, poisoned)),
]:
    match tag:
        case Str():
            return a_leaf(immortal, weak, tracked, special, switching, near, legacy, bound, live, magazine, traced, poisoned)
        case Int():
            return a_leaf(immortal, weak, tracked, special, switching, near, legacy, bound, live, magazine, traced, poisoned)
        case Float():
            return a_leaf(immortal, weak, tracked, special, switching, near, legacy, bound, live, magazine, traced, poisoned)
        case Bytes():
            return a_leaf(immortal, weak, tracked, special, switching, near, legacy, bound, live, magazine, traced, poisoned)
        case Complex():
            return a_leaf(immortal, weak, tracked, special, switching, near, legacy, bound, live, magazine, traced, poisoned)
        case _:
            return Refl()
