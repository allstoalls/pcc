"""A module with postponed annotations. Its readers evaluate them in its namespace."""
from __future__ import annotations

import typing
from typing import Optional as Maybe


class Record:
    sizes: typing.List[int]
    label: Maybe[str] = None


class Emptying(type):
    """Takes the annotations out of the namespace before the class exists."""

    def __new__(metacls, name, bases, namespace):
        texts = dict(namespace["__annotations__"])
        namespace["__annotations__"].clear()
        made = super().__new__(metacls, name, bases, namespace)
        made.texts = texts
        return made


def emptied(number):
    class Row(metaclass=Emptying):
        value: int = number
        names: Maybe[str] = None

    return Row
