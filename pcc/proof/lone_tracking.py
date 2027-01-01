"""The only thread tells the collector of an object, and takes it back, on the short way as on the long one.

``py_gc_track`` and ``py_gc_untrack`` first ask whether the process has one
thread. Then nobody reads the flags of an object, the count of the objects that
the collector knows or the log of the young ones between two steps of this
thread, and plain loads and stores are enough (``lone_transaction.py``).

The two ways do not take the same steps. The long one keeps its changes of the
count in a word of the thread and adds 64 of them at a time to the shared one,
so what is compared is what they leave. ``tracked_as_before`` and
``untracked_as_before``: the object has the same flags, the log the same
entries in the same order and the two counts the same sum, or the short way has
done nothing and the long one goes on.

``forgotten_as_before``: an object that is the last entry of the log or the one
before it leaves the log as ``_young_log_forget`` has it leave, which looks at
the last four.

``never_late``: the thread asks whether a collection is due when its log is as
long as a multiple of 64. From one time to the next it has told the collector
of at most 63 objects more than it took back.

``one_log`` and ``one_magazine``: the word that the only thread reads in the
place of its own has the same as that one, or nothing.

``lone_tracking_source.py`` has both ways, and who stores those words, as the
runtime has them.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, band_right, both, le_antisym, le_false_lt, le_trans, monus_at_most, nat_eq_of_eq
from pcc.proof.collector_refinement import look
from pcc.proof.lone_tracking_source import (
    Ask, Begins, Chunk, Clear, Down, Ends, Event, Flag, Forget, Forgets, Learns, Node, Over, OwnDown, OwnUp, Publish, Shorter, Step, Up, Write, logs,
    magazines, track, track_alone, untrack, untrack_alone,
)
from pcc.proof.orders import not_both
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, monus
from pcc.proof.runtime import Bool, Data, Fn, Nat, Type, linear, rewrite


# -- what the collector has ---------------------------------------------------------

class World(Data):
    pass


@dataclass(frozen=True)
class Has(World):
    """The flags of the object, the changes of the shared count and those that wait in the word of the thread,
    each as so many up and so many down, and the current chunk of the log from its last entry on."""

    tracked: Bool
    young: Bool
    up: Nat
    down: Nat
    own_up: Nat
    own_down: Nat
    log: list[Nat]


def among(window: Nat, thing: Nat, log: list[Nat]) -> Bool:
    """One of the next ``window`` entries is the object."""
    match window:
        case 0:
            return False
        case _:
            match log:
                case []:
                    return False
                case [entry, *others]:
                    return True if entry == thing else among(window - 1, thing, others)


def in_its_place(thing: Nat, last: Nat, log: list[Nat]) -> list[Nat]:
    """``last`` is where the object was."""
    match log:
        case []:
            return []
        case [entry, *others]:
            return [last, *others] if entry == thing else [entry, *in_its_place(thing, last, others)]


def forgotten(thing: Nat, log: list[Nat]) -> list[Nat]:
    """``_young_log_forget``: the last entry takes the place of the object, if that is one of the last four."""
    match log:
        case []:
            return []
        case [last, *others]:
            return others if last == thing else (in_its_place(thing, last, others) if among(3, thing, others) else [last, *others])


def over(log: list[Nat]) -> list[Nat]:
    match log:
        case [last, _, *others]:
            return [last, last, *others]
        case _:
            return log


def shorter(log: list[Nat]) -> list[Nat]:
    match log:
        case []:
            return []
        case [_, *others]:
            return others


def after(done: list[Event], thing: Nat, w: World) -> World:
    """What the steps leave. ``Chunk`` and ``Node`` are on no way that the short one takes."""
    match done:
        case []:
            return w
        case [step, *others]:
            match step:
                case Flag():
                    return after(others, thing, Has(True, True, w.up, w.down, w.own_up, w.own_down, w.log))
                case Clear():
                    return after(others, thing, Has(False, w.young, w.up, w.down, w.own_up, w.own_down, w.log))
                case Up():
                    return after(others, thing, Has(w.tracked, w.young, w.up + 1, w.down, w.own_up, w.own_down, w.log))
                case Down():
                    return after(others, thing, Has(w.tracked, w.young, w.up, w.down + 1, w.own_up, w.own_down, w.log))
                case OwnUp():
                    return after(others, thing, Has(w.tracked, w.young, w.up, w.down, w.own_up + 1, w.own_down, w.log))
                case OwnDown():
                    return after(others, thing, Has(w.tracked, w.young, w.up, w.down, w.own_up, w.own_down + 1, w.log))
                case Publish():
                    return after(others, thing, Has(w.tracked, w.young, w.up + w.own_up, w.down + w.own_down, 0, 0, w.log))
                case Write():
                    return after(others, thing, Has(w.tracked, w.young, w.up, w.down, w.own_up, w.own_down, [thing, *w.log]))
                case Over():
                    return after(others, thing, Has(w.tracked, w.young, w.up, w.down, w.own_up, w.own_down, over(w.log)))
                case Shorter():
                    return after(others, thing, Has(w.tracked, w.young, w.up, w.down, w.own_up, w.own_down, shorter(w.log)))
                case Forget():
                    return after(others, thing, Has(w.tracked, w.young, w.up, w.down, w.own_up, w.own_down, forgotten(thing, w.log)))
                case _:
                    return after(others, thing, w)


class Alike[a: World, b: World](Data):
    pass


@dataclass(frozen=True)
class Same[a: World, b: World](Alike[a, b]):
    """The same flags, the same log and the same count of objects."""

    tracked: Eq[a.tracked, b.tracked]
    young: Eq[a.young, b.young]
    up: Eq[a.up + a.own_up, b.up + b.own_up]
    down: Eq[a.down + a.own_down, b.down + b.own_down]
    log: Eq[a.log, b.log]


def right(said: And[Bool, list[Event]], whole: And[Bool, list[Event]], thing: Nat, w: World) -> Type:
    """The short way leaves what the whole one leaves, or has done nothing."""
    match said, whole:
        case Both(True, done), Both(_, steps):
            return Alike[after(done, thing, w), after(steps, thing, w)]
        case Both(False, done), _:
            return Eq[done, []]


def tracked_as_before(
    known: Bool, built: Bool, immortal: Bool, room: Bool, last: Bool, full: Bool, rising: Bool, thing: Nat, w: World,
) -> right(track_alone(known, built, w.tracked, immortal, room, last), track(known, built, w.tracked, immortal, room, last, full, rising), thing, w):
    match w:
        case Has(tracked, young, up, down, own_up, own_down, log):
            if known:
                if built:
                    return Refl()
                if room:
                    if tracked:
                        return Refl()
                    if immortal:
                        return Refl()
                    if last:
                        return Refl()
                    if full:
                        if rising:
                            return Same(Refl(), Refl(), linear(), Refl(), Refl())
                        return Same(Refl(), Refl(), linear(), Refl(), Refl())
                    return Same(Refl(), Refl(), linear(), Refl(), Refl())
                if tracked:
                    return Refl()
                if immortal:
                    return Refl()
                return Refl()
            return Refl()


def two(log: list[Nat]) -> Bool:
    match log:
        case [_, _, *_]:
            return True
        case _:
            return False


def newest(thing: Nat, log: list[Nat]) -> Bool:
    match log:
        case []:
            return False
        case [entry, *_]:
            return entry == thing


def second(thing: Nat, log: list[Nat]) -> Bool:
    match log:
        case [_, entry, *_]:
            return entry == thing
        case _:
            return False


def forgotten_as_before(thing: Nat, last: Nat, entry: Nat, others: list[Nat]) -> And[
    Fn[Eq[last == thing, True], Eq[shorter([last, entry, *others]), forgotten(thing, [last, entry, *others])]],
    Fn[Eq[last == thing, False], Fn[Eq[entry == thing, True], Eq[shorter(over([last, entry, *others])), forgotten(thing, [last, entry, *others])]]],
]:
    return Both(
        lambda here: rewrite(here, Refl()),
        lambda other: lambda here: rewrite(other, rewrite(here, Refl())),
    )


def untracked_as_before(
    known: Bool, built: Bool, viewed: Bool, full: Bool, rising: Bool, thing: Nat, w: World,
) -> right(
    untrack_alone(known, built, viewed, w.tracked, w.young, two(w.log), newest(thing, w.log), second(thing, w.log)),
    untrack(built, viewed, w.tracked, w.young, full, rising), thing, w,
):
    match w:
        case Has(tracked, young, up, down, own_up, own_down, log):
            if known:
                if built:
                    return Refl()
                if viewed:
                    return Refl()
                if tracked:
                    if young:
                        match log:
                            case []:
                                return Refl()
                            case [last, *before]:
                                match before:
                                    case []:
                                        return Refl()
                                    case [entry, *others]:
                                        match look(last == thing):
                                            case Inl(here):
                                                if full:
                                                    if rising:
                                                        return rewrite(here, Same(Refl(), Refl(), Refl(), linear(), rewrite(here, Refl())))
                                                    return rewrite(here, Same(Refl(), Refl(), Refl(), linear(), rewrite(here, Refl())))
                                                return rewrite(here, Same(Refl(), Refl(), Refl(), linear(), rewrite(here, Refl())))
                                            case Inr(other):
                                                match look(entry == thing):
                                                    case Inl(here):
                                                        if full:
                                                            if rising:
                                                                return rewrite(other, rewrite(here, Same(Refl(), Refl(), Refl(), linear(), rewrite(other, rewrite(here, Refl())))))
                                                            return rewrite(other, rewrite(here, Same(Refl(), Refl(), Refl(), linear(), rewrite(other, rewrite(here, Refl())))))
                                                        return rewrite(other, rewrite(here, Same(Refl(), Refl(), Refl(), linear(), rewrite(other, rewrite(here, Refl())))))
                                                    case Inr(neither):
                                                        return rewrite(other, rewrite(neither, Refl()))
                    if full:
                        if rising:
                            return Same(Refl(), Refl(), Refl(), linear(), Refl())
                        return Same(Refl(), Refl(), Refl(), linear(), Refl())
                    return Same(Refl(), Refl(), Refl(), linear(), Refl())
                return Same(Refl(), Refl(), Refl(), Refl(), Refl())
            return Refl()


# -- when a collection is due ---------------------------------------------------------

class Move(Data):
    """What the only thread does with the log, whose length has the remainder ``place`` by 64."""


@dataclass(frozen=True)
class Told(Move):
    """An object is new to the collector, and its entry the last one."""


@dataclass(frozen=True)
class Dropped(Move):
    """An object is taken back, and its entry leaves the log."""


@dataclass(frozen=True)
class Left(Move):
    """An object is taken back that is old, or whose entry stays."""


def back(place: Nat) -> Nat:
    match place:
        case 0:
            return 63
        case _:
            return place - 1


def few_more(start: Nat, count: Nat, place: Nat) -> Bool:
    return count <= start + place and place <= 63


def one_more(place: Nat, low: Eq[place <= 63, True], goes_on: Eq[place == 63, False]) -> Eq[place + 1 <= 63, True]:
    match look(63 <= place):
        case Inl(high):
            return not_both(place == 63, nat_eq_of_eq(place, 63, le_antisym(place, 63, low, high)), goes_on)
        case Inr(below):
            return le_false_lt(63, place, below)


def one_back(start: Nat, count: Nat, place: Nat, few: Eq[count <= start + place, True], low: Eq[place <= 63, True]) -> Eq[
        few_more(start, monus(count, 1), back(place)), True]:
    match place:
        case 0:
            match count:
                case 0:
                    return Refl()
                case _:
                    left: Eq[count - 1 <= start + 63, True] = linear(few)
                    return both(left, Refl())
        case _:
            under: Eq[place - 1 <= 63, True] = linear(low)
            match count:
                case 0:
                    return under
                case _:
                    left: Eq[count - 1 <= start + (place - 1), True] = linear(few)
                    return both(left, under)


def until_it_asks(start: Nat, count: Nat, place: Nat, moves: list[Move]) -> Bool:
    """After each move the collector has at most ``place`` objects more than at the ``start``, until the thread asks."""
    match moves:
        case []:
            return few_more(start, count, place)
        case [Told(), *later]:
            return True if place == 63 else few_more(start, count + 1, place + 1) and until_it_asks(start, count + 1, place + 1, later)
        case [Dropped(), *later]:
            return few_more(start, monus(count, 1), back(place)) and until_it_asks(start, monus(count, 1), back(place), later)
        case [Left(), *later]:
            return few_more(start, monus(count, 1), place) and until_it_asks(start, monus(count, 1), place, later)


def never_late(start: Nat, count: Nat, place: Nat, moves: list[Move], near: Eq[few_more(start, count, place), True]) -> Eq[
        until_it_asks(start, count, place, moves), True]:
    few, low = band_left(count <= start + place, place <= 63, near), band_right(count <= start + place, place <= 63, near)
    match moves:
        case []:
            return near
        case [Told(), *later]:
            match look(place == 63):
                case Inl(asks):
                    return rewrite(asks, Refl())
                case Inr(goes_on):
                    more: Eq[count + 1 <= start + (place + 1), True] = linear(few)
                    onward = both(more, one_more(place, low, goes_on))
                    return rewrite(goes_on, both(onward, never_late(start, count + 1, place + 1, later, onward)))
        case [Dropped(), *later]:
            fewer = one_back(start, count, place, few, low)
            return both(fewer, never_late(start, monus(count, 1), back(place), later, fewer))
        case [Left(), *later]:
            fewer = both(le_trans(monus(count, 1), count, start + place, monus_at_most(count, 1), few), low)
            return both(fewer, never_late(start, monus(count, 1), place, later, fewer))


def learned(steps: list[Step], own: Bool, word: Bool) -> And[Bool, Bool]:
    """Whether the thread's own word has something, and the other the same, after the steps of a function.
    The other has something only where it is what the own one has: no step changes that into something else."""
    match steps:
        case []:
            return Both(own, word)
        case [Begins(), *later]:
            return learned(later, True, word)
        case [Ends(), *later]:
            return learned(later, False, word)
        case [Learns(), *later]:
            return learned(later, own, own)
        case [Forgets(), *later]:
            return learned(later, own, False)


def told_rightly(now: And[Bool, Bool]) -> Bool:
    match now:
        case Both(own, word):
            return own or not word


def each_keeps(functions: list[list[Step]], own: Bool) -> Bool:
    """Where the other word has nothing or what the own one has, it is so after each of the functions."""
    match functions:
        case []:
            return True
        case [steps, *others]:
            return told_rightly(learned(steps, own, False)) and told_rightly(learned(steps, own, own)) and each_keeps(others, own)


def one_log(own: Bool) -> Eq[each_keeps(logs(), own), True]:
    if own:
        return Refl()
    return Refl()


def one_magazine(own: Bool) -> Eq[each_keeps(magazines(), own), True]:
    if own:
        return Refl()
    return Refl()
