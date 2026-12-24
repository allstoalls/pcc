"""How a dead instance is freed, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_frees``. Do not edit: change
``py_gc_backend.py`` or ``py_class_create.py`` and write it again.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data, Fn, Type


class Steps[S: Type](Data):
    """The questions and the steps of the runtime for one dead object."""


@dataclass(frozen=True)
class Parts[S: Type](Steps[S]):
    watched: Fn[S, Bool]
    """Some free watch was used since the program began."""
    plain: Fn[S, Bool]
    """The count is zero and nothing is recorded for the object."""
    noted: Fn[S, Bool]
    """This thread's last note was for the object."""
    record: Fn[S, S]
    """Leave the evidence that a free watch asks for."""
    untrack: Fn[S, S]
    retire: Fn[S, And[Bool, S]]
    """Turn the storage from live to free. The answer is False when it was not live."""
    unregister: Fn[S, And[Bool, S]]
    release: Fn[S, S]
    note_by_index: Fn[S, S]
    """The rest of ``pcc_gc_note_object_freeing``."""
    free_by_index: Fn[S, S]
    """The rest of ``pcc_gc_free_object_memory``."""


def then[S: Type, A: Type](s: S, rest: Fn[S, A]) -> A:
    return rest(s)


def tried[S: Type, A: Type](out: And[Bool, S], yes: Fn[S, A], no: Fn[S, A]) -> A:
    match out:
        case Both(done, s):
            return yes(s) if done else no(s)


def free_dead_instance[S: Type](r: Steps[S], s: S) -> And[Bool, S]:
    return (Both(False, s) if (r.watched(s)) else (Both(False, s) if (not r.plain(s)) else then(r.untrack(s), lambda s: (Both(False, s) if (r.watched(s)) else (Both(False, s) if (not r.plain(s)) else tried(r.retire(s), lambda s: then(r.release(s), lambda s: Both(True, s)), lambda s: Both(False, s)))))))


def note_object_freeing[S: Type](r: Steps[S], s: S) -> S:
    return (s if ((not r.watched(s)) and (r.plain(s))) else r.note_by_index(s))


def free_object_memory[S: Type](r: Steps[S], s: S) -> S:
    return (then(r.record(s) if ((r.watched(s)) and (not r.noted(s))) else s, lambda s: tried(r.retire(s), lambda s: then(r.release(s), lambda s: s), lambda s: tried(r.unregister(s), lambda s: then(r.release(s), lambda s: s), lambda s: s))) if (r.plain(s)) else r.free_by_index(s))


def end_of_dealloc[S: Type](r: Steps[S], s: S) -> S:
    return tried(free_dead_instance(r, s), lambda s: s, lambda s: then(note_object_freeing(r, s), lambda s: then(r.untrack(s), lambda s: then(free_object_memory(r, s), lambda s: s))))
