"""A lookup in an extension type bucket agrees with the entire register.

The list is newest first. The result holds for every bucket function,
including one that puts all addresses in one bucket. The register holds
immutable slots in an acquired snapshot. A key remains discoverable
after any number of newer registrations. Allocation, the native memory
ordering and the lifetime of the slots are separate obligations.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.cext_registry_source import chain, chunk_offset, link_offset, lookup, slot_offset
from pcc.proof.division import division, mod_less
from pcc.proof.lists import append
from pcc.proof.loops import known
from pcc.proof.numbers import division_unique
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, absurd, bor, decided, trans
from pcc.proof.runtime import Bool, Fn, Nat, linear, rewrite


def registered(entries: list[Nat], query: Nat) -> Bool:
    match entries:
        case []:
            return False
        case [key, *rest]:
            return bor(key == query, registered(rest, query))


def same_bucket(bucket: Fn[Nat, Nat], key: Nat, query: Nat, same: Eq[key == query, True]) -> Eq[
    bucket(key) == bucket(query), True
]:
    match nat_eq_true(key, query, same):
        case Refl():
            return nat_eq_refl(bucket(key))


def exact(entries: list[Nat], bucket: Fn[Nat, Nat], query: Nat) -> Eq[
    lookup(chain(entries, bucket, bucket(query)), query), registered(entries, query)
]:
    match entries:
        case []:
            return Refl()
        case [key, *rest]:
            return decided(key == query,
                lambda same: rewrite(same_bucket(bucket, key, query, same), rewrite(same, Refl())),
                lambda other: decided(bucket(key) == bucket(query),
                    lambda hit: rewrite(hit, rewrite(other, exact(rest, bucket, query))),
                    lambda miss: rewrite(miss, rewrite(other, exact(rest, bucket, query)))))


def registered_before(newer: list[Nat], older: list[Nat], query: Nat) -> Eq[
    registered(append(newer, [query, *older]), query), True
]:
    match newer:
        case []:
            return rewrite(nat_eq_refl(query), Refl())
        case [key, *rest]:
            return decided(key == query, lambda hit: rewrite(hit, Refl()),
                           lambda miss: rewrite(miss, registered_before(rest, older, query)))


def still_present(newer: list[Nat], older: list[Nat], bucket: Fn[Nat, Nat], query: Nat) -> Eq[
    lookup(chain(append(newer, [query, *older]), bucket, bucket(query)), query), True
]:
    return trans(exact(append(newer, [query, *older]), bucket, query),
                 registered_before(newer, older, query))


# Distinct successful allocations are assumed disjoint. Within a chunk
# these facts cover the entire eight-byte access, including the last slot.
def static_slot(index: Nat, small: Eq[index < 1024, True]) -> Eq[slot_offset(index), index * 8]:
    parts = division_unique(index, 1024, 0, index, linear(), small, Refl())
    return linear(parts.right)


def table_fits(index: Nat, valid: Eq[index < 262144, True]) -> Eq[chunk_offset(index) + 8 <= 2048, True]:
    match known(index // 1024 < 256):
        case Inl(fits):
            return linear(fits)
        case Inr(too_large):
            return absurd(linear(division(index, 1024, Refl()), valid, too_large))


def block_fits(index: Nat) -> And[
    Eq[slot_offset(index) + 8 <= 8192, True],
    Eq[link_offset(index) + 8 <= 16384, True],
]:
    small = mod_less(index, 1024, Refl())
    return Both(linear(small), linear(small))


def keys_before_links(i: Nat, j: Nat) -> Eq[slot_offset(i) + 8 <= link_offset(j), True]:
    return linear(block_fits(i).left)


def distinct_slots(i: Nat, j: Nat, before: Eq[i < j, True],
                   same: Eq[chunk_offset(i), chunk_offset(j)]) -> And[
    Eq[slot_offset(i) + 8 <= slot_offset(j), True],
    Eq[link_offset(i) + 8 <= link_offset(j), True],
]:
    first = division(i, 1024, Refl())
    second = division(j, 1024, Refl())
    ordered: Eq[slot_offset(i) + 8 <= slot_offset(j), True] = linear(first, second, same, before)
    return Both(ordered, linear(ordered))
