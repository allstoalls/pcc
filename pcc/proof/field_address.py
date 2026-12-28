"""The address of a field is not null, whatever the pointer.

The one collector reads a slot through a test for null, and the optimizer
answers the test for an address that lies a constant number of bytes behind a
pointer (``instsimplify.py``). ``not_null``: such an address, computed on the
machine's 64 bits, is not 0. The pointer may be null itself. The premise is
that no pointer points into the last 4 GB of the address space, which belong
to the kernel on each target.

``field_address_source.py`` has the offsets that the optimizer takes. A stack
slot lies in the frame, which is never at 0.
"""
from __future__ import annotations

from pcc.proof.address_sum_source import word
from pcc.proof.arithmetic import band_left, band_right
from pcc.proof.field_address_source import of_a_field
from pcc.proof.numbers import division_unique
from pcc.proof.prelude import Both, Eq, Refl
from pcc.proof.runtime import Nat, linear


def not_null(pointer: Nat, offset: Nat, field: Eq[of_a_field(offset), True], low: Eq[pointer + 4294967296 <= 18446744073709551616, True]) -> Eq[
        0 < word(pointer + offset), True]:
    positive: Eq[0 < offset, True] = band_left(0 < offset, offset < 4294967296, field)
    near: Eq[offset < 4294967296, True] = band_right(0 < offset, offset < 4294967296, field)
    whole: Eq[pointer + offset < 18446744073709551616, True] = linear(near, low)
    match division_unique(pointer + offset, 18446744073709551616, 0, pointer + offset, linear(), whole, Refl()):
        case Both(_, kept):
            return linear(kept, positive)
