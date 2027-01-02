"""Classes whose namespace or bases the running program looks into or changes.

rebase() can change any class, so this whole program makes its classes from
their namespaces. Keep cases that do not need that in class_members.py.
"""

from abc import ABC, ABCMeta
from annotationlib import Format, call_annotate_function, get_annotate_from_class_namespace
from typing import Generic, List, Protocol, TypeVar, get_type_hints

import namespaces_support

T = TypeVar("T")


class First:
    def read(self, value):
        return value + 1


class Second:
    def read(self, value):
        return value + 2


class Moved(First):
    pass


def rebase(cls, bases):
    cls.__bases__ = bases


rebase(Moved, (Second,))


def typing_bases(count: int) -> int:
    total = 0
    item = Moved()
    for i in range(count):
        class Pair(Generic[T]):
            pass

        class Sized(Protocol):
            size: int

        class Shape(ABC):
            pass

        total += item.read(i) + (Pair.__orig_bases__ == (Generic[T],)) + (Pair.__parameters__ == (T,))
        total += (type(Shape) is ABCMeta) + ("size" in Sized.__protocol_attrs__)
    return total


class Hooks(First):
    def __init_subclass__(cls, step=1):
        cls.step = step

    def __class_getitem__(cls, key):
        return key + cls.step

    def __new__(cls, value):
        item = object.__new__(cls)
        item.value = value
        return item


def implicit_methods(count: int) -> int:
    total = 0
    for i in range(count):
        class Row(Hooks, step=3):
            pass

        total += Row(i).value + Row[i]
        total += type(vars(Hooks)["__new__"]) is staticmethod
        total += type(vars(Hooks)["__class_getitem__"]) is classmethod
    return total


class Reading(type):
    def __new__(metacls, name, bases, namespace):
        annotate = get_annotate_from_class_namespace(namespace)
        hints = call_annotate_function(annotate, format=Format.VALUE)
        made = super().__new__(metacls, name, bases, namespace)
        made.hints = hints
        return made


def body_names(count: int) -> int:
    total = 0
    for i in range(count):
        class Row(metaclass=Reading):
            Own = int
            first: Own
            if i % 2:
                odd: List[Own]
            else:
                even: str

        total += i + len(Row.hints) + (Row.hints["first"] is int) + (("odd" in Row.hints) == (i % 2 == 1))
    return total


def postponed_annotations(count: int) -> int:
    total = 0
    for i in range(count):
        row = namespaces_support.emptied(i)
        total += row.value + len(row.texts["names"]) + (row.texts["value"] == "int") + (not row.__annotations__)
    return total


def names_in_modules(count: int) -> int:
    total = 0
    for i in range(count):
        hints = get_type_hints(namespaces_support.Record)
        total += i + (hints["sizes"] == List[int]) + (hints["label"] == (str | None))
        total += getattr(namespaces_support, "Maybe")[int] == (int | None)
    return total


CASES = {
    "python.classes.typing-bases-at-run-time": (typing_bases, 2400),
    "python.classes.implicit-static-methods": (implicit_methods, 4352),
    "python.classes.body-names": (body_names, 2272),
    "python.classes.postponed-annotations": (postponed_annotations, 2784),
    "python.typing.names-in-modules": (names_in_modules, 2208),
}
