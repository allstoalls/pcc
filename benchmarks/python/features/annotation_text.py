"""Read normalized postponed annotation texts after module initialization."""

from __future__ import annotations


def select(value: left if enabled else fallback(int, limit=3)) -> tuple[value, ...]:
    return (value,)


def annotation_texts(count: int) -> int:
    total = 0
    for i in range(count):
        hints = select.__annotations__
        if hints["value"] == "left if enabled else fallback(int, limit=3)":
            if hints["return"] == "tuple[value, ...]":
                total += i + 1
    return total


CASES = {
    "python.functions.future-annotation-expressions": (annotation_texts, 2080),
}
