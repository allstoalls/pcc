"""A dict that finds a key at the first place of its probe order answers as the whole probe.

``_dict_probe_fast0`` looks at the first place by itself and leaves the rest to
``_dict_probe_rounds``, which starts there again. ``same_answer``: whatever the
table, the entry and the key are, the two give the same: the same entry, and
the same word on where the key could be put. ``dict_first_source.py`` has both
as the runtime has them.

The proof asks the questions in the order in which the first look does. Where
it stops short of an answer, it goes to the rounds and there is nothing to show.

``in_an_end``: the two words of four bytes with which ``pcc_memcmp`` compares a
text of 4 to 7 bytes hold every byte of it.
"""
from __future__ import annotations

from pcc.proof.collector_refinement import look
from pcc.proof.dict_first_source import (
    Entry, Found, Kind, Name, Nowhere, Number, Other, Text, Where, key_is_there, probe, rounds, short_texts_are_two_words,
)
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Or, Refl
from pcc.proof.runtime import Bool, Int, Nat, Type, linear, negsuc, nonneg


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


def same_answer(
    room: Bool, indices: Bool, entries: Bool, ix: Int, used: Bool, hashed: Bool,
    kind: Kind, same: Bool, filled: Bool, tagged: Bool, text: Bool, long: Bool, empty: Bool, bytes: Bool,
    alike: Bool, unsure: Bool,
) -> Eq[
    probe(room, indices, entries, ix, used, hashed, kind, same, filled, tagged, text, long, empty, bytes, alike, unsure),
    rounds(room, indices, entries, ix, used, hashed, kind, same, filled, tagged, text, long, empty, bytes, alike, unsure),
]:
    if room:
        if indices:
            if entries:
                match ix:
                    case nonneg(_):
                        if used:
                            if hashed:
                                return of_a_key(kind, same, filled, tagged, text, long, empty, bytes, alike, unsure)
                            return Refl()
                        return Refl()
                    case negsuc(_):
                        return Refl()
            return Refl()
        return Refl()
    return Refl()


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
