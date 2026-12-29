"""The address of a part of a stack cell, computed where it is used."""

from __future__ import annotations

from pcc.proof.session import Session

#: The theorem as it is to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.frame_part import same_place
from pcc.proof.prelude import And, Eq, monus
from pcc.proof.runtime import Bool, Nat


def part(
    frame: Nat, below: Nat, up: Nat, distance: Nat,
    cell: Eq[below + up, 18446744073709551616], inside: Eq[distance <= below, True],
) -> And[
    Eq[((frame + up) % 18446744073709551616 + distance) % 18446744073709551616,
       (frame + (up + distance)) % 18446744073709551616],
    Eq[monus(below, distance) + (up + distance), 18446744073709551616],
]:
    return same_place(frame, below, up, distance, cell, inside)
'''


def test_the_theorem_says_that_the_two_are_one_address():
    Session()._check_source("<claims>", "claims", CLAIMS)
