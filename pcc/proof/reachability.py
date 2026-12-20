"""A checked safety condition for a sequence of GC slot visits.

Visits are in the current stopped-world view. Each finite index denotes a
validated candidate. The trace records whether a slot carries a strong edge.
A path witness selects visits in dependency order, allowing unrelated work,
cycles and duplicate reports. No assertion about the order of the native
worklist or the completeness of its slot visitor is built into the checker.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Data, Nat
from pcc.proof.vectors import Fin, FSucc, FZero, VCons, Vec, lookup, read_after_update, update


class Trace[n: Nat](Data):
    """An ordered record of candidate-to-candidate visits, newest last."""


@dataclass(frozen=True)
class Begin[n: Nat](Trace[n]):
    pass


@dataclass(frozen=True)
class Visit[n: Nat](Trace[n]):
    previous: Trace[n]
    source: Fin[n]
    target: Fin[n]
    strong: Bool


def publish[n: Nat](marks: Vec[Bool, n], target: Fin[n], live: Bool) -> Vec[Bool, n]:
    return update(marks, target, True) if live else marks


def visit[n: Nat](
    marks: Vec[Bool, n], source: Fin[n], target: Fin[n], strong: Bool,
) -> Vec[Bool, n]:
    return publish(marks, target, strong and lookup(marks, source))


def weak_unchanged[n: Nat](
    marks: Vec[Bool, n], source: Fin[n], target: Fin[n],
) -> Eq[visit(marks, source, target, False), marks]:
    return Refl()


def replay[n: Nat](initial: Vec[Bool, n], trace: Trace[n]) -> Vec[Bool, n]:
    match trace:
        case Begin():
            return initial
        case Visit(previous, source, target, strong):
            return visit(replay(initial, previous), source, target, strong)


def preserve_update[n: Nat](
    marks: Vec[Bool, n], position: Fin[n], target: Fin[n],
    live: Eq[lookup(marks, position), True],
) -> Eq[lookup(update(marks, target, True), position), True]:
    match marks, position, target:
        case (VCons(_, _), FZero(), FZero()):
            return Refl()
        case (VCons(_, _), FZero(), FSucc(_)):
            return live
        case (VCons(_, _), FSucc(_), FZero()):
            return live
        case (VCons(_, tail), FSucc(i), FSucc(j)):
            return preserve_update(tail, i, j, live)


def preserve[n: Nat](
    marks: Vec[Bool, n], position: Fin[n], target: Fin[n], enabled: Bool,
    live: Eq[lookup(marks, position), True],
) -> Eq[lookup(publish(marks, target, enabled), position), True]:
    match enabled:
        case True:
            return preserve_update(marks, position, target, live)
        case False:
            return live


def publish_live[n: Nat](
    marks: Vec[Bool, n], target: Fin[n], bit: Bool, evidence: Eq[bit, True],
) -> Eq[lookup(publish(marks, target, bit), target), True]:
    match evidence:
        case Refl():
            return read_after_update(marks, target, True)


class Path[n: Nat, root: Fin[n], trace: Trace[n], position: Fin[n]](Data):
    """The trace contains a chain of strong edges from root to position."""


@dataclass(frozen=True)
class Here[n: Nat, root: Fin[n]](Path[n, root, Begin(), root]):
    pass


@dataclass(frozen=True)
class Follow[n: Nat, root: Fin[n], previous: Trace[n], source: Fin[n], target: Fin[n]](
    Path[n, root, Visit(previous, source, target, True), target]
):
    path: Path[n, root, previous, source]


@dataclass(frozen=True)
class Keep[n: Nat, root: Fin[n], previous: Trace[n], source: Fin[n], target: Fin[n],
           strong: Bool, position: Fin[n]](
    Path[n, root, Visit(previous, source, target, strong), position]
):
    path: Path[n, root, previous, position]


def keep_path[n: Nat](
    initial: Vec[Bool, n], root: Fin[n], trace: Trace[n], position: Fin[n],
    path: Path[n, root, trace, position], live: Eq[lookup(initial, root), True],
) -> Eq[lookup(replay(initial, trace), position), True]:
    match trace, path:
        case (Begin(), Here()):
            return live
        case (Visit(previous, source, target, _), Follow(prefix)):
            return publish_live(
                replay(initial, previous), target, lookup(replay(initial, previous), source),
                keep_path(initial, root, previous, source, prefix, live),
            )
        case (Visit(previous, source, target, strong), Keep(prefix)):
            return preserve(
                replay(initial, previous), position, target,
                strong and lookup(replay(initial, previous), source),
                keep_path(initial, root, previous, position, prefix, live),
            )


def keep_registered_path[n: Nat](
    marks: Vec[Bool, n], root: Fin[n], trace: Trace[n], position: Fin[n],
    path: Path[n, root, trace, position],
) -> Eq[lookup(replay(update(marks, root, True), trace), position), True]:
    return keep_path(
        update(marks, root, True), root, trace, position, path,
        read_after_update(marks, root, True),
    )
