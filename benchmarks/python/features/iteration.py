"""Operations common in Python programs and in the compiler itself."""


def _square(i):
    return i * i


def _positive(i):
    return i > 0


def _forward(value, *, offset=0):
    return value + offset


def zip_pairs(count: int) -> int:
    total = 0
    for first, second in zip(range(count), range(1, count + 1)):
        total += first + second
    return total


def enumerate_pairs(count: int) -> int:
    total = 0
    for index, value in enumerate(range(count)):
        total += index + value
    return total


def reverse(count: int) -> int:
    total = 0
    items = list(range(count))
    for value in reversed(items):
        total += value
    return total


def map_values(count: int) -> int:
    total = 0
    for value in map(_square, range(count)):
        total += value
    return total


def filter_values(count: int) -> int:
    total = 0
    for value in filter(_positive, range(-1, count - 1)):
        total += value
    return total


def dict_pairs(count: int) -> int:
    data = dict(zip(range(count), range(1, count + 1)))
    return len(data) + sum(data.values())


def tuple_unpack(count: int) -> int:
    total = 0
    for i in range(count):
        a, *middle, b = (i, 1, 2, 3)
        total += a + middle[0] + b
    return total


def list_comp(count: int) -> int:
    return sum([i + 1 for i in range(count)])


def dict_comp(count: int) -> int:
    data = {i: i + 2 for i in range(count)}
    return sum(data.values())


def set_comp(count: int) -> int:
    return sum({i + 3 for i in range(count)})


def generator_expr(count: int) -> int:
    return sum(i + 4 for i in range(count))


def set_lookup(count: int) -> int:
    values = {1, 3, 5}
    total = 0
    for i in range(count):
        total += i % 8 in values
    return total


def unpack_call(count: int) -> int:
    total = 0
    options = {"offset": 3}
    for i in range(count):
        total += _forward(*(i,), **options)
    return total


def wide_integer(count: int) -> int:
    total = 0
    base = 1 << 95
    for i in range(count):
        total += ((base + i) * 3) % 128
    return total


def floor_divmod(count: int) -> int:
    total = 0
    for i in range(count):
        q, r = divmod(-i, 7)
        total += q * 7 + r + i + r
    return total


def float_math(count: int) -> int:
    total = 0.0
    for i in range(count):
        total += (i + 0.5) * 2.0
    return int(total)


def slice_read(count: int) -> int:
    values = list(range(13))
    total = 0
    for i in range(count):
        total += sum(values[i % 4:12:2])
    return total


def exception_finally(count: int) -> int:
    total = 0
    for i in range(count):
        try:
            if i & 1:
                raise ValueError(i)
            total += 1
        except ValueError as error:
            total += error.args[0]
        finally:
            total += 2
    return total


def conditional(count: int) -> int:
    total = 0
    for i in range(count):
        if i < 50 and i % 3 or i == 62:
            total += 2
        else:
            total += 1
    return total


def matching(count: int) -> int:
    total = 0
    for i in range(count):
        match (i % 3, i):
            case (0, value):
                total += value
            case (1, value) if value > 3:
                total += 2
            case _:
                total += 1
    return total


CASES = {
    "core.iter.zip": (zip_pairs, 4096),
    "core.iter.enumerate": (enumerate_pairs, 4032),
    "core.iter.reversed": (reverse, 2016),
    "core.iter.map": (map_values, 85344),
    "core.iter.filter": (filter_values, 1953),
    "core.dict.pairs": (dict_pairs, 2144),
    "core.unpack.star": (tuple_unpack, 2272),
    "core.comprehension.list": (list_comp, 2080),
    "core.comprehension.dict": (dict_comp, 2144),
    "core.comprehension.set": (set_comp, 2208),
    "core.comprehension.generator": (generator_expr, 2272),
    "core.set.contains": (set_lookup, 24),
    "core.call.unpack": (unpack_call, 2208),
    "core.int.wide": (wide_integer, 3360),
    "core.int.divmod": (floor_divmod, 189),
    "core.float.arithmetic": (float_math, 4096),
    "core.list.slice": (slice_read, 2096),
    "core.exception.finally": (exception_finally, 1184),
    "core.control.boolean": (conditional, 98),
    "core.control.match": (matching, 755),
}
