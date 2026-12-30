"""One call clears a run of roots as one call for each of them does.

A function lets go of its names at its end: ``pcc_gc_clear_root`` for one word
of the frame after the other. ``pcc_gc_clear_roots`` gets the first word and
bits that name the others. ``same_steps``: the loop lets go of the same objects
in the same order and leaves the same words empty, though it does not call for a
word that is null or a number. ``same_words``: the bits that the compiler makes
of the distances between the words name exactly these, each once and in order.

``gaps`` counts the words that lie between a root and the next one, which are
not touched. That what a release runs cannot reach the words of this frame is a
premise, as it is for the calls one by one.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Eq, Refl, bor, cong, decided, trans
from pcc.proof.runtime import Bool, Data, Nat, linear, rewrite


class Step(Data):
    pass


@dataclass(frozen=True)
class LetGo(Step):
    """The reference of a frame to an object goes back."""

    word: Nat


def let_go(empty: Bool, number: Bool, word: Nat) -> list[Step]:
    """pcc_gc_clear_root: null and a number have no reference to give back."""
    if bor(empty, number):
        return []
    return [LetGo(word)]


def joined(first: list[Step], then: list[Step]) -> list[Step]:
    match first:
        case []:
            return then
        case [step, *rest]:
            return [step, *joined(rest, then)]


def asked_first(empty: Bool, number: Bool, word: Nat) -> list[Step]:
    """One round of the loop: it calls only for an object."""
    if empty:
        return []
    if number:
        return []
    return let_go(empty, number, word)


def same_step(empty: Bool, number: Bool, word: Nat) -> Eq[asked_first(empty, number, word), let_go(empty, number, word)]:
    return decided(empty,
        lambda null: rewrite(null, Refl()),
        lambda some: decided(number,
            lambda counted: rewrite(some, rewrite(counted, Refl())),
            lambda object: rewrite(some, rewrite(object, Refl()))))


class Word(Data):
    """A word of the frame: whether it is null, whether it is a number, and what it has."""


@dataclass(frozen=True)
class Has(Word):
    empty: Bool
    number: Bool
    word: Nat


def one_by_one(words: list[Word]) -> list[Step]:
    match words:
        case []:
            return []
        case [Has(empty, number, word), *rest]:
            return joined(let_go(empty, number, word), one_by_one(rest))


def in_the_loop(words: list[Word]) -> list[Step]:
    match words:
        case []:
            return []
        case [Has(empty, number, word), *rest]:
            return joined(asked_first(empty, number, word), in_the_loop(rest))


def same_steps(words: list[Word]) -> Eq[in_the_loop(words), one_by_one(words)]:
    match words:
        case []:
            return Refl()
        case [Has(empty, number, word), *rest]:
            return trans(
                cong(lambda first: joined(first, in_the_loop(rest)), same_step(empty, number, word)),
                cong(lambda then: joined(let_go(empty, number, word), then), same_steps(rest)))


def skipping(gap: Nat, then: list[Bool]) -> list[Bool]:
    match gap:
        case 0:
            return [True, *then]
        case _:
            return [False, *skipping(gap - 1, then)]


def bits_of(gaps: list[Nat]) -> list[Bool]:
    """The bits after that of the first root, the lowest first."""
    match gaps:
        case []:
            return []
        case [gap, *rest]:
            return skipping(gap, bits_of(rest))


def named(place: Nat, bits: list[Bool]) -> list[Nat]:
    """The words that the loop looks at, from the word ``place`` on."""
    match bits:
        case []:
            return []
        case [bit, *rest]:
            if bit:
                return [place, *named(place + 1, rest)]
            return named(place + 1, rest)


def places_of(place: Nat, gaps: list[Nat]) -> list[Nat]:
    """Where the roots lie, from the word ``place`` on."""
    match gaps:
        case []:
            return []
        case [gap, *rest]:
            return [place + gap, *places_of((place + gap) + 1, rest)]


def nearer(place: Nat, gap: Nat) -> Eq[(place + 1) + gap, (place + gap) + 1]:
    return linear()


def after_a_gap(gap: Nat, place: Nat, then: list[Bool]) -> Eq[
    named(place, skipping(gap, then)), [place + gap, *named((place + gap) + 1, then)]
]:
    match gap:
        case 0:
            return Refl()
        case _:
            return trans(
                after_a_gap(gap - 1, place + 1, then),
                cong(lambda at: [at, *named(at + 1, then)], nearer(place, gap - 1)))


def same_words(place: Nat, gaps: list[Nat]) -> Eq[named(place, bits_of(gaps)), places_of(place, gaps)]:
    match gaps:
        case []:
            return Refl()
        case [gap, *rest]:
            return trans(
                after_a_gap(gap, place, bits_of(rest)),
                cong(lambda then: [place + gap, *then], same_words((place + gap) + 1, rest)))
