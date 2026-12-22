"""Checked local safety rule for the cycle collector's stopped-world pass.

Discovery may supply an arbitrary selection. For a validated object identity,
the stopped view counts every incoming strong edge once and holds at most one
extra collector reference. Its counts fit the runtime word and do not change
during subtraction. The model marks roots directly. Reachability propagation
can only retain more objects.

This models the arithmetic in _recompute_subset, _recompute_reachability and
_recheck_batch.
Identity validation, synchronization, complete visitors and the handover
between views remain runtime obligations. The proofs apply again after a
finalizer, using the new counts.
"""
from __future__ import annotations

from pcc.proof.prelude import Eq, Refl, monus
from pcc.proof.runtime import Bool, Nat, suc


def counted(external: Nat, internal: Nat, held: Bool) -> Nat:
    return suc(external + internal) if held else external + internal


def subtract_edges(adjusted: Nat, internal: Nat) -> Nat:
    return monus(adjusted, internal)


def residual(total: Nat, internal: Nat, held: Bool) -> Nat:
    return subtract_edges(monus(total, 1) if held else total, internal)


def positive(n: Nat) -> Bool:
    match n:
        case 0:
            return False
        case _:
            return True


def retain(selected: Bool, total: Nat, internal: Nat, held: Bool, rooted: Bool, finalized: Bool) -> Bool:
    """Retain an unselected object or a direct seed for the current mark."""
    return rooted or (positive(residual(total, internal, held))
                      or (not selected or (total == 0 and not finalized)))


def cancel_internal(external: Nat, internal: Nat) -> Eq[
    subtract_edges(external + internal, internal), external
]:
    match internal:
        case 0:
            return Refl()
        case _:
            return cancel_internal(external, internal - 1)


def exact_residue(external: Nat, internal: Nat, held: Bool) -> Eq[
    residual(counted(external, internal, held), internal, held), external
]:
    match held:
        case True:
            return cancel_internal(external, internal)
        case False:
            return cancel_internal(external, internal)


def positive_keeps(n: Nat, more: Nat, tail: Bool, evidence: Eq[n, suc(more)]) -> Eq[positive(n) or tail, True]:
    match evidence:
        case Refl():
            return Refl()


def keep_external(
    more: Nat, internal: Nat, held: Bool, rooted: Bool, selected: Bool, finalized: Bool,
) -> Eq[retain(selected, counted(suc(more), internal, held), internal, held, rooted, finalized), True]:
    """One or more external references prevent reclamation for any selection."""
    match rooted:
        case True:
            return Refl()
        case False:
            return positive_keeps(
                residual(counted(suc(more), internal, held), internal, held), more,
                not selected or (counted(suc(more), internal, held) == 0 and not finalized),
                exact_residue(suc(more), internal, held),
            )


def keep_root(selected: Bool, total: Nat, internal: Nat, held: Bool, finalized: Bool) -> Eq[
    retain(selected, total, internal, held, True, finalized), True
]:
    """A registered borrowed root may have added no count at all."""
    return Refl()
