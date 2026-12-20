"""Revalidate a root bitmap after the owning thread publishes a new root.

Each position identifies an object in a validated stopped-world view. Its
bit records whether a live root names that object. Registration precedes the
snapshot and the slot has not been retired. Memory ordering, the identity
map and the completeness of the root walk are outside this model.
"""
from __future__ import annotations

from pcc.proof.candidate_revalidation import keep_root, retain
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Nat
from pcc.proof.vectors import Fin, Vec, lookup, read_after_update, update


def current_root(
    selected: Bool, total: Nat, internal: Nat, held: Bool, finalized: Bool,
    current: Bool, published: Eq[current, True],
) -> Eq[retain(selected, total, internal, held, current, finalized), True]:
    match published:
        case Refl():
            return keep_root(selected, total, internal, held, finalized)


def keep_published[n: Nat](
    roots: Vec[Bool, n], slot: Fin[n], selected: Bool, total: Nat,
    internal: Nat, held: Bool, finalized: Bool,
) -> Eq[retain(selected, total, internal, held, lookup(update(roots, slot, True), slot), finalized), True]:
    return current_root(
        selected, total, internal, held, finalized,
        lookup(update(roots, slot, True), slot), read_after_update(roots, slot, True),
    )
