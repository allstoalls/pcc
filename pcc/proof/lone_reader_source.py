"""What a reader of a field counts, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_lone_reader``. Do not edit: change the
runtime and write it again. ``tag`` is an object's type tag. ``foreign`` says
that no extension registered it, ``untracked`` and ``unknown`` what the runtime
asks of a task object.
"""
from __future__ import annotations

from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Nat


def not_admitted(tag: Nat) -> Bool:
    return (not (((not (tag < 0)) and (tag < 29)) or (tag == 32) or ((not (tag < 100)) and (tag < 65536))))


def refused(tag: Nat, foreign: Bool) -> Bool:
    return ((tag < 0) or ((35 < tag) and (tag < 100)) or ((not (tag < 65536)) and foreign))


def unknown_task(tag: Nat, untracked: Bool, unknown: Bool) -> Bool:
    return (((tag == 29) or (tag == 30) or (tag == 31)) and untracked and unknown)


def alone(tag: Nat, immortal: Bool, freed: Bool, foreign: Bool, untracked: Bool, unknown: Bool) -> And[Bool, Bool]:
    """``pcc_gc_retain_alone`` behind its gate: whether it answers 1, and whether it counted."""
    return Both(False, False) if not_admitted(tag) else Both(True, False) if immortal else Both(False, False) if freed else Both(True, True)


def prepared(tag: Nat, immortal: Bool, freed: Bool, foreign: Bool, untracked: Bool, unknown: Bool) -> And[Bool, Bool]:
    """``_py_incref_prepare``. It answers nothing; the second is whether it counted."""
    return Both(False, False) if refused(tag, foreign) else Both(False, False) if unknown_task(tag, untracked, unknown) else Both(False, False) if immortal else Both(False, False) if freed else Both(False, True)
