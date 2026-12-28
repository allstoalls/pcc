"""Small, independently checkable slices of Python's feature inventory."""


def _boxed(number: int) -> None:
    return number + 1


def boxed_result(count: int) -> int:
    total = 0
    for i in range(count):
        total += _boxed(i)
    return total


def builtin_alias(count: int) -> int:
    total = 0
    fn = len
    row = (3, 4)
    for i in range(count):
        if i & 1:
            fn = sum
        else:
            fn = len
        total += fn(row)
    return total


def format_members(count: int) -> int:
    total = 0
    row = {"a": 12}
    for i in range(count):
        total += len(str.format("{:04d}", i)) + len(str.format_map("{a}", row))
    return total


def special_members(count: int) -> int:
    total = 0
    for i in range(count):
        value = str.__add__("hi", "π")
        total += len(str.__mul__(value, 2)) + str.__eq__(value, "hiπ")
    return total


class Index:
    def __index__(self):
        return -1


def index_keys(count: int) -> int:
    total = 0
    key = Index()
    row = [0, 0]
    for i in range(count):
        row[key] = i
        total += row[key]
    return total


def number_members(count: int) -> int:
    total = 0
    for i in range(count):
        total += int.bit_length(i) + float.is_integer(1.25) + int.bit_count(i)
    return total


def member_errors(count: int) -> int:
    total = 0
    for i in range(count):
        try:
            "hello".upper(i)
        except TypeError as error:
            total += "upper" in str(error)
    return total


def split(count: int) -> int:
    total = 0
    for i in range(count):
        left = "πaaaπ".split("aa", 1)
        right = "πaaaπ".rsplit("aa", 1)
        total += len(left[1]) + len(right[0]) + (left != right)
    return total


def uppercase(count: int) -> int:
    total = 0
    words = ("Straße", "aﬃnity", "Ἀθήνα", "mañana")
    for i in range(count):
        total += len(words[i % 4].upper())
    return total


def unpack(count: int) -> int:
    total = 0
    before = {3: 5, "a": 11}
    after = {"a": 13}
    for i in range(count):
        item = {**before, "i": i, **after}
        total += item[3] + item["i"] + item["a"]
    return total


def locals_read(count: int) -> int:
    total = 0
    for i in range(count):
        pair = [i, 3]
        alias = pair
        row = (alias[0], pair[1])
        total += row[0] + row[1]
    return total


def _add(a, b):
    return a + b


def _call(fn, count):
    total = 0
    for i in range(count):
        total += fn(i, 2)
    return total


def positional(count: int) -> int:
    return _call(_add, count)


def inequality(count: int) -> int:
    total = 0
    for i in range(count):
        total += len(f"{i != 0!r}")
    return total


def unbound_contains(count: int) -> int:
    total = 0
    values = [3, 1, 5, 7]
    for i in range(count):
        total += list.__contains__(values, i % 8)
    return total


CASES = {
    "python.functions.boxed-result-hints": (boxed_result, 2080),
    "python.names.builtin-value-aliases": (builtin_alias, 288),
    "python.str.format-members": (format_members, 384),
    "python.str.special-members": (special_members, 448),
    "python.sequence.index-keys": (index_keys, 2016),
    "python.numbers.type-members": (number_members, 513),
    "python.builtins.member-argument-errors": (member_errors, 64),
    "python.str.split": (split, 320),
    "python.str.upper": (uppercase, 416),
    "python.dict.display-unpacking": (unpack, 3168),
    "python.sequence.read-only-locals": (locals_read, 2208),
    "python.calls.exact-positional": (positional, 2144),
    "python.fstrings.inequality": (inequality, 257),
    "python.list.unbound-contains": (unbound_contains, 32),
}
