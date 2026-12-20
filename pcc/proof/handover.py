"""A current seed protects its whole strong path after GC handover.

Discovery supplies a selection, never a count. The proof takes counts,
registered roots and visits from one stopped-world view of validated
identities. A finalizer or mutator can change the graph between views.
The path certificate must describe the new one.
"""
from __future__ import annotations

from pcc.proof.candidate_revalidation import counted, keep_external, keep_root, retain
from pcc.proof.prelude import Eq
from pcc.proof.reachability import Path, Trace, keep_path, publish, publish_live, replay
from pcc.proof.runtime import Bool, Nat, suc
from pcc.proof.vectors import Fin, Vec, lookup


def after_handover[n: Nat](
    marks: Vec[Bool, n], root: Fin[n], trace: Trace[n],
    selected: Bool, total: Nat, internal: Nat, held: Bool, rooted: Bool, finalized: Bool,
) -> Vec[Bool, n]:
    return replay(
        publish(marks, root, retain(selected, total, internal, held, rooted, finalized)),
        trace,
    )


def keep_seeded_path[n: Nat](
    marks: Vec[Bool, n], root: Fin[n], trace: Trace[n], position: Fin[n],
    path: Path[n, root, trace, position], seed: Bool, evidence: Eq[seed, True],
) -> Eq[lookup(replay(publish(marks, root, seed), trace), position), True]:
    return keep_path(
        publish(marks, root, seed), root, trace, position, path,
        publish_live(marks, root, seed, evidence),
    )


def keep_borrowed_path[n: Nat](
    marks: Vec[Bool, n], root: Fin[n], trace: Trace[n], position: Fin[n],
    path: Path[n, root, trace, position],
    selected: Bool, total: Nat, internal: Nat, held: Bool, finalized: Bool,
) -> Eq[lookup(after_handover(
    marks, root, trace, selected, total, internal, held, True, finalized,
), position), True]:
    """A borrowed root has no obligation to supply a counted reference."""
    return keep_seeded_path(
        marks, root, trace, position, path, retain(selected, total, internal, held, True, finalized),
        keep_root(selected, total, internal, held, finalized),
    )


def keep_owned_path[n: Nat](
    marks: Vec[Bool, n], root: Fin[n], trace: Trace[n], position: Fin[n],
    path: Path[n, root, trace, position],
    selected: Bool, more: Nat, internal: Nat, held: Bool, rooted: Bool, finalized: Bool,
) -> Eq[lookup(after_handover(
    marks, root, trace, selected, counted(suc(more), internal, held), internal, held, rooted, finalized,
), position), True]:
    """Count the external owner even when discovery saw an isolated cycle."""
    return keep_seeded_path(
        marks, root, trace, position, path,
        retain(selected, counted(suc(more), internal, held), internal, held, rooted, finalized),
        keep_external(more, internal, held, rooted, selected, finalized),
    )
