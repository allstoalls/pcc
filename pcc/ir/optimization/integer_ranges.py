"""Sets of integers that a comparison with a number tells apart, and one test for two of them.

A chain of short circuits such as ``0 <= tag and tag < 29`` asks one integer
twice. Where the numbers that take the same way after both questions, or all
the others, are the numbers from one to another, a single comparison asks for
them: ``tag - low`` as an unsigned number is below the count of them.
"""

from __future__ import annotations


def bounds(width: int) -> tuple[int, int]:
    return -(1 << (width - 1)), (1 << (width - 1)) - 1


def compared_set(predicate: str, number: int, width: int) -> list[tuple[int, int]] | None:
    """The numbers for which the comparison is true, as intervals in rising order, both ends included."""
    low, high = bounds(width)
    if not low <= number <= high:
        return None
    if predicate == "eq":
        return [(number, number)]
    if predicate == "ne":
        return complement([(number, number)], width)
    if predicate == "slt":
        return [(low, number - 1)] if number > low else []
    if predicate == "sle":
        return [(low, number)]
    if predicate == "sgt":
        return [(number + 1, high)] if number < high else []
    if predicate == "sge":
        return [(number, high)]
    return None


def complement(intervals: list[tuple[int, int]], width: int) -> list[tuple[int, int]]:
    low, high = bounds(width)
    result = []
    start = low
    for first, last in intervals:
        if first > start:
            result.append((start, first - 1))
        start = last + 1
    if start <= high:
        result.append((start, high))
    return result


def intersection(one: list[tuple[int, int]], other: list[tuple[int, int]]) -> list[tuple[int, int]]:
    result = []
    for first, last in one:
        for start, end in other:
            low, high = max(first, start), min(last, end)
            if low <= high:
                result.append((low, high))
    return result


def single_test(intervals: list[tuple[int, int]], width: int) -> tuple[bool, int, int] | None:
    """(yes, low, high): membership in the set is, or is not, being from low to high. None for any other set."""
    if len(intervals) == 1 and intervals != [bounds(width)]:
        return True, intervals[0][0], intervals[0][1]
    others = complement(intervals, width)
    if len(others) == 1 and others != [bounds(width)]:
        return False, others[0][0], others[0][1]
    return None


def comparison(low: int, high: int, width: int) -> tuple[int, str, int]:
    """(subtracted, predicate, number): ``x - subtracted`` compared with ``number`` asks whether x is from low to high."""
    least, most = bounds(width)
    if low == high:
        return 0, "eq", low
    if low == least:
        return 0, "sle", high
    if high == most:
        return 0, "sge", low
    return low, "ult", high - low + 1


OPPOSITE = {"eq": "ne", "sle": "sgt", "sge": "slt", "ult": "uge"}
