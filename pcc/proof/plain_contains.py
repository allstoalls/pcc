"""A str or a small int equals what it did, and is found in a tuple as the scan with py_obj_eq finds it.

``py_obj_eq_value`` compares two texts, and two small ints, before it asks what
sorts of objects it has. ``equal_as_asked``: ``_eq_value_asked``, to which it
leaves all others, says the same of them.

``_tuple_has_plain`` looks at the items without a reference to them and answers
for a str, a small int and None. ``same_as_scan``: when it says yes or no, the
scan that calls ``py_obj_eq`` for every item says the same. At any other item
it says neither, and ``py_obj_contains`` makes that scan from the start.

The items need no reference: a tuple does not change, its caller holds it, and
neither function calls code of the program before it has its answer.

``plain_contains_source.py`` has these functions as the runtime has them.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_of_eq, nat_eq_true
from pcc.proof.plain_contains_source import Answer, Ask, Item, No, Nothing, Rest, Small, Text, Yes, asked, plain, scan, value
from pcc.proof.prelude import Eq, Refl, Tt, Unit, cong
from pcc.proof.runtime import Bool, Fn, Nat, Type


def right(said: Answer, whole: Bool) -> Type:
    """What the quick look said is what the whole scan answers."""
    match said:
        case Yes():
            return Eq[whole, True]
        case No():
            return Eq[whole, False]
        case Ask():
            return Unit


def yes_or_no(placed: Bool, same: Bool) -> Eq[same, True if placed and same else (True if same else False)]:
    if same:
        if placed:
            return Refl()
        return Refl()
    if placed:
        return Refl()
    return Refl()


def equal_as_asked(a: Item, b: Item) -> Eq[value(a, b), asked(a, b)]:
    match a:
        case Text(a_place, a_text):
            match b:
                case Text(b_place, b_text):
                    return yes_or_no(a_place == b_place, a_text == b_text)
                case Small(_):
                    return Refl()
                case Nothing():
                    return Refl()
                case Rest(_, _):
                    return Refl()
        case Small(a_number):
            match b:
                case Text(_, _):
                    return Refl()
                case Small(b_number):
                    return Refl()
                case Nothing():
                    return Refl()
                case Rest(_, _):
                    return Refl()
        case Nothing():
            match b:
                case Text(_, _):
                    return Refl()
                case Small(_):
                    return Refl()
                case Nothing():
                    return Refl()
                case Rest(_, _):
                    return Refl()
        case Rest(_, _):
            match b:
                case Text(_, _):
                    return Refl()
                case Small(_):
                    return Refl()
                case Nothing():
                    return Refl()
                case Rest(_, _):
                    return Refl()


def same_size(a: Nat, b: Nat, size: Fn[Nat, Nat], same: Eq[a == b, True]) -> Eq[size(a) == size(b), True]:
    return nat_eq_of_eq(size(a), size(b), cong(size, nat_eq_true(a, b, same)))


def sized_yes(sized: Bool, more: Answer, yes: Eq[sized, True]) -> right(Yes() if sized and True else more, True):
    match yes:
        case Refl():
            return Refl()


def two_texts(
    placed: Bool, sized: Bool, same: Bool, more: Answer, whole: Bool, long: Fn[Eq[same, True], Eq[sized, True]], later: right(more, whole)
) -> right(Yes() if placed and same else Yes() if sized and same else more, True if (True if placed and same else same) else whole):
    """The lengths are compared before the texts, and equal texts have equal lengths."""
    if same:
        if placed:
            return Refl()
        return sized_yes(sized, more, long(Refl()))
    if placed:
        if sized:
            return later
        return later
    if sized:
        return later
    return later


def same_as_scan(items: list[Item], item: Item, size: Fn[Nat, Nat]) -> right(plain(items, item, size), scan(items, item)):
    match items:
        case []:
            return Refl()
        case [other, *rest]:
            match other:
                case Text(other_place, other_text):
                    match item:
                        case Text(item_place, item_text):
                            return two_texts(
                                other_place == item_place, size(other_text) == size(item_text), other_text == item_text, plain(rest, item, size),
                                scan(rest, item), lambda same: same_size(other_text, item_text, size, same), same_as_scan(rest, item, size),
                            )
                        case Small(_):
                            return same_as_scan(rest, item, size)
                        case _:
                            return Tt()
                case Small(other_number):
                    match item:
                        case Text(_, _):
                            return same_as_scan(rest, item, size)
                        case Small(item_number):
                            if other_number == item_number:
                                return Refl()
                            return same_as_scan(rest, item, size)
                        case _:
                            return Tt()
                case Nothing():
                    match item:
                        case Text(_, _):
                            return same_as_scan(rest, item, size)
                        case Small(_):
                            return same_as_scan(rest, item, size)
                        case _:
                            return Tt()
                case Rest(_, _):
                    match item:
                        case Text(_, _):
                            return Tt()
                        case Small(_):
                            return Tt()
                        case _:
                            return Tt()
