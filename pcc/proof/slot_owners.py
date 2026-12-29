"""Moving and copying an owner between two stack cells of one activation refuses nothing.

Compiled code keeps the owner of a temporary value in a stack cell and hands
it from one to another, or gives a second one a reference of its own. The
runtime's ``pcc_gc_root_move`` and ``pcc_gc_root_copy_local`` answer a status,
because they were made for collectors that move objects and for cells that
others may write: they refuse a destination that is not empty and a source
that is the destination. The compiler knows both for its own cells, and pcc has
one collector, which moves nothing and reads no cell while the thread runs.

``same_move``: with the destination empty, the runtime's answer is that of a
load and two stores, and never a refusal. ``move_keeps``: each object is then
in as many of the two cells as before. ``same_copy``: a counted reference and a
store are the runtime's copy. ``copy_keeps``: the references that an object has
beyond those in the two cells stay the same, so none is lost and none is added.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Data, Nat, linear


class Outcome(Data):
    pass


@dataclass(frozen=True)
class Cells(Outcome):
    """What an operation leaves: 0 is null in a cell, and a status is 0 or a refusal."""
    refused: Nat
    destination: Nat
    source: Nat


def runtime_move(destination: Nat, source: Nat) -> Outcome:
    """pcc_gc_root_move for two different cells."""
    if destination == 0:
        return Cells(0, source, 0)
    return Cells(4, destination, source)


def runtime_copy(destination: Nat, source: Nat) -> Outcome:
    """pcc_gc_root_copy_local for two different cells."""
    if destination == 0:
        return Cells(0, source, source)
    return Cells(4, destination, source)


def one(yes: Bool) -> Nat:
    if yes:
        return 1
    return 0


def held(object: Nat, cells: Outcome) -> Nat:
    """How many of the two cells hold a reference to the object."""
    match cells:
        case Cells(_, destination, source):
            return one(destination == object) + one(source == object)


def counted(object: Nat, references: Nat, value: Nat) -> Nat:
    """The count of ``object`` after py_incref(value)."""
    return references + one(value == object)


def same_move(destination: Nat, source: Nat, empty: Eq[destination, 0]) -> Eq[runtime_move(destination, source), Cells(0, source, 0)]:
    match empty:
        case Refl():
            return Refl()


def same_copy(destination: Nat, source: Nat, empty: Eq[destination, 0]) -> Eq[
    runtime_copy(destination, source), Cells(0, source, source)
]:
    match empty:
        case Refl():
            return Refl()


def move_keeps(object: Nat, source: Nat) -> Eq[held(object, Cells(0, source, 0)), held(object, Cells(0, 0, source))]:
    return linear()


def nothing(yes: Bool, no: Eq[yes, False]) -> Eq[one(yes), 0]:
    match no:
        case Refl():
            return Refl()


def copy_keeps(object: Nat, source: Nat, references: Nat, others: Nat, real: Eq[0 == object, False], before: Eq[
    references, others + held(object, Cells(0, 0, source))
]) -> Eq[counted(object, references, source), others + held(object, Cells(0, source, source))]:
    return linear(before, nothing(0 == object, real))
