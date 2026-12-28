"""Check each match protocol on successful and unsuccessful paths."""


def singletons(count: int) -> int:
    values = (None, False, 0, True)
    total = 0
    for i in range(count):
        match values[i & 3]:
            case None:
                total += 1
            case False:
                total += 2
            case True:
                total += 3
            case _:
                total += 5
    return total


def sequence_rest(count: int) -> int:
    values = ((3, 5, 7, 11), (13, 17), (19,))
    total = 0
    for i in range(count):
        match values[i % 3]:
            case (first, *middle, last):
                total += last - first + len(middle)
            case _:
                total += 1
    return total


def mapping(count: int) -> int:
    values = ({"x": 3, "y": 4, "z": 5}, {"x": 9})
    total = 0
    for i in range(count):
        match values[i & 1]:
            case {"x": x, "y": y, **rest} if x < y:
                total += x + y + len(rest)
            case {"x": x}:
                total += x
    return total


class Point:
    __match_args__ = ("x", "y")

    def __init__(self, x, y):
        self.x = x
        self.y = y


def class_pattern(count: int) -> int:
    values = (Point(3, 7), Point(5, 0), None)
    total = 0
    for i in range(count):
        match values[i % 3]:
            case Point(x, y=0):
                total += x
            case Point(x, y) as point:
                total += x + y + (point.x == x)
            case _:
                total += 2
    return total


CASES = {
    "core.pattern.singleton": (singletons, 176),
    "core.pattern.extended-sequence": (sequence_rest, 325),
    "core.pattern.mapping": (mapping, 544),
    "core.pattern.class": (class_pattern, 389),
}
