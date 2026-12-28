"""A dict that finds a key at the first two places of its probe order answers as the whole probe.

``_dict_probe_fast0`` looks at the first place by itself, at the second if the
first has another key, and leaves the rest to ``_dict_probe_rounds``, which
starts there again. ``same_answer``: whatever the table, the two entries and the
key are, the two give the same: the same entry, and the same word on where the
key could be put. ``dict_first_source.py`` has both as the runtime has them.

The proof asks the questions in the order in which the first look does. Where
it stops short of an answer, it goes to the rounds and there is nothing to show.

``in_an_end``: the two words of four bytes with which ``pcc_memcmp`` compares a
text of 4 to 7 bytes hold every byte of it.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.collector_refinement import look
from pcc.proof.dict_first_source import (
    Entry, First, Found, Kind, Later, Missing, Name, Nowhere, Number, Other, Text, Where, key_is_there, other_key, probe, rounds, short_texts_are_two_words,
)
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Or, Refl, cong, subst, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Type, impossible, linear, negsuc, nonneg


def of_an_entry(
    kind: Kind, same: Bool, filled: Bool, tagged: Bool, text: Bool, long: Bool, empty: Bool, bytes: Bool, alike: Bool, unsure: Bool,
) -> And[Found, Where]:
    """The first round where the first place has a used entry with the hash of the key."""
    return rounds(True, True, True, nonneg(0), True, True, kind, same, filled, tagged, text, long, empty, bytes, alike, unsure)


def found_there(
    kind: Kind, same: Bool, filled: Bool, tagged: Bool, text: Bool, long: Bool, empty: Bool, bytes: Bool, alike: Bool, unsure: Bool,
) -> Type:
    """Where the first look finds the key, the first round does."""
    return Eq[
        Both(Entry(), Nowhere()) if key_is_there(kind, same, filled, tagged, text, long, empty, bytes)
        else of_an_entry(kind, same, filled, tagged, text, long, empty, bytes, alike, unsure),
        of_an_entry(kind, same, filled, tagged, text, long, empty, bytes, alike, unsure),
    ]


def of_texts(long: Bool, empty: Bool, bytes: Bool, alike: Bool, unsure: Bool) -> found_there(
    Text(), False, True, False, True, long, empty, bytes, alike, unsure
):
    if long:
        if empty:
            return Refl()
        if bytes:
            return Refl()
        return Refl()
    return Refl()


def of_bytes(same: Bool, long: Bool, empty: Bool, bytes: Bool, alike: Bool, unsure: Bool) -> found_there(
    Name(), same, True, False, True, long, empty, bytes, alike, unsure
):
    if long:
        if empty:
            return Refl()
        if bytes:
            return Refl()
        return Refl()
    return Refl()


def of_a_key(
    kind: Kind, same: Bool, filled: Bool, tagged: Bool, text: Bool, long: Bool, empty: Bool, bytes: Bool, alike: Bool, unsure: Bool,
) -> found_there(kind, same, filled, tagged, text, long, empty, bytes, alike, unsure):
    match kind:
        case Number():
            if same:
                if filled:
                    return Refl()
                return Refl()
            return Refl()
        case Text():
            if same:
                if filled:
                    return Refl()
                return Refl()
            if filled:
                if tagged:
                    return Refl()
                if text:
                    return of_texts(long, empty, bytes, alike, unsure)
                return Refl()
            return Refl()
        case Name():
            if filled:
                if tagged:
                    return Refl()
                if text:
                    return of_bytes(same, long, empty, bytes, alike, unsure)
                return Refl()
            return Refl()
        case Other():
            if same:
                if filled:
                    return Refl()
                return Refl()
            return Refl()


class Place(Data):
    """A place of the probe order."""


@dataclass(frozen=True)
class At(Place):
    """What the index has there, and what the key is to that entry."""

    ix: Int
    used: Bool
    hashed: Bool
    same: Bool
    filled: Bool
    tagged: Bool
    text: Bool
    long: Bool
    empty: Bool
    bytes: Bool
    alike: Bool
    unsure: Bool


def round_at(room: Bool, indices: Bool, entries: Bool, kind: Kind, place: Place) -> And[Found, Where]:
    match place:
        case At(ix, used, hashed, same, filled, tagged, text, long, empty, bytes, alike, unsure):
            return rounds(room, indices, entries, ix, used, hashed, kind, same, filled, tagged, text, long, empty, bytes, alike, unsure)


def look_at(
    room: Bool, indices: Bool, entries: Bool, kind: Kind, place: Place, second: Bool, again: And[Bool, And[Found, Where]],
) -> And[Bool, And[Found, Where]]:
    match place:
        case At(ix, used, hashed, same, filled, tagged, text, long, empty, bytes, alike, unsure):
            return probe(
                room, indices, entries, ix, used, hashed, kind, same, filled, tagged, text, long, empty, bytes, alike, unsure, second, again,
            )


def goes_on(place: Place) -> Bool:
    match place:
        case At(ix, used, hashed, _, _, _, _, _, _, _, _, _):
            return other_key(ix, used, hashed)


def then(answer: And[Found, Where], later: And[Bool, And[Found, Where]]) -> And[Bool, And[Found, Where]]:
    """The answer of the first round, or ``later`` where that goes on to the next. ``True`` marks the second place."""
    match answer:
        case Both(found, where):
            match found:
                case Later():
                    return later
                case _:
                    return Both(False, answer)


def whole(room: Bool, indices: Bool, entries: Bool, kind: Kind, first: Place, second: Place) -> And[Bool, And[Found, Where]]:
    """``_dict_probe_rounds``, up to its second round."""
    return then(round_at(room, indices, entries, kind, first), Both(True, round_at(room, indices, entries, kind, second)))


def looked(room: Bool, indices: Bool, entries: Bool, kind: Kind, first: Place, second: Place) -> And[Bool, And[Found, Where]]:
    """``_dict_probe_fast0``."""
    return (
        look_at(room, indices, entries, kind, second, True, whole(room, indices, entries, kind, first, second)) if goes_on(first)
        else look_at(room, indices, entries, kind, first, False, whole(room, indices, entries, kind, first, second))
    )


def told(
    there: Bool, second: Bool, answer: And[Found, Where], tell: Fn[And[Found, Where], And[Bool, And[Found, Where]]],
    entry: Eq[tell(Both(Entry(), Nowhere())), Both(second, Both(Entry(), Nowhere()))],
    found: Eq[Both(Entry(), Nowhere()) if there else answer, answer],
) -> Eq[Both(second, Both(Entry(), Nowhere())) if there else tell(answer), tell(answer)]:
    if there:
        return trans(sym(entry), cong(tell, found))
    return Refl()


def one_look(
    room: Bool, indices: Bool, entries: Bool, kind: Kind, place: Place, second: Bool,
    tell: Fn[And[Found, Where], And[Bool, And[Found, Where]]],
    entry: Eq[tell(Both(Entry(), Nowhere())), Both(second, Both(Entry(), Nowhere()))],
    free: Eq[tell(Both(Missing(), First())), Both(second, Both(Missing(), First()))],
) -> Eq[
    look_at(room, indices, entries, kind, place, second, tell(round_at(room, indices, entries, kind, place))),
    tell(round_at(room, indices, entries, kind, place)),
]:
    """The look at a place answers as the round there."""
    match place:
        case At(ix, used, hashed, same, filled, tagged, text, long, empty, bytes, alike, unsure):
            if room:
                if indices:
                    if entries:
                        match ix:
                            case nonneg(_):
                                if used:
                                    if hashed:
                                        return told(
                                            key_is_there(kind, same, filled, tagged, text, long, empty, bytes), second,
                                            of_an_entry(kind, same, filled, tagged, text, long, empty, bytes, alike, unsure), tell, entry,
                                            of_a_key(kind, same, filled, tagged, text, long, empty, bytes, alike, unsure),
                                        )
                                    return Refl()
                                return Refl()
                            case negsuc(_):
                                match ~ix:
                                    case 0:
                                        return sym(free)
                                    case _:
                                        return Refl()
                    return Refl()
                return Refl()
            return Refl()


def either(
    first: Bool, one: And[Bool, And[Found, Where]], other: And[Bool, And[Found, Where]], answer: And[Bool, And[Found, Where]],
    of_one: Eq[one, answer], of_other: Eq[other, answer],
) -> Eq[one if first else other, answer]:
    if first:
        return of_one
    return of_other


def no_tables(
    room: Bool, indices: Bool, entries: Bool, kind: Kind, place: Place, second: Bool, again: And[Bool, And[Found, Where]],
    none: Eq[room and indices and entries, False],
) -> Eq[look_at(room, indices, entries, kind, place, second, again), again]:
    """Without its tables the look leaves all to the rounds."""
    match place:
        case At(_, _, _, _, _, _, _, _, _, _, _, _):
            if room:
                if indices:
                    if entries:
                        return impossible(none)
                    return Refl()
                return Refl()
            return Refl()


def next_place(kind: Kind, first: Place, goes: Eq[goes_on(first), True]) -> Eq[round_at(True, True, True, kind, first), Both(Later(), Nowhere())]:
    """Where the look goes on to the second place, the first round goes on to the next, and saw no tombstone."""
    match first:
        case At(ix, used, hashed, same, filled, tagged, text, long, empty, bytes, alike, unsure):
            match ix:
                case nonneg(_):
                    if used:
                        if hashed:
                            return impossible(goes)
                        if filled:
                            return Refl()
                        return Refl()
                    return impossible(goes)
                case negsuc(_):
                    return impossible(goes)


def with_tables(kind: Kind, first: Place, second: Place) -> Eq[
    looked(True, True, True, kind, first, second), whole(True, True, True, kind, first, second)
]:
    later = Both(True, round_at(True, True, True, kind, second))
    answer = whole(True, True, True, kind, first, second)
    match look(goes_on(first)):
        case Inl(goes):
            return subst(
                lambda goes: Eq[
                    look_at(True, True, True, kind, second, True, answer) if goes else look_at(True, True, True, kind, first, False, answer),
                    answer,
                ],
                sym(goes),
                subst(
                    lambda r: Eq[look_at(True, True, True, kind, second, True, then(r, later)), then(r, later)],
                    sym(next_place(kind, first, goes)),
                    one_look(True, True, True, kind, second, True, lambda r: Both(True, r), Refl(), Refl()),
                ),
            )
        case Inr(stays):
            return subst(
                lambda goes: Eq[
                    look_at(True, True, True, kind, second, True, answer) if goes else look_at(True, True, True, kind, first, False, answer),
                    answer,
                ],
                sym(stays),
                one_look(True, True, True, kind, first, False, lambda r: then(r, later), Refl(), Refl()),
            )


def same_answer(room: Bool, indices: Bool, entries: Bool, kind: Kind, first: Place, second: Place) -> Eq[
    looked(room, indices, entries, kind, first, second), whole(room, indices, entries, kind, first, second)
]:
    """Both find the key at the same place, or say of the same place that it is free."""
    match look(room and indices and entries):
        case Inl(all):
            if room:
                if indices:
                    if entries:
                        return with_tables(kind, first, second)
                    return impossible(all)
                return impossible(all)
            return impossible(all)
        case Inr(none):
            answer = whole(room, indices, entries, kind, first, second)
            return either(
                goes_on(first), look_at(room, indices, entries, kind, second, True, answer),
                look_at(room, indices, entries, kind, first, False, answer), answer,
                no_tables(room, indices, entries, kind, second, True, answer, none),
                no_tables(room, indices, entries, kind, first, False, answer, none),
            )


# -- the bytes of a short text ---------------------------------------------------

def as_modelled() -> Eq[short_texts_are_two_words(), True]:
    return Refl()


def in_an_end(size: Nat, i: Nat, inside: Eq[i < size, True], short: Eq[size < 8, True]) -> Or[
    Eq[i < 4, True], And[Eq[size < i + 5, True], Eq[i < size, True]]
]:
    """Byte ``i`` is one of the first four, or of the last four: ``size - 4 <= i``."""
    match look(i < 4):
        case Inl(first):
            return Inl(first)
        case Inr(later):
            return Inr(Both(linear(later, short), inside))
