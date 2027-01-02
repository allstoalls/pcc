"""How a process with one thread takes a field and asks for the code of a method, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_lone_field``. Do not edit: change the
runtime and write it again. The process has one thread and the collector no read
barrier. A function answers yes or no, with the list of what it did. The questions:

``address``: the object is neither NULL nor an immediate; ``plain``: its type is
the one of instances; ``below`` and ``beyond``: its tag is below those of the
program's classes, above them; ``instance``: _ptr_is_instance takes it;
``negative`` and ``outside``: the place is before the fields, after them;
``unlike``: the class has another address there than the method that names a
field; ``elsewhere``: it has another field there, which only such an address can be;
``some_hook`` and ``hooked``: a field of some class, of this one, may have a
descriptor; ``small``: the value is an immediate; ``some``: it is not NULL;
``counted``: it has one more reference. ``recorded``: a method of this name is
recorded; ``same_code``: its code is the one that the caller expects; ``free``: it is
not bound; ``dict``: the instance has a dict; ``has`` and ``lacks``: that has the name,
has it not for certain.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Event(Data):
    pass


@dataclass(frozen=True)
class Up(Event):
    """The value has one reference more."""


@dataclass(frozen=True)
class Down(Event):
    """It has one less."""


@dataclass(frozen=True)
class Ask(Event):
    """The ordinary way has to decide."""


@dataclass(frozen=True)
class Other(Event):
    """Something else decides."""


def field_alone(address: Bool, plain: Bool, below: Bool, beyond: Bool, negative: Bool, outside: Bool, unlike: Bool, some_hook: Bool, hooked: Bool, small: Bool, some: Bool, counted: Bool) -> And[Bool, list[Event]]:
    """``py_instance_get_field_named``."""
    return (
        (
            Both(False, [Ask()]) if negative
            else (
                (
                    Both(False, [Ask()]) if outside
                    else (
                        Both(False, [Ask()]) if unlike
                        else (
                            (
                                Both(False, [Ask()]) if hooked
                                else (
                                    Both(True, []) if small
                                    else (Both(True, [Up()]) if counted else Both(False, [Ask()])) if some else Both(False, [Ask()])
                                )
                            ) if some_hook
                            else (
                                Both(True, []) if small
                                else (Both(True, [Up()]) if counted else Both(False, [Ask()])) if some else Both(False, [Ask()])
                            )
                        )
                    )
                ) if plain
                else (
                    Both(False, [Ask()]) if below
                    else (
                        Both(False, [Ask()]) if beyond
                        else (
                            Both(False, [Ask()]) if outside
                            else (
                                Both(False, [Ask()]) if unlike
                                else (
                                    (
                                        Both(False, [Ask()]) if hooked
                                        else (
                                            Both(True, []) if small
                                            else (Both(True, [Up()]) if counted else Both(False, [Ask()])) if some else Both(False, [Ask()])
                                        )
                                    ) if some_hook
                                    else (
                                        Both(True, []) if small
                                        else (Both(True, [Up()]) if counted else Both(False, [Ask()])) if some else Both(False, [Ask()])
                                    )
                                )
                            )
                        )
                    )
                )
            )
        ) if address
        else Both(False, [Ask()])
    )


def field(address: Bool, plain: Bool, below: Bool, negative: Bool, outside: Bool, unlike: Bool, elsewhere: Bool, some_hook: Bool, hooked: Bool, small: Bool, some: Bool, counted: Bool) -> And[Bool, list[Event]]:
    """The read of a field: ``_field_read`` from there."""
    return (
        (
            (
                Both(False, [Other()]) if negative
                else (
                    Both(False, [Other()]) if outside
                    else (
                        Both(False, [Other()]) if unlike and elsewhere
                        else (
                            (
                                Both(False, [Other()]) if hooked
                                else (
                                    Both(True, []) if small
                                    else (Both(True, [Up()]) if counted else Both(False, [Other()])) if some else Both(False, [Other()])
                                )
                            ) if some_hook
                            else (
                                Both(True, []) if small
                                else (Both(True, [Up()]) if counted else Both(False, [Other()])) if some else Both(False, [Other()])
                            )
                        )
                    )
                )
            ) if plain
            else (
                Both(False, [Other()]) if below
                else (
                    Both(False, [Other()]) if negative
                    else (
                        Both(False, [Other()]) if outside
                        else (
                            Both(False, [Other()]) if unlike and elsewhere
                            else (
                                (
                                    Both(False, [Other()]) if hooked
                                    else (
                                        Both(True, []) if small
                                        else (Both(True, [Up()]) if counted else Both(False, [Other()])) if some else Both(False, [Other()])
                                    )
                                ) if some_hook
                                else (
                                    Both(True, []) if small
                                    else (Both(True, [Up()]) if counted else Both(False, [Other()])) if some else Both(False, [Other()])
                                )
                            )
                        )
                    )
                )
            )
        ) if address
        else Both(False, [Other()])
    )


def entry_alone(address: Bool, plain: Bool, below: Bool, beyond: Bool, recorded: Bool, same_code: Bool, free: Bool, dict: Bool, has: Bool, lacks: Bool) -> And[Bool, list[Event]]:
    """``pcc_class_has_native_entry_alone``."""
    return (
        (
            (
                (
                    (
                        (
                            (Both(True, [Up(), Down()] if has else []) if lacks else Both(False, [Up(), Down()] if has else [])) if dict
                            else Both(True, [])
                        ) if free
                        else Both(False, [])
                    ) if same_code
                    else Both(False, [])
                ) if recorded
                else Both(False, [])
            ) if plain
            else (
                Both(False, [Ask()]) if below
                else (
                    Both(False, [Ask()]) if beyond
                    else (
                        (
                            (
                                (
                                    (Both(True, [Up(), Down()] if has else []) if lacks else Both(False, [Up(), Down()] if has else [])) if dict
                                    else Both(True, [])
                                ) if free
                                else Both(False, [])
                            ) if same_code
                            else Both(False, [])
                        ) if recorded
                        else Both(False, [])
                    )
                )
            )
        ) if address
        else Both(False, [Ask()])
    )


def entry(instance: Bool, recorded: Bool, same_code: Bool, free: Bool, dict: Bool, has: Bool, lacks: Bool) -> And[Bool, list[Event]]:
    """The question for the code of a method: ``pcc_obj_method_has_native_entry_by_record`` from there."""
    return (
        (
            (
                (
                    (
                        (Both(True, [Up(), Down()] if has else []) if lacks else Both(False, [Up(), Down()] if has else [])) if dict
                        else Both(True, [])
                    ) if free
                    else Both(False, [])
                ) if same_code
                else Both(False, [])
            ) if recorded
            else Both(False, [])
        ) if instance
        else Both(False, [])
    )


def types_are_made() -> Bool:
    """Each maker of a builtin type gives, without its lock, the type at the place that its lock guards."""
    return True
