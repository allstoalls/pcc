"""An object dies in a process with one thread on the short way as it does on the long one.

``pcc_dealloc_alone`` takes the death of a str, an int, a float, a tuple, a
list and a dict when the process has one thread and nothing has to be noted.
``dies_as_before``: when it does its work, it has done what ``_finish_dead``
would have done, step by step, and when it declines, it has done nothing, so
that function goes on as before. ``last_as_before``: the last reference gets
there with the same steps.

A tuple or a list lets go of its items from the last one.
``item_as_before``: one round of that does the same without atomic steps, and
leaves the same items to ``py_decref``.

``_free_alone`` frees the cell of a dead object with plain stores.
``leaf_as_before`` and ``memory_as_before`` say the same of it and of the two
functions that ask it first, and ``instance_as_before`` that a dead instance is
untracked and freed as by the three steps note, untrack and free.

``lone_death_source.py`` has all of these as the runtime has them. That no
other thread comes between the load and the store of a word is
``lone_transaction.py``.
"""
from __future__ import annotations

from pcc.proof.lists import append
from pcc.proof.lone_death_source import (
    Dict, Event, Float, Int, List, Other, Str, Tag, Tuple, Untrack, dies, dies_alone, drops_alone, frees_alone, frees_leaf, frees_memory,
    item, item_alone, last, last_alone, notes,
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
    weak: Bool, tracked: Bool, special: Bool, watched: Bool, switching: Bool, nameless: Bool, exact: Bool, live: Bool, frees: Bool, deep: Bool,
    outermost: Bool, references: Bool, defers: Bool, tag: Tag,
) -> right(
    dies_alone(weak, tracked, special, watched, switching, nameless, exact, live, frees, deep, outermost, tag),
    dies(weak, tracked, special, watched, switching, nameless, exact, live, frees, deep, outermost, references, defers, tag),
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
        case Tuple():
            if deep:
                return Refl()
            if watched:
                return Refl()
            if switching:
                return Refl()
            if nameless:
                if exact:
                    if live:
                        if references:
                            return Refl()
                        return Refl()
                    return Refl()
                return Refl()
            return Refl()
        case List():
            if deep:
                return Refl()
            if watched:
                return Refl()
            if switching:
                return Refl()
            if nameless:
                if exact:
                    if live:
                        if references:
                            return Refl()
                        return Refl()
                    return Refl()
                return Refl()
            return Refl()
        case Dict():
            if deep:
                return Refl()
            if watched:
                return Refl()
            if switching:
                return Refl()
            if nameless:
                if exact:
                    if live:
                        if references:
                            return Refl()
                        return Refl()
                    return Refl()
                return Refl()
            return Refl()


def leaf_as_before(
    watched: Bool, switching: Bool, nameless: Bool, near: Bool, legacy: Bool, bound: Bool, live: Bool, magazine: Bool, traced: Bool, poisoned: Bool,
) -> right(
    frees_alone(watched, switching, nameless, near, legacy, bound, live, magazine, traced, poisoned),
    frees_leaf(watched, switching, nameless, near, legacy, bound, live, magazine, traced, poisoned),
):
    if watched:
        return Refl()
    if switching:
        return Refl()
    if nameless:
        if magazine:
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
    return Refl()


def memory_as_before(
    watched: Bool, switching: Bool, nameless: Bool, near: Bool, legacy: Bool, bound: Bool, live: Bool, magazine: Bool, traced: Bool, poisoned: Bool,
) -> right(
    frees_alone(watched, switching, nameless, near, legacy, bound, live, magazine, traced, poisoned),
    frees_memory(watched, switching, nameless, near, legacy, bound, live, magazine, traced, poisoned),
):
    if watched:
        return Refl()
    if switching:
        return Refl()
    if nameless:
        if magazine:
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
    watched: Bool, switching: Bool, nameless: Bool, near: Bool, legacy: Bool, bound: Bool, live: Bool, magazine: Bool, traced: Bool, poisoned: Bool,
) -> three_or_less(
    drops_alone(watched, switching, nameless, near, legacy, bound, live, magazine, traced, poisoned),
    both_ways(notes(watched, switching, nameless, near, legacy, bound, live), frees_memory(watched, switching, nameless, near, legacy, bound, live, magazine, traced, poisoned)),
):
    if watched:
        return Inr(Inr(Refl()))
    if switching:
        return Inr(Inr(Refl()))
    if nameless:
        if magazine:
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
    return Inr(Inr(Refl()))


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
