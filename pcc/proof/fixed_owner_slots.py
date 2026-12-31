"""Address/role and cursor correspondence for fixed FUNC and FILE objects.

This is independent of the described-layout V1/V2 theorems. The required
layout is a live readable builtin of the exact extent; callbacks preserve the
layout. The statements identify which slots enumeration and final disposal
agree on, not when the collector admits or disposes the owner. In particular,
this proves neither callback nor thread safety, and file_retirement.py has the
end of a file.
"""
from __future__ import annotations
from pcc.proof.memory import At, Field, Slot
from pcc.proof.prelude import Cons, Eq, List, Nil, Refl, cong, cong2, decided
from pcc.proof.runtime import Fn, Int, Nat, Pi, nonneg, negsuc, rewrite
from pcc.proof.fixed_owner_slots_source import (
    examined, next_cursor, visits,
    func_fixed, func_offset, func_released, func_role, func_total, func_whole,
    file_fixed, file_offset, file_released, file_role, file_total, file_whole,
)


def ordinals(total: Nat, cursor: Nat, budget: Nat) -> List[Nat]:
    match budget:
        case 0:
            return Nil()
        case _:
            return Cons(cursor, ordinals(total, cursor + 1, budget - 1)) if cursor < total else Nil()


def mapped_slots(offset: Fn[Nat, Nat], owner: Nat, items: List[Nat]) -> List[Slot]:
    match items:
        case Nil():
            return Nil()
        case Cons(i, rest):
            return Cons(Field(At(owner, offset(i)), nonneg(1)), mapped_slots(offset, owner, rest))


def count(items: List[Nat]) -> Nat:
    match items:
        case Nil():
            return 0
        case Cons(_, rest):
            return count(rest) + 1


def expected_resume(total: Nat, cursor: Nat, items: List[Nat]) -> Int:
    after = cursor + count(items)
    return nonneg(after) if after < total else negsuc(0)


def exact_trace(offset: Fn[Nat, Nat], expected: Fn[Nat, Nat], owner: Nat, total: Nat, cursor: Nat, budget: Nat,
                same: Pi[Nat, lambda i: Eq[offset(i), expected(i)]]) -> Eq[
    visits(offset, 1, owner, total, cursor, budget), mapped_slots(expected, owner, ordinals(total, cursor, budget))
]:
    match budget:
        case 0:
            return Refl()
        case _:
            return decided(cursor < total,
                lambda yes: rewrite(yes, cong2(
                    lambda location: lambda tail: Cons(Field(At(owner, location), nonneg(1)), tail),
                    same(cursor), exact_trace(offset, expected, owner, total, cursor + 1, budget - 1, same))),
                lambda no: rewrite(no, Refl()))


def exact_examined(total: Nat, cursor: Nat, budget: Nat) -> Eq[
    examined(total, cursor, budget), count(ordinals(total, cursor, budget))
]:
    match budget:
        case 0:
            return Refl()
        case _:
            return decided(cursor < total,
                lambda yes: rewrite(yes, cong(lambda n: n + 1, exact_examined(total, cursor + 1, budget - 1))),
                lambda no: rewrite(no, Refl()))


def exact_resume(total: Nat, cursor: Nat, budget: Nat) -> Eq[
    next_cursor(total, cursor, budget), expected_resume(total, cursor, ordinals(total, cursor, budget))
]:
    return cong(lambda n: nonneg(cursor + n) if cursor + n < total else negsuc(0), exact_examined(total, cursor, budget))


# Independent ownership contract: a compiled function's 40 is raw static
# definition storage, not a managed edge. A file's new dictionary is owned,
# just like its lower-file slot. The source-extracted release list is distinct
# from both visitor branches. All offsets are byte addresses in the owner.

def func_expected_offset(cursor: Nat) -> Nat:
    return 24 if cursor == 0 else (32 if cursor == 1 else (64 if cursor == 2 else (80 if cursor == 3 else 88)))


def file_expected_offset(cursor: Nat) -> Nat:
    return 56 + cursor * 8


def func_expected_ownership() -> List[Nat]:
    return Cons(24, Cons(32, Cons(64, Cons(80, Cons(88, Nil())))))


def file_expected_ownership() -> List[Nat]:
    return Cons(56, Cons(64, Cons(72, Nil())))


def owned_fields(owner: Nat, offsets: List[Nat]) -> List[Slot]:
    match offsets:
        case Nil():
            return Nil()
        case Cons(offset, rest):
            return Cons(Field(At(owner, offset), nonneg(1)), owned_fields(owner, rest))


def func_release_contract() -> Eq[func_released(), func_expected_ownership()]:
    return Refl()


def file_release_contract() -> Eq[file_released(), file_expected_ownership()]:
    return Refl()


def func_fixed_contract(owner: Nat) -> Eq[func_fixed(owner), owned_fields(owner, func_released())]:
    return Refl()


def file_fixed_contract(owner: Nat) -> Eq[file_fixed(owner), owned_fields(owner, file_released())]:
    return Refl()


def func_whole_contract(owner: Nat) -> Eq[func_whole(owner), func_fixed(owner)]:
    return Refl()


def file_whole_contract(owner: Nat) -> Eq[file_whole(owner), file_fixed(owner)]:
    return Refl()


def func_offset_contract(cursor: Nat) -> Eq[func_offset(cursor), func_expected_offset(cursor)]:
    return Refl()


def file_offset_contract(cursor: Nat) -> Eq[file_offset(cursor), file_expected_offset(cursor)]:
    return Refl()


def func_slice_contract(owner: Nat, cursor: Nat, budget: Nat) -> Eq[
    visits(func_offset, func_role(), owner, func_total(), cursor, budget),
    mapped_slots(func_expected_offset, owner, ordinals(5, cursor, budget))
]:
    return exact_trace(func_offset, func_expected_offset, owner, 5, cursor, budget, func_offset_contract)


def file_slice_contract(owner: Nat, cursor: Nat, budget: Nat) -> Eq[
    visits(file_offset, file_role(), owner, file_total(), cursor, budget),
    mapped_slots(file_expected_offset, owner, ordinals(3, cursor, budget))
]:
    return exact_trace(file_offset, file_expected_offset, owner, 3, cursor, budget, file_offset_contract)


def func_progress(cursor: Nat, budget: Nat) -> Eq[examined(func_total(), cursor, budget), count(ordinals(5, cursor, budget))]:
    return exact_examined(5, cursor, budget)


def file_progress(cursor: Nat, budget: Nat) -> Eq[examined(file_total(), cursor, budget), count(ordinals(3, cursor, budget))]:
    return exact_examined(3, cursor, budget)


def func_resume(cursor: Nat, budget: Nat) -> Eq[next_cursor(func_total(), cursor, budget), expected_resume(5, cursor, ordinals(5, cursor, budget))]:
    return exact_resume(5, cursor, budget)


def file_resume(cursor: Nat, budget: Nat) -> Eq[next_cursor(file_total(), cursor, budget), expected_resume(3, cursor, ordinals(3, cursor, budget))]:
    return exact_resume(3, cursor, budget)
