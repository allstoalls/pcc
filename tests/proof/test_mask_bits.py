"""The live sets of the x86-64 allocator against the proofs about them."""

from __future__ import annotations

import random

from pcc.backend import self_backend_x86_mir as planner
from pcc.proof import joined_ranges, mask_bits
from pcc.proof.session import Session

#: The theorems as they are to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.joined_ranges import first_tells, in_order, joined, some, told
from pcc.proof.mask_bits import bits, in_words, in_words_as_at_once, needs_no_bit
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Nat


def words_list_the_bits(steps: Nat, word: Nat, mask: list[Bool], base: Nat) -> Eq[in_words(steps, word, mask, base), bits(mask, base)]:
    return in_words_as_at_once(steps, word, mask, base)


def one_range_answers_for_all(
    low: Nat, high: Nat, run: Eq[low < high, True], begin: Nat, end: Nat, some_bytes: Eq[begin <= end, True], ranges: list[tuple[Nat, Nat]],
    order: Eq[in_order(begin, ranges), True],
) -> Eq[told(low, high, joined(begin, end, ranges)), some(low, high, [(begin, end), *ranges])]:
    return first_tells(low, high, run, begin, end, some_bytes, ranges, order)


def a_local_value_needs_no_bit(live: Bool, defined: Bool, crossing: Bool, used: Eq[live and not crossing, False]) -> Eq[
    live and not (defined and crossing), live and not defined
]:
    return needs_no_bit(live, defined, crossing, used)
'''


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_the_numbers_of_a_mask_are_the_proved_ones():
    rng = random.Random(5)
    for width in (0, 1, 59, 60, 61, 120, 121, 300):
        for share in (0.01, 0.5, 1):
            digits = [rng.random() < share for _ in range(width)]
            mask = sum(1 << number for number, digit in enumerate(digits) if digit)
            word = planner._BITS_AT_ONCE
            assert (
                list(planner._bits(mask)) == mask_bits.bits(digits, 0)
                == mask_bits.in_words(width // word + 1, word, digits, 0)
            )


def test_the_joined_ranges_are_the_proved_ones():
    rng = random.Random(6)
    for _ in range(200):
        ranges = sorted((begin, begin + rng.randrange(9)) for begin in rng.choices(range(40), k=rng.randrange(1, 7)))
        starts, ends = planner._join_ranges(rng.sample(ranges, len(ranges)))
        joined = joined_ranges.joined(*ranges[0], ranges[1:])
        assert list(zip(starts, ends)) == joined
        for low in range(48):
            for high in (low + 1, low + 8):
                assert planner._overlaps(low, high, starts, ends) == joined_ranges.told(low, high, joined)
