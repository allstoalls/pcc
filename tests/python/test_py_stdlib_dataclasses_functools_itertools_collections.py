from __future__ import annotations

from pcc.stdlib import dataclasses
from pcc.stdlib import itertools


def test_dataclasses_no_exec_defaults_asdict_replace_make():
    @dataclasses.dataclass(unsafe_hash=True)
    class Point:
        x: int
        y: int = 2
        z: list = dataclasses.field(default_factory=list, repr=False, compare=False)

    p = Point(1)
    q = Point(1, 2)
    assert p == q
    assert "z=" not in repr(p)
    assert dataclasses.asdict(p)["x"] == 1
    assert dataclasses.astuple(p)[:2] == (1, 2)
    assert dataclasses.replace(p, y=5).y == 5
    assert dataclasses.is_dataclass(Point)
    assert dataclasses.is_dataclass(p)
    assert hash(p) == hash((1, 2))

    C = dataclasses.make_dataclass("C", [("a", int), ("b", int, 3)])
    c = C(1)
    assert c.a == 1 and c.b == 3


def test_a_frozen_dataclass_refuses_stores_without_the_runtime():
    import dataclasses as reference

    def outcomes(module):
        @module.dataclass(frozen=True)
        class Point:
            x: int = 1

        class Open(Point):
            pass

        results = []
        for action in (
            lambda: Point().x,
            lambda: setattr(Point(), "x", 2),
            lambda: delattr(Point(), "x"),
            lambda: setattr(Point(), "y", 2),
            lambda: setattr(Open(), "x", 2),
            lambda: setattr(Open(), "y", 2),
        ):
            try:
                results.append(action())
            except module.FrozenInstanceError as error:
                results.append((type(error).__name__, str(error)))
        return results

    assert outcomes(dataclasses) == outcomes(reference)


def test_itertools_expanded_subset():
    assert list(itertools.chain.from_iterable([[1], [2, 3]])) == [1, 2, 3]
    assert list(itertools.accumulate([1, 2, 3])) == [1, 3, 6]
    assert list(itertools.takewhile(lambda x: x < 3, [1, 2, 3, 1])) == [1, 2]
    assert list(itertools.dropwhile(lambda x: x < 3, [1, 2, 3, 1])) == [3, 1]
    assert list(itertools.starmap(lambda a, b: a + b, [(1, 2), (3, 4)])) == [3, 7]
    assert list(itertools.compress("abcd", [1, 0, 1, 0])) == ["a", "c"]
    assert list(itertools.zip_longest([1, 2], ["a"], fillvalue=None)) == [(1, "a"), (2, None)]
    a, b = itertools.tee([1, 2])
    assert list(a) == [1, 2]
    assert list(b) == [1, 2]
    assert list(itertools.permutations([1, 2, 3], 2))[:2] == [(1, 2), (1, 3)]
