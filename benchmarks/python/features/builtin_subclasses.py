"""Operations that a class inherits from the builtin type it derives from."""

import collections


class _Table(dict):
    pass


class _Items(list):
    pass


class _Pair(tuple):
    pass


class _Names(set):
    pass


class _Number(int):
    pass


_NUMBERS = tuple(range(16))
_TABLE = _Table(zip(_NUMBERS, _NUMBERS))
_ITEMS = _Items(_NUMBERS)
_PAIR = _Pair(_NUMBERS)
_NAMES = _Names(_NUMBERS)


def subscripts(count: int) -> int:
    total = 0
    for i in range(count):
        key = i % 16
        total += _TABLE[key] + _ITEMS[key] + _PAIR[key]
    return total


def stores(count: int) -> int:
    table = _Table()
    items = _Items(_NUMBERS)
    for i in range(count):
        table[i % 16] = i % 16
        items[i % 16] = i % 16
    return count + sum(table.values()) + sum(items)


def membership(count: int) -> int:
    total = 0
    for i in range(count):
        key = i % 32
        total += (key in _TABLE) + (key in _NAMES)
    return total


def addition(count: int) -> int:
    number = _Number(3)
    total = 0
    for i in range(count):
        total += number + i % 16
    return total


def counting(count: int) -> int:
    counts = collections.Counter()
    groups = collections.defaultdict(int)
    for i in range(count):
        counts[i % 16] += 1
        groups[i % 8] += 1
    return sum(counts.values()) + sum(groups.values())


CASES = {
    "core.classes.inherited-subscript": (subscripts, 1440),
    "core.classes.inherited-store": (stores, 304),
    "core.classes.inherited-membership": (membership, 64),
    "core.classes.inherited-addition": (addition, 672),
    "core.classes.inherited-counting": (counting, 128),
}
