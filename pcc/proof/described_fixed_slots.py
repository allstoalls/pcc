"""Proof of the fixed descriptor visitor trace and no scalar edge in that trace."""
from __future__ import annotations
from pcc.proof.memory import At, Field, Slot
from pcc.proof.arithmetic import both, nat_eq_refl
from pcc.proof.prelude import Cons, Eq, List, Nil, Refl, cong, decided
from pcc.proof.runtime import Bool, Fn, Nat, Pi, nonneg, rewrite, linear
from pcc.proof.described_fixed_slots_source import fixed_visit


def ordinals(total: Nat, cursor: Nat, budget: Nat) -> List[Nat]:
    match budget:
        case 0:
            return Nil()
        case _:
            return Cons(cursor, ordinals(total, cursor + 1, budget - 1)) if cursor < total else Nil()


def mapped_slots(read: Fn[Nat, Nat], owner: Nat, items: List[Nat]) -> List[Slot]:
    match items:
        case Nil():
            return Nil()
        case Cons(i, rest):
            return Cons(Field(At(owner, read(40 + i * 8)), nonneg(1)), mapped_slots(read, owner, rest))


def exact_trace(read: Fn[Nat, Nat], owner: Nat, total: Nat, cursor: Nat, budget: Nat) -> Eq[fixed_visit(read, owner, total, cursor, budget), mapped_slots(read, owner, ordinals(total, cursor, budget))]:
    match budget:
        case 0:
            return Refl()
        case _:
            return decided(cursor < total,
                lambda yes: rewrite(yes, cong(lambda rest: Cons(Field(At(owner, read(40 + cursor * 8)), nonneg(1)), rest), exact_trace(read, owner, total, cursor + 1, budget - 1))),
                lambda no: rewrite(no, Refl()))


def bounded_ordinals(items: List[Nat], first: Nat, total: Nat) -> Bool:
    match items:
        case Nil():
            return True
        case Cons(i, rest):
            return first <= i and (i < total and bounded_ordinals(rest, first, total))


def ordinals_in_range(total: Nat, cursor: Nat, budget: Nat, first: Nat, before: Eq[first <= cursor, True]) -> Eq[bounded_ordinals(ordinals(total, cursor, budget), first, total), True]:
    match budget:
        case 0:
            return Refl()
        case _:
            return decided(cursor < total,
                lambda inside: rewrite(inside, both(before, both(inside, ordinals_in_range(total, cursor + 1, budget - 1, first, linear(before))))),
                lambda outside: rewrite(outside, Refl()))


def only_owned_slots(owner: Nat, allowed: Fn[Nat, Bool], visits: List[Slot]) -> Bool:
    match visits:
        case Nil():
            return True
        case Cons(Field(At(base, offset), role), rest):
            return base == owner and (role == nonneg(1) and (allowed(offset) and only_owned_slots(owner, allowed, rest)))
        case Cons(_, _):
            return False


def no_scalar_edges(read: Fn[Nat, Nat], owner: Nat, total: Nat, cursor: Nat, budget: Nat, allowed: Fn[Nat, Bool],
                    descriptor: Pi[Nat, lambda i: Fn[Eq[i < total, True], Eq[allowed(read(40 + i * 8)), True]]]) -> Eq[only_owned_slots(owner, allowed, fixed_visit(read, owner, total, cursor, budget)), True]:
    match budget:
        case 0:
            return Refl()
        case _:
            return decided(cursor < total,
                lambda inside: rewrite(inside, both(nat_eq_refl(owner), both(Refl(), both(descriptor(cursor)(inside), no_scalar_edges(read, owner, total, cursor + 1, budget - 1, allowed, descriptor))))),
                lambda outside: rewrite(outside, Refl()))


# Concrete payload maps from the unchanged Go 1.27.3 internal/abi RegArgs
# compiler type metadata. The shared described header is 32 bytes; the
# descriptor table begins at byte 40. The fixed trace proof is independent
# of whether the language's eventual representation uses this shape.


def amd64_offset_at(address: Nat) -> Nat:
    return address + 184


def amd64_owned_offsets(offset: Nat) -> Bool:
    return (
        offset == 224 or offset == 232 or offset == 240 or offset == 248 or
        offset == 256 or offset == 264 or offset == 272 or offset == 280 or
        offset == 288
    )


def amd64_actual_slots(owner: Nat) -> List[Slot]:
    return Cons(Field(At(owner, 224), nonneg(1)), Cons(Field(At(owner, 232), nonneg(1)), Cons(Field(At(owner, 240), nonneg(1)), Cons(Field(At(owner, 248), nonneg(1)), Cons(Field(At(owner, 256), nonneg(1)), Cons(Field(At(owner, 264), nonneg(1)), Cons(Field(At(owner, 272), nonneg(1)), Cons(Field(At(owner, 280), nonneg(1)), Cons(Field(At(owner, 288), nonneg(1)), Nil())))))))))


def amd64_exact_offsets(owner: Nat) -> Eq[fixed_visit(amd64_offset_at, owner, 9, 0, 9), amd64_actual_slots(owner)]:
    return Refl()


def amd64_no_scalar_edges(owner: Nat) -> Eq[only_owned_slots(owner, amd64_owned_offsets, fixed_visit(amd64_offset_at, owner, 9, 0, 9)), True]:
    return rewrite(nat_eq_refl(owner), Refl())


def arm64_offset_at(address: Nat) -> Nat:
    return address + 248


def arm64_owned_offsets(offset: Nat) -> Bool:
    return (
        offset == 288 or offset == 296 or offset == 304 or offset == 312 or
        offset == 320 or offset == 328 or offset == 336 or offset == 344 or
        offset == 352 or offset == 360 or offset == 368 or offset == 376 or
        offset == 384 or offset == 392 or offset == 400 or offset == 408
    )


def arm64_actual_slots(owner: Nat) -> List[Slot]:
    return Cons(Field(At(owner, 288), nonneg(1)), Cons(Field(At(owner, 296), nonneg(1)), Cons(Field(At(owner, 304), nonneg(1)), Cons(Field(At(owner, 312), nonneg(1)), Cons(Field(At(owner, 320), nonneg(1)), Cons(Field(At(owner, 328), nonneg(1)), Cons(Field(At(owner, 336), nonneg(1)), Cons(Field(At(owner, 344), nonneg(1)), Cons(Field(At(owner, 352), nonneg(1)), Cons(Field(At(owner, 360), nonneg(1)), Cons(Field(At(owner, 368), nonneg(1)), Cons(Field(At(owner, 376), nonneg(1)), Cons(Field(At(owner, 384), nonneg(1)), Cons(Field(At(owner, 392), nonneg(1)), Cons(Field(At(owner, 400), nonneg(1)), Cons(Field(At(owner, 408), nonneg(1)), Nil()))))))))))))))))


def arm64_exact_offsets(owner: Nat) -> Eq[fixed_visit(arm64_offset_at, owner, 16, 0, 16), arm64_actual_slots(owner)]:
    return Refl()


def arm64_no_scalar_edges(owner: Nat) -> Eq[only_owned_slots(owner, arm64_owned_offsets, fixed_visit(arm64_offset_at, owner, 16, 0, 16)), True]:
    return rewrite(nat_eq_refl(owner), Refl())
