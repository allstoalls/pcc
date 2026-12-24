"""Under this import a class keeps the source texts of its annotations."""
from __future__ import annotations


class Record:
    x: int
    y: dict[str, list[int]] | None = None
    __p: Undefined
    if y is None:
        z: tuple[int, ...] = ()


print(Record.__annotations__)
