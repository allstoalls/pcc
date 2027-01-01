"""What a store into a slot that owns its object does in a process with one thread, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_lone_store``. Do not edit: change the
runtime and write it again. The process has one thread and GC0 with plain
settings, the log is off and the slot is not NULL. A function answers whether
the store was made there, with the list of what was done. The questions of a
slot:

``same``: it has the value already; ``header``: the value is neither NULL nor an
immediate; ``ordinary``: its type is one that is counted here; ``lasting``: it is
immortal; ``dead``: its count is negative; ``owned``: the caller says that
the slot owns what it had; ``old_header``, ``old_ordinary`` and
``old_lasting``: the same of what the slot had; ``others``: that has more than
one reference.

Those of a field: ``header``: the owner is neither NULL nor an immediate;
``plain``, ``of_a_class``, ``foreign``: its type is that of an instance, one of the
types of classes, one of a C extension; ``negative`` and ``declared``: the number
of the field is below 0, is one of the class; ``unlike``: the class has another
address there than the method that names a field; ``elsewhere``: it has another
field there, which only such an address can be; ``hooks``: some class has a hook or
a descriptor; ``asked``: this one may; ``moved``: a dict has the fields.

Those of a name: ``found``: the record of the class and the name counts;
``field``: it says that the name is a field; ``described``: that the class has a
data descriptor there; ``noted``: it has the mark of ``note``; ``hook``: the
class may have ``__setattr__``; ``hooked``: that decided;
``stream``: ``sys`` has a stream of that name; ``builtin``: the owner is a slice, a
range or another builtin object; ``exception``: a member of an exception.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Event(Data):
    pass


@dataclass(frozen=True)
class Up(Event):
    """The count of the value is one more."""


@dataclass(frozen=True)
class Store(Event):
    """The slot has the value."""


@dataclass(frozen=True)
class Down(Event):
    """The count of the old one is one less."""


@dataclass(frozen=True)
class Retain(Event):
    """``py_incref`` looks at the value."""


@dataclass(frozen=True)
class Release(Event):
    """``py_decref`` lets go of the old one, after its questions for a count that stays above zero."""


@dataclass(frozen=True)
class Put(Event):
    """The value goes to the slot of the field, as ``pcc_gc_store_field_ptr`` puts it there."""


@dataclass(frozen=True)
class Note(Event):
    """``note`` looks at the record."""


@dataclass(frozen=True)
class Mark(Event):
    """The record says that a store of the name goes to the field."""


@dataclass(frozen=True)
class Other(Event):
    """Something else decides."""


def store_root_alone(same: Bool, header: Bool, ordinary: Bool, lasting: Bool, dead: Bool, old_header: Bool, old_ordinary: Bool, old_lasting: Bool, others: Bool) -> And[Bool, list[Event]]:
    """``pcc_gc_store_root`` up to where the long way begins."""
    return (
        Both(True, []) if same
        else (
            (
                (
                    Both(True, append([Store()], (([] if old_lasting else [Down()] if others else [Release()]) if old_ordinary else [Release()]) if old_header else [])) if lasting
                    else (
                        Both(False, []) if dead
                        else Both(True, append([Up(), Store()], (([] if old_lasting else [Down()] if others else [Release()]) if old_ordinary else [Release()]) if old_header else []))
                    )
                ) if ordinary
                else Both(False, [])
            ) if header
            else Both(True, append([Store()], (([] if old_lasting else [Down()] if others else [Release()]) if old_ordinary else [Release()]) if old_header else []))
        )
    )


def clear_root(old_header: Bool, old_ordinary: Bool, old_lasting: Bool, others: Bool) -> And[Bool, list[Event]]:
    """``pcc_gc_clear_root``."""
    return Both(True, append([Store()], (([] if old_lasting else [Down()] if others else [Release()]) if old_ordinary else [Release()]) if old_header else []))


def clear_owned_root(owned: Bool, old_header: Bool, old_ordinary: Bool, old_lasting: Bool, others: Bool) -> And[Bool, list[Event]]:
    """``pcc_gc_clear_owned_root``."""
    return Both(True, append([Store()], (([] if old_lasting else [Down()] if others else [Release()]) if old_ordinary else [Release()]) if old_header else []) if owned else [])


def store_root(same: Bool, header: Bool, ordinary: Bool, lasting: Bool, dead: Bool, old_header: Bool, old_ordinary: Bool, old_lasting: Bool, others: Bool) -> And[Bool, list[Event]]:
    """``pcc_gc_store_root`` from there."""
    return (
        Both(True, []) if same
        else (
            (
                (
                    (
                        (
                            (
                                Both(True, [Store()]) if old_lasting
                                else Both(True, [Store(), Down()]) if others else Both(True, append([Store()], [Release()]))
                            ) if old_ordinary
                            else Both(True, append([Store()], [Release()]))
                        ) if old_header
                        else Both(True, [Store()])
                    ) if lasting
                    else (
                        (
                            (
                                (
                                    Both(True, append([Retain()], [Store()])) if old_lasting
                                    else (
                                        Both(True, append([Retain()], [Store(), Down()])) if others
                                        else Both(True, append([Retain()], append([Store()], [Release()])))
                                    )
                                ) if old_ordinary
                                else Both(True, append([Retain()], append([Store()], [Release()])))
                            ) if old_header
                            else Both(True, append([Retain()], [Store()]))
                        ) if dead
                        else (
                            (
                                (
                                    Both(True, [Up(), Store()]) if old_lasting
                                    else Both(True, [Up(), Store(), Down()]) if others else Both(True, append([Up(), Store()], [Release()]))
                                ) if old_ordinary
                                else Both(True, append([Up(), Store()], [Release()]))
                            ) if old_header
                            else Both(True, [Up(), Store()])
                        )
                    )
                ) if ordinary
                else (
                    (
                        (
                            Both(True, append([Retain()], [Store()])) if old_lasting
                            else (
                                Both(True, append([Retain()], [Store(), Down()])) if others
                                else Both(True, append([Retain()], append([Store()], [Release()])))
                            )
                        ) if old_ordinary
                        else Both(True, append([Retain()], append([Store()], [Release()])))
                    ) if old_header
                    else Both(True, append([Retain()], [Store()]))
                )
            ) if header
            else (
                (
                    (
                        Both(True, [Store()]) if old_lasting
                        else Both(True, [Store(), Down()]) if others else Both(True, append([Store()], [Release()]))
                    ) if old_ordinary
                    else Both(True, append([Store()], [Release()]))
                ) if old_header
                else Both(True, [Store()])
            )
        )
    )


def store_field_alone(header: Bool, ordinary: Bool, lasting: Bool, dead: Bool, old_header: Bool, old_ordinary: Bool, old_lasting: Bool, others: Bool) -> And[Bool, list[Event]]:
    """``pcc_gc_store_field_ptr`` up to where the long way begins."""
    return (
        (
            (
                Both(True, append([Store()], (([] if old_lasting else [Down()] if others else [Release()]) if old_ordinary else [Release()]) if old_header else [])) if lasting
                else (
                    Both(False, []) if dead
                    else Both(True, append([Up(), Store()], (([] if old_lasting else [Down()] if others else [Release()]) if old_ordinary else [Release()]) if old_header else []))
                )
            ) if ordinary
            else Both(False, [])
        ) if header
        else Both(True, append([Store()], (([] if old_lasting else [Down()] if others else [Release()]) if old_ordinary else [Release()]) if old_header else []))
    )


def store_field(header: Bool, ordinary: Bool, lasting: Bool, dead: Bool, old_header: Bool, old_ordinary: Bool, old_lasting: Bool, others: Bool) -> And[Bool, list[Event]]:
    """``pcc_gc_store_field_ptr`` from there."""
    return (
        (
            (
                (
                    (
                        (
                            Both(True, [Store()]) if old_lasting
                            else Both(True, [Store(), Down()]) if others else Both(True, append([Store()], [Release()]))
                        ) if old_ordinary
                        else Both(True, append([Store()], [Release()]))
                    ) if old_header
                    else Both(True, [Store()])
                ) if lasting
                else (
                    (
                        (
                            (
                                Both(True, append([Retain()], [Store()])) if old_lasting
                                else (
                                    Both(True, append([Retain()], [Store(), Down()])) if others
                                    else Both(True, append([Retain()], append([Store()], [Release()])))
                                )
                            ) if old_ordinary
                            else Both(True, append([Retain()], append([Store()], [Release()])))
                        ) if old_header
                        else Both(True, append([Retain()], [Store()]))
                    ) if dead
                    else (
                        (
                            (
                                Both(True, [Up(), Store()]) if old_lasting
                                else Both(True, [Up(), Store(), Down()]) if others else Both(True, append([Up(), Store()], [Release()]))
                            ) if old_ordinary
                            else Both(True, append([Up(), Store()], [Release()]))
                        ) if old_header
                        else Both(True, [Up(), Store()])
                    )
                )
            ) if ordinary
            else (
                (
                    (
                        Both(True, append([Retain()], [Store()])) if old_lasting
                        else (
                            Both(True, append([Retain()], [Store(), Down()])) if others
                            else Both(True, append([Retain()], append([Store()], [Release()])))
                        )
                    ) if old_ordinary
                    else Both(True, append([Retain()], append([Store()], [Release()])))
                ) if old_header
                else Both(True, append([Retain()], [Store()]))
            )
        ) if header
        else (
            (
                (
                    Both(True, [Store()]) if old_lasting
                    else Both(True, [Store(), Down()]) if others else Both(True, append([Store()], [Release()]))
                ) if old_ordinary
                else Both(True, append([Store()], [Release()]))
            ) if old_header
            else Both(True, [Store()])
        )
    )


def drop_alone(old_header: Bool, old_ordinary: Bool, old_lasting: Bool, others: Bool) -> And[Bool, list[Event]]:
    """``py_decref`` on its short way."""
    return Both(True, (([] if old_lasting else [Down()] if others else [Release()]) if old_ordinary else [Release()]) if old_header else [])


def drop(old_header: Bool, old_ordinary: Bool, old_lasting: Bool, others: Bool) -> And[Bool, list[Event]]:
    """``py_decref`` as if it had none."""
    return (
        (
            (Both(True, []) if old_lasting else Both(True, [Down()]) if others else Both(True, [Release()])) if old_ordinary
            else Both(True, [Release()])
        ) if old_header
        else Both(True, [])
    )


def count_alone(header: Bool, ordinary: Bool, lasting: Bool, dead: Bool) -> And[Bool, list[Event]]:
    """``py_incref`` on its short way."""
    return (
        ((Both(True, []) if lasting else Both(False, []) if dead else Both(True, [Up()])) if ordinary else Both(False, [])) if header
        else Both(True, [])
    )


def count(header: Bool, ordinary: Bool, lasting: Bool, dead: Bool) -> And[Bool, list[Event]]:
    """``py_incref`` as if it had none."""
    return (
        ((Both(True, []) if lasting else Both(True, [Retain()]) if dead else Both(True, [Up()])) if ordinary else Both(True, [Retain()])) if header
        else Both(True, [])
    )


def assign_alone(header: Bool, plain: Bool, of_a_class: Bool, foreign: Bool, negative: Bool, declared: Bool, unlike: Bool, hooks: Bool, asked: Bool, moved: Bool) -> And[Bool, list[Event]]:
    """``py_instance_assign_field_named`` up to where the ordinary way begins."""
    return (
        (
            Both(False, []) if negative
            else (
                (
                    (
                        Both(False, []) if unlike
                        else (
                            (Both(False, []) if asked else Both(False, []) if moved else Both(True, [Put()])) if hooks
                            else Both(False, []) if moved else Both(True, [Put()])
                        )
                    ) if declared
                    else Both(False, [])
                ) if plain
                else (
                    (
                        Both(False, []) if foreign
                        else (
                            (
                                Both(False, []) if unlike
                                else (
                                    (Both(False, []) if asked else Both(False, []) if moved else Both(True, [Put()])) if hooks
                                    else Both(False, []) if moved else Both(True, [Put()])
                                )
                            ) if declared
                            else Both(False, [])
                        )
                    ) if of_a_class
                    else Both(False, [])
                )
            )
        ) if header
        else Both(False, [])
    )


def assign(header: Bool, plain: Bool, of_a_class: Bool, negative: Bool, declared: Bool, unlike: Bool, elsewhere: Bool, hooks: Bool, asked: Bool, moved: Bool) -> And[Bool, list[Event]]:
    """``_field_assign`` from there."""
    return (
        (
            (
                Both(False, [Other()]) if negative
                else (
                    (
                        Both(False, [Other()]) if unlike and elsewhere
                        else (
                            (Both(False, [Other()]) if asked else Both(False, [Other()]) if moved else Both(True, [Put()])) if hooks
                            else Both(False, [Other()]) if moved else Both(True, [Put()])
                        )
                    ) if declared
                    else Both(False, [Other()])
                )
            ) if plain
            else (
                (
                    Both(False, [Other()]) if negative
                    else (
                        (
                            Both(False, [Other()]) if unlike and elsewhere
                            else (
                                (Both(False, [Other()]) if asked else Both(False, [Other()]) if moved else Both(True, [Put()])) if hooks
                                else Both(False, [Other()]) if moved else Both(True, [Put()])
                            )
                        ) if declared
                        else Both(False, [Other()])
                    )
                ) if of_a_class
                else Both(False, [Other()])
            )
        ) if header
        else Both(False, [Other()])
    )


def set_named_alone(header: Bool, plain: Bool, of_a_class: Bool, foreign: Bool, found: Bool, noted: Bool, field: Bool, moved: Bool) -> And[Bool, list[Event]]:
    """``pcc_obj_setattr_by_record`` up to where the ordinary way begins."""
    return (
        (
            (((Both(False, []) if moved else Both(True, [Put()])) if field else Both(False, [])) if found and noted else Both(False, [])) if plain
            else (
                (
                    Both(False, []) if foreign
                    else (
                        ((Both(False, []) if moved else Both(True, [Put()])) if field else Both(False, [])) if found and noted
                        else Both(False, [])
                    )
                ) if of_a_class
                else Both(False, [])
            )
        ) if header
        else Both(False, [])
    )


def set_named(header: Bool, plain: Bool, of_a_class: Bool, foreign: Bool, found: Bool, field: Bool, described: Bool, hook: Bool, hooked: Bool, stream: Bool, builtin: Bool, exception: Bool, moved: Bool) -> And[Bool, list[Event]]:
    """``pcc_obj_setattr_by_record`` from there."""
    return (
        (
            Both(False, [Other()]) if foreign
            else (
                (
                    (
                        Both(False, []) if hooked
                        else (
                            Both(False, []) if stream
                            else (
                                Both(False, []) if builtin
                                else (
                                    Both(False, [Note(), Other()]) if exception
                                    else (
                                        (
                                            Both(False, [Note(), Other()]) if described
                                            else (
                                                (Both(False, [Note(), Other()]) if moved else Both(True, [Note(), Put()])) if field
                                                else Both(False, [Note(), Other()])
                                            )
                                        ) if found
                                        else Both(False, [Note(), Other()])
                                    )
                                )
                            )
                        )
                    ) if hook
                    else (
                        Both(False, []) if stream
                        else (
                            Both(False, []) if builtin
                            else (
                                Both(False, [Note(), Other()]) if exception
                                else (
                                    (
                                        Both(False, [Note(), Other()]) if described
                                        else (
                                            (Both(False, [Note(), Other()]) if moved else Both(True, [Note(), Put()])) if field
                                            else Both(False, [Note(), Other()])
                                        )
                                    ) if found
                                    else Both(False, [Note(), Other()])
                                )
                            )
                        )
                    )
                ) if plain
                else (
                    (
                        (
                            Both(False, []) if hooked
                            else (
                                Both(False, []) if stream
                                else (
                                    Both(False, []) if builtin
                                    else (
                                        Both(False, [Note(), Other()]) if exception
                                        else (
                                            (
                                                Both(False, [Note(), Other()]) if described
                                                else (
                                                    (Both(False, [Note(), Other()]) if moved else Both(True, [Note(), Put()])) if field
                                                    else Both(False, [Note(), Other()])
                                                )
                                            ) if found
                                            else Both(False, [Note(), Other()])
                                        )
                                    )
                                )
                            )
                        ) if hook
                        else (
                            Both(False, []) if stream
                            else (
                                Both(False, []) if builtin
                                else (
                                    Both(False, [Note(), Other()]) if exception
                                    else (
                                        (
                                            Both(False, [Note(), Other()]) if described
                                            else (
                                                (Both(False, [Note(), Other()]) if moved else Both(True, [Note(), Put()])) if field
                                                else Both(False, [Note(), Other()])
                                            )
                                        ) if found
                                        else Both(False, [Note(), Other()])
                                    )
                                )
                            )
                        )
                    ) if of_a_class
                    else Both(False, [Other()])
                )
            )
        ) if header
        else Both(False, [Other()])
    )


def note(found: Bool, field: Bool, described: Bool, hook: Bool, exception: Bool) -> And[Bool, list[Event]]:
    """``pcc_class_attr_res_note_store``."""
    return (
        (
            Both(True, [] if hook else [] if exception else [Mark()]) if field
            else Both(True, [] if hook else [] if exception else [Mark()]) if described else Both(True, [])
        ) if found
        else Both(True, [])
    )
