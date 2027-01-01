"""A tuple of constants is one object of the image, and nothing ever frees it or what it has.

``constant_key`` (pcc/frontends/python/codegen/constant_tuples.py) says what a
literal is, and displays with one key get one object. ``one_value``: two
literals with one key are the same literal, so True, 1 and 1.0 are three, and
``same_display`` says it of whole displays. ``all_last``: every object that can
be reached from the made one is immortal, at any depth. ``stays``: whatever the
program takes and lets go of, such an object keeps its count, so no release is
the last one. The collector frees only what it tracks, and it tracks none of
these; what they have is as permanent as they are, so leaving them out of a
trace loses no object.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, band_right, nat_eq_true
from pcc.proof.callable_birth import Constant, End, Leaf, Tuple, immortal
from pcc.proof.prelude import Empty, Eq, Refl, absurd, cong, monus, trans
from pcc.proof.runtime import Bool, Data, Nat, linear, rewrite


class Literal(Data):
    """A constant with its type: the number is its place among the values of the type."""


@dataclass(frozen=True)
class Text(Literal):
    value: Nat


@dataclass(frozen=True)
class Octets(Literal):
    value: Nat


@dataclass(frozen=True)
class Nothing(Literal):
    pass


@dataclass(frozen=True)
class Truth(Literal):
    value: Bool


@dataclass(frozen=True)
class Real(Literal):
    """``repr`` tells floats apart, -0.0 and 0.0 too."""

    value: Nat


@dataclass(frozen=True)
class Whole(Literal):
    value: Nat


def sort(it: Literal) -> Nat:
    """The first part of ``constant_key``: "str", "bytes", "storage", "float" and "int"."""
    match it:
        case Text(_):
            return 0
        case Octets(_):
            return 1
        case Nothing():
            return 2
        case Truth(_):
            return 2
        case Real(_):
            return 3
        case Whole(_):
            return 4


def value(it: Literal) -> Nat:
    """The second part. Of "storage" it is the name: that of None, True or False."""
    match it:
        case Text(at):
            return at
        case Octets(at):
            return at
        case Nothing():
            return 0
        case Truth(yes):
            return 1 if yes else 2
        case Real(at):
            return at
        case Whole(at):
            return at


def one_key(a: Literal, b: Literal) -> Bool:
    return sort(a) == sort(b) and value(a) == value(b)


def one_truth(x: Bool, y: Bool, alike: Eq[(1 if x else 2) == (1 if y else 2), True]) -> Eq[x, y]:
    if x:
        if y:
            return Refl()
        return absurd(linear(alike))
    if y:
        return absurd(linear(alike))
    return Refl()


def no_truth(yes: Bool, alike: Eq[0 == (1 if yes else 2), True]) -> Empty:
    if yes:
        return linear(alike)
    return linear(alike)


def none_is_no_truth(yes: Bool, alike: Eq[(1 if yes else 2) == 0, True]) -> Empty:
    if yes:
        return linear(alike)
    return linear(alike)


def one_value(a: Literal, b: Literal, alike: Eq[one_key(a, b), True]) -> Eq[a, b]:
    match a:
        case Text(x):
            match b:
                case Text(y):
                    return cong(lambda k: Text(k), nat_eq_true(x, y, alike))
                case Octets(_):
                    return absurd(linear(alike))
                case Nothing():
                    return absurd(linear(alike))
                case Truth(_):
                    return absurd(linear(alike))
                case Real(_):
                    return absurd(linear(alike))
                case Whole(_):
                    return absurd(linear(alike))
        case Octets(x):
            match b:
                case Text(_):
                    return absurd(linear(alike))
                case Octets(y):
                    return cong(lambda k: Octets(k), nat_eq_true(x, y, alike))
                case Nothing():
                    return absurd(linear(alike))
                case Truth(_):
                    return absurd(linear(alike))
                case Real(_):
                    return absurd(linear(alike))
                case Whole(_):
                    return absurd(linear(alike))
        case Nothing():
            match b:
                case Text(_):
                    return absurd(linear(alike))
                case Octets(_):
                    return absurd(linear(alike))
                case Nothing():
                    return Refl()
                case Truth(y):
                    return absurd(no_truth(y, alike))
                case Real(_):
                    return absurd(linear(alike))
                case Whole(_):
                    return absurd(linear(alike))
        case Truth(x):
            match b:
                case Text(_):
                    return absurd(linear(alike))
                case Octets(_):
                    return absurd(linear(alike))
                case Nothing():
                    return absurd(none_is_no_truth(x, alike))
                case Truth(y):
                    return cong(lambda k: Truth(k), one_truth(x, y, alike))
                case Real(_):
                    return absurd(linear(alike))
                case Whole(_):
                    return absurd(linear(alike))
        case Real(x):
            match b:
                case Text(_):
                    return absurd(linear(alike))
                case Octets(_):
                    return absurd(linear(alike))
                case Nothing():
                    return absurd(linear(alike))
                case Truth(_):
                    return absurd(linear(alike))
                case Real(y):
                    return cong(lambda k: Real(k), nat_eq_true(x, y, alike))
                case Whole(_):
                    return absurd(linear(alike))
        case Whole(x):
            match b:
                case Text(_):
                    return absurd(linear(alike))
                case Octets(_):
                    return absurd(linear(alike))
                case Nothing():
                    return absurd(linear(alike))
                case Truth(_):
                    return absurd(linear(alike))
                case Real(_):
                    return absurd(linear(alike))
                case Whole(y):
                    return cong(lambda k: Whole(k), nat_eq_true(x, y, alike))


class Display(Data):
    """The items of a tuple display."""


@dataclass(frozen=True)
class NoMore(Display):
    pass


@dataclass(frozen=True)
class One(Display):
    item: Literal
    rest: Display


@dataclass(frozen=True)
class Inside(Display):
    items: Display
    rest: Display


def one_object(a: Display, b: Display) -> Bool:
    """Whether ``constant_key`` gives both the same key."""
    match a:
        case NoMore():
            match b:
                case NoMore():
                    return True
                case One(_, _):
                    return False
                case Inside(_, _):
                    return False
        case One(item, rest):
            match b:
                case NoMore():
                    return False
                case One(other, others):
                    return one_key(item, other) and one_object(rest, others)
                case Inside(_, _):
                    return False
        case Inside(items, rest):
            match b:
                case NoMore():
                    return False
                case One(_, _):
                    return False
                case Inside(other, others):
                    return one_object(items, other) and one_object(rest, others)


def same_display(a: Display, b: Display, alike: Eq[one_object(a, b), True]) -> Eq[a, b]:
    match a:
        case NoMore():
            match b:
                case NoMore():
                    return Refl()
                case One(_, _):
                    return absurd(linear(alike))
                case Inside(_, _):
                    return absurd(linear(alike))
        case One(item, rest):
            match b:
                case NoMore():
                    return absurd(linear(alike))
                case One(other, others):
                    first = one_value(item, other, band_left(one_key(item, other), one_object(rest, others), alike))
                    after = same_display(rest, others, band_right(one_key(item, other), one_object(rest, others), alike))
                    return trans(cong(lambda k: One(k, rest), first), cong(lambda k: One(other, k), after))
                case Inside(_, _):
                    return absurd(linear(alike))
        case Inside(items, rest):
            match b:
                case NoMore():
                    return absurd(linear(alike))
                case One(_, _):
                    return absurd(linear(alike))
                case Inside(other, others):
                    first = same_display(items, other, band_left(one_object(items, other), one_object(rest, others), alike))
                    after = same_display(rest, others, band_right(one_object(items, other), one_object(rest, others), alike))
                    return trans(cong(lambda k: Inside(k, rest), first), cong(lambda k: Inside(other, k), after))


# -- what is in the image ---------------------------------------------------------------

def made(items: Display) -> Constant:
    """``_tuple_object``: the header of each object says PY_FLAG_IMMORTAL, as those of the literals do. A tagged int has no header."""
    match items:
        case NoMore():
            return End()
        case One(_, rest):
            return Leaf(True, made(rest))
        case Inside(inside, rest):
            return Tuple(True, made(inside), made(rest))


def all_last(items: Display) -> Eq[immortal(made(items)), True]:
    match items:
        case NoMore():
            return Refl()
        case One(_, rest):
            return rewrite(all_last(rest), Refl())
        case Inside(inside, rest):
            return rewrite(all_last(inside), rewrite(all_last(rest), Refl()))


class Move(Data):
    """What a program does with a reference to an object."""


@dataclass(frozen=True)
class Takes(Move):
    pass


@dataclass(frozen=True)
class LetsGo(Move):
    pass


def count(lasts: Bool, now: Nat, moves: list[Move]) -> Nat:
    """py_incref and py_decref ask for the flag first."""
    match moves:
        case []:
            return now
        case [Takes(), *rest]:
            return count(lasts, now if lasts else now + 1, rest)
        case [LetsGo(), *rest]:
            return count(lasts, now if lasts else monus(now, 1), rest)


def stays(now: Nat, moves: list[Move]) -> Eq[count(True, now, moves), now]:
    match moves:
        case []:
            return Refl()
        case [Takes(), *rest]:
            return stays(now, rest)
        case [LetsGo(), *rest]:
            return stays(now, rest)
