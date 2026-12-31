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


class _Real(float):
    pass


class _Text(str):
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


def methods(count: int) -> int:
    table = _Table(_TABLE)
    items = _Items(_NUMBERS)
    names = _Names()
    total = 0
    for i in range(count):
        key = i % 32
        total += table.get(key, 1) + _PAIR.index(key % 16) + items.pop()
        items.append(key)
        names.add(key % 7)
    return total + len(names) + len(table.keys())


class _Log(list):
    def append(self, item):
        super().append(item)

    def pop(self):
        return super().pop()


class _Defaults(dict):
    def get(self, key, default=5):
        return super().get(key, default)

    def __setitem__(self, key, value):
        super().__setitem__(key, value)


def extended_methods(count: int) -> int:
    log = _Log()
    defaults = _Defaults()
    total = 0
    for i in range(count):
        log.append(i % 16)
        defaults[i % 16] = i % 8
        total += log.pop() + defaults.get(i % 32)
    return total + len(log) + len(defaults)


def methods_of_the_type(count: int) -> int:
    items = _Items(_NUMBERS)
    total = 0
    for i in range(count):
        list.append(items, i % 16)
        total += list.pop(items) + dict.get(_TABLE, i % 32, 1)
    return total + len(items)


def arithmetic(count: int) -> int:
    number, other = _Number(7), _Number(3)
    real = _Real(2.0)
    total = 0
    for i in range(count):
        total += (number - i % 16) * 2 + number // other + (number & i % 8) + int(real * 3)
    return total


def comparisons(count: int) -> int:
    number, text = _Number(7), _Text("subclass")
    pair = _Pair((7, 3))
    total = 0
    for i in range(count):
        total += (number < i % 16) + (number == i % 8) + (text == "subclass") + (pair < (7, i % 8))
    return total


def set_operators(count: int) -> int:
    evens = _Names((0, 2, 4, 6))
    total = 0
    for i in range(count):
        some = {i % 8, 1, 2}
        total += len(evens & some) + len(some - evens) + (evens <= some)
    return total


def in_place(count: int) -> int:
    items = _Items()
    table = _Table()
    names = _Names()
    for i in range(count):
        items += (i % 16,)
        table |= {i % 16: i}
        names |= {i % 8}
    return len(items) + sum(table.values()) + len(names)


def creation(count: int) -> int:
    source = {1: 2}
    total = 0
    for i in range(count):
        row = (i % 8, 2)
        total += len(_Items()) + len(_Items(row)) + _Pair(row)[0] + len(_Table(source)) + _Table(a=i % 4)["a"] + len(_Names(row))
    return total


class _Point(tuple):
    def __new__(cls, x, y):
        return tuple.__new__(cls, (x, y))


class _Batch(list):
    def __init__(self, items):
        super().__init__(items)


def own_creation(count: int) -> int:
    total = 0
    for i in range(count):
        total += _Point(i % 8, 2)[0] + len(_Batch((i, 1)))
    return total


class _Settings(dict):
    def __init__(self, items):
        super().__init__(items)


class _Options(dict):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)


class _Tags(set):
    def __init__(self, items):
        super().__init__(items)


class _Rows(list):
    def __init__(self, items):
        list.__init__(self, items)


def own_initializers(count: int) -> int:
    source = {1: 2}
    total = 0
    for i in range(count):
        row = (i % 8, 2)
        total += len(_Batch(row)) + len(_Settings(source)) + _Options(source, a=i % 4)["a"] + len(_Tags(row)) + len(_Rows(row))
    return total


class _Refused(ValueError):
    def __init__(self, name, message):
        super().__init__(message)
        self.name = name


class _Several(Exception):
    def __init__(self, *args):
        super().__init__(*args)


class _Missing(KeyError):
    def __init__(self, key):
        KeyError.__init__(self, key)


def exception_initializers(count: int) -> int:
    total = 0
    for i in range(count):
        total += len(_Refused("row", i).args) + len(_Several(i, 2).args) + _Missing(i % 4).args[0]
        try:
            raise _Refused("row", i)
        except ValueError as error:
            total += len(error.name)
    return total


class _Plain(Exception):
    pass


class _Fields:
    def __init__(self):
        self.first = 1
        self.second = 2
        self.last = 0

    def read(self):
        return self.first

    def write(self, value):
        self.last = value


def exceptions_without_argument(count: int) -> int:
    error = None
    for _ in range(count):
        error = _Plain()
    return count + len(error.args)


def exceptions_with_an_argument(count: int) -> int:
    error = None
    for i in range(count):
        error = _Plain(i)
    return error.args[0]


def exceptions_with_two_arguments(count: int) -> int:
    error = None
    for i in range(count):
        error = _Plain(i, 2)
    return error.args[0] + error.args[1]


def builtin_exceptions(count: int) -> int:
    error = None
    for i in range(count):
        error = ValueError(i)
    return error.args[0]


def raised_exceptions(count: int) -> int:
    total = 0
    for i in range(count):
        try:
            raise _Plain(i)
        except _Plain:
            total += 1
    return total


def field_reads(count: int) -> int:
    fields = _Fields()
    total = 0
    for _ in range(count):
        total += fields.read()
    return total


def field_writes(count: int) -> int:
    fields = _Fields()
    for i in range(count):
        fields.write(i)
    return fields.last


CASES = {
    "core.classes.inherited-subscript": (subscripts, 1440),
    "core.classes.inherited-store": (stores, 304),
    "core.classes.inherited-membership": (membership, 64),
    "core.classes.inherited-addition": (addition, 672),
    "core.classes.inherited-arithmetic": (arithmetic, 672),
    "core.classes.inherited-comparison": (comparisons, 136),
    "core.classes.inherited-set-operators": (set_operators, 176),
    "core.classes.inherited-in-place": (in_place, 960),
    "core.classes.inherited-counting": (counting, 128),
    "core.classes.inherited-methods": (methods, 1751),
    "core.classes.inherited-creation": (creation, 632),
    "core.classes.own-creation": (own_creation, 352),
    "core.classes.own-initializers": (own_initializers, 536),
    "core.classes.exception-initializers": (exception_initializers, 480),
    "core.classes.exception-without-argument": (exceptions_without_argument, 64),
    "core.classes.exception-with-an-argument": (exceptions_with_an_argument, 63),
    "core.classes.exception-with-two-arguments": (exceptions_with_two_arguments, 65),
    "core.classes.builtin-exception": (builtin_exceptions, 63),
    "core.classes.raised-exception": (raised_exceptions, 64),
    "core.classes.field-read-in-a-method": (field_reads, 64),
    "core.classes.field-write-in-a-method": (field_writes, 63),
    "core.classes.extended-inherited-methods": (extended_methods, 768),
    "core.classes.methods-of-the-builtin-type": (methods_of_the_type, 768),
}
