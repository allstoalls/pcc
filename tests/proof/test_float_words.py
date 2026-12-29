"""What the x86-64 backend asks the flags and does with bits against the proof about them."""

from __future__ import annotations

from pcc.backend import self_backend_x86_mir_vector as vector
from pcc.proof import float_words as proof
from pcc.proof.session import Session

#: The theorems as they are to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.float_words import Outcome, Predicate, all_words, answer, as_asked, at, copied, count, down_and_up, holds, magnitude, one_word, same_size, sign, up_and_down, word_at, written
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Nat


def the_flags_answer_the_predicate(predicate: Predicate, how: Outcome) -> Eq[answer(predicate, how), holds(predicate, how)]:
    return as_asked(predicate, how)


def two_shifts_clear_the_sign(bits: list[Bool], top: Nat, place: Nat) -> Eq[up_and_down(bits, top, place), at(bits, place) if place + 1 <= top else False]:
    return magnitude(bits, top, place)


def two_shifts_keep_the_sign(bits: list[Bool], top: Nat, place: Nat, inside: Eq[place <= top, True]) -> Eq[down_and_up(bits, top, place), at(bits, place) if top <= place else False]:
    return sign(bits, top, place, inside)


def a_copy_is_the_record(source: list[Nat], dest: list[Nat], alike: Eq[same_size(source, dest), True]) -> Eq[copied(source, dest), source]:
    return all_words(source, dest, alike)


def one_store_changes_one_word(words: list[Nat], place: Nat, value: Nat, other: Nat, inside: Eq[place < count(words), True]) -> Eq[
        word_at(written(words, place, value), other), value if place == other else word_at(words, other)]:
    return one_word(words, place, value, other, inside)
'''


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_the_backend_asks_what_the_proof_says():
    outcomes = (proof.Less(), proof.Same(), proof.More(), proof.Neither())

    def read(condition, how):
        return proof.reads(getattr(proof, condition.capitalize())(), how)

    for name, (exchanged, condition) in vector.COMPARISONS.items():
        predicate = getattr(proof, name.capitalize())()
        for how in outcomes:
            assert proof.answer(predicate, how) == read(condition, proof.exchanged(how) if exchanged else how), name
    for name, (condition, parity, joined) in vector._WITH_PARITY.items():
        for how in outcomes:
            first, second = read(condition, how), read(parity, how)
            both = first and second if joined == "and" else first or second
            assert proof.answer(getattr(proof, name.capitalize())(), how) == both, name
    asked = {*vector.COMPARISONS, *vector._WITH_PARITY}
    assert asked == {name.lower() for name, kind in vars(proof).items()
                     if isinstance(kind, type) and issubclass(kind, proof.Predicate) and kind is not proof.Predicate}
