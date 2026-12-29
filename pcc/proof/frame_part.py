"""An address inside a stack cell is computed where it is used.

The IR names the address of a part of an alloca once and hands the value on:
``part = cell + distance``. The typed x86-64 route gives ``part`` no register
and writes ``[rbp - (below - distance)]`` in each instruction that uses it,
where ``cell`` is ``[rbp - below]`` (``_frame_part`` in
``self_backend_x86_mir.py``). ``same_place``: that is the address that the sum
has, for every frame pointer, also where a sum goes past 64 bits. A frame that
is packed again moves the whole cell, which changes ``below`` alone, so the
theorem covers it.

That ``distance`` lies inside the cell, and so is at most ``below``, is asked
in the pass; that the frame pointer keeps its value while the function runs is
the calling convention.
"""
from __future__ import annotations

from pcc.proof.address_sum import address, of_a_word
from pcc.proof.address_sum_source import word
from pcc.proof.arithmetic import monus_back
from pcc.proof.prelude import And, Both, Eq, cong, monus, trans
from pcc.proof.runtime import Bool, Nat, linear


def same_place(
    frame: Nat, below: Nat, up: Nat, distance: Nat,
    cell: Eq[below + up, 18446744073709551616], inside: Eq[distance <= below, True],
) -> And[
    Eq[word(word(frame + up) + distance), word(frame + (up + distance))],
    Eq[monus(below, distance) + (up + distance), 18446744073709551616],
]:
    """``frame - below`` is ``frame + up`` in words. The address of the part is
    ``frame - (below - distance)``."""
    small = word(frame + up)
    alone: Eq[small + distance, distance + small * 1 + 0] = linear()
    whole: Eq[distance + (frame + up) * 1 + 0, frame + (up + distance)] = linear()
    first: Eq[word(small + distance), address(distance, small, 1, 0)] = cong(lambda n: word(n), alone)
    last: Eq[address(distance, frame + up, 1, 0), word(frame + (up + distance))] = cong(lambda n: word(n), whole)
    return Both(
        trans(first, trans(of_a_word(distance, frame + up, 1, 0), last)),
        linear(cell, monus_back(below, distance, inside)),
    )
