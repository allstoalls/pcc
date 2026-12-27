"""Which cycle victims can use the terminal header of an ordinary instance?

The source check binds marks to the header branch of _collect. Its inputs
are nonnegative header words, generation bit and counters in a stopped
world. The result is permission to set a bit after detaching the object.
It does not grant permission to free storage. dead_instance.py checks
that later decision against the ordinary note, untrack and free.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collector_refinement import differ
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Nat, impossible, linear, rewrite


def marks(finalized: Nat, weak_callbacks: Nat, tag: Nat, flags: Nat, young: Nat, del_count: Nat) -> Bool:
    return (
        finalized == 0 and weak_callbacks == 0
        and (tag == 11 or (tag >= 104 and tag < 65536 and tag != 200))
        and (flags == 0 or flags == young)
        and del_count == 0
    )


def quiet(
    finalized: Nat, callbacks: Nat, tag: Nat, flags: Nat, young: Nat, count: Nat,
    yes: Eq[marks(finalized, callbacks, tag, flags, young, count), True],
) -> And[Eq[finalized, 0], And[Eq[callbacks, 0], And[Eq[flags == 0 or flags == young, True], Eq[count, 0]]]]:
    match finalized, callbacks:
        case (0, 0):
            if tag == 11 or (tag >= 104 and tag < 65536 and tag != 200):
                if flags == 0 or flags == young:
                    return Both(Refl(), Both(Refl(), Both(Refl(), nat_eq_true(count, 0, yes))))
                return impossible(yes)
            return impossible(yes)
        case _:
            return impossible(yes)


def no_extension(tag: Nat, flags: Nat, young: Nat, count: Nat, high: Eq[65536 <= tag, True]) -> Eq[
    marks(0, 0, tag, flags, young, count), False
]:
    other = differ(tag, 11, lambda same: linear(high, same))
    after: Eq[104 <= tag, True] = linear(high)
    upper: Eq[tag < 65536, False] = linear(high)
    return rewrite(other, rewrite(after, rewrite(upper, Refl())))


def no_valuebox(flags: Nat, young: Nat, count: Nat) -> Eq[marks(0, 0, 200, flags, young, count), False]:
    return Refl()


def no_other_builtin(
    tag: Nat, flags: Nat, young: Nat, count: Nat, low: Eq[tag < 104, True], other: Eq[tag == 11, False],
) -> Eq[marks(0, 0, tag, flags, young, count), False]:
    before: Eq[104 <= tag, False] = linear(low)
    return rewrite(other, rewrite(before, Refl()))
