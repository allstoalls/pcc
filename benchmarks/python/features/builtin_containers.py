"""Concrete storage, iterator construction and consumption."""

def increment(value):
    return value + 1


def positive(value):
    return value > 0


def call_all(count: int) -> int:
    total = 0
    for i in range(count):
        total += all((True, i & 1, True))
    return total


def call_any(count: int) -> int:
    total = 0
    for i in range(count):
        total += any((False, i & 1, False))
    return total


def call_bytearray(count: int) -> int:
    total = 0
    for i in range(count):
        data = bytearray(4)
        data[0] = i & 255
        total += data[0]
    return total


def call_bytes(count: int) -> int:
    total = 0
    for i in range(count):
        total += bytes([i & 255])[0]
    return total


def call_dict(count: int) -> int:
    total = 0
    for i in range(count):
        total += dict(value=i)["value"]
    return total


def call_enumerate(count: int) -> int:
    total = 0
    for i in range(count):
        index, value = next(enumerate((i, i + 1), 7))
        total += index + value
    return total


def call_filter(count: int) -> int:
    total = 0
    for i in range(count):
        total += next(filter(positive, (0, i + 1)))
    return total


def call_frozendict(count: int) -> int:
    total = 0
    for i in range(count):
        total += frozendict({i: i + 1})[i]
    return total


def call_frozenset(count: int) -> int:
    total = 0
    for i in range(count):
        total += len(frozenset((i, i, i + 1)))
    return total


def call_iter(count: int) -> int:
    total = 0
    for i in range(count):
        values = iter((i, i + 1))
        total += next(values)
    return total


def call_len(count: int) -> int:
    total = 0
    values = ((), (1, 2, 3))
    for i in range(count):
        total += len(values[i & 1])
    return total


def call_list(count: int) -> int:
    total = 0
    for i in range(count):
        total += list((i, i + 1))[1]
    return total


def call_map(count: int) -> int:
    total = 0
    for i in range(count):
        total += next(map(increment, (i,)))
    return total


def call_memoryview(count: int) -> int:
    total = 0
    data = b"abcd"
    for i in range(count):
        total += memoryview(data)[i & 3]
    return total


def call_next(count: int) -> int:
    total = 0
    values = iter(range(count))
    for i in range(count):
        total += next(values, -1)
    return total


def call_range(count: int) -> int:
    total = 0
    for i in range(count):
        total += range(i, i + 6, 2)[1]
    return total


def call_reversed(count: int) -> int:
    total = 0
    for i in range(count):
        total += next(reversed((i, i + 1)))
    return total


def call_set(count: int) -> int:
    total = 0
    for i in range(count):
        total += len(set((i, i + 1, i)))
    return total


def call_slice(count: int) -> int:
    total = 0
    for i in range(count):
        item = slice(i, i + 3, 2)
        total += item.start + item.step
    return total


def call_sorted(count: int) -> int:
    total = 0
    for i in range(count):
        total += sorted((i + 1, i - 1, i))[1]
    return total


def call_tuple(count: int) -> int:
    total = 0
    for i in range(count):
        total += tuple([i, i + 1])[1]
    return total


def call_zip(count: int) -> int:
    total = 0
    for i in range(count):
        a, b = next(zip((i,), (i + 1,)))
        total += a + b
    return total


CASES = {
    "core.builtin.all": (call_all, 32),
    "core.builtin.any": (call_any, 32),
    "core.builtin.bytearray": (call_bytearray, 2016),
    "core.builtin.bytes": (call_bytes, 2016),
    "core.builtin.dict": (call_dict, 2016),
    "core.builtin.enumerate": (call_enumerate, 2464),
    "core.builtin.filter": (call_filter, 2080),
    "core.builtin.frozendict": (call_frozendict, 2080),
    "core.builtin.frozenset": (call_frozenset, 128),
    "core.builtin.iter": (call_iter, 2016),
    "core.builtin.len": (call_len, 96),
    "core.builtin.list": (call_list, 2080),
    "core.builtin.map": (call_map, 2080),
    "core.builtin.memoryview": (call_memoryview, 6304),
    "core.builtin.next": (call_next, 2016),
    "core.builtin.range": (call_range, 2144),
    "core.builtin.reversed": (call_reversed, 2080),
    "core.builtin.set": (call_set, 128),
    "core.builtin.slice": (call_slice, 2144),
    "core.builtin.sorted": (call_sorted, 2016),
    "core.builtin.tuple": (call_tuple, 2080),
    "core.builtin.zip": (call_zip, 4096),
}
