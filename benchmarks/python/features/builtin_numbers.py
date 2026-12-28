"""Integer, float and text conversions using ordinary Python values."""


def call_abs(count: int) -> int:
    total = 0
    for i in range(count):
        total += abs(-i - 1)
    return total


def call_ascii(count: int) -> int:
    total = 0
    values = ("é", "β")
    for i in range(count):
        total += len(ascii(values[i & 1]))
    return total


def call_bin(count: int) -> int:
    total = 0
    for i in range(count):
        total += len(bin(i))
    return total


def call_bool(count: int) -> int:
    total = 0
    for i in range(count):
        total += bool(i & 1)
    return total


def call_chr(count: int) -> int:
    total = 0
    for i in range(count):
        total += chr(65 + (i & 1)) == "B"
    return total


def call_complex(count: int) -> int:
    total = 0
    for i in range(count):
        total += int(complex(i + 1, -2).real)
    return total


def call_divmod(count: int) -> int:
    total = 0
    for i in range(count):
        q, r = divmod(-i, 7)
        total += r - q
    return total


def call_float(count: int) -> int:
    total = 0
    values = ("1.5", "4.5")
    for i in range(count):
        total += int(float(values[i & 1]) * 2)
    return total


def call_format(count: int) -> int:
    total = 0
    for i in range(count):
        total += len(format(i, "04d"))
    return total


def call_hash(count: int) -> int:
    total = 0
    for i in range(count):
        total += hash(i + 1)
    return total


def call_hex(count: int) -> int:
    total = 0
    for i in range(count):
        total += len(hex(i))
    return total


def call_int(count: int) -> int:
    total = 0
    values = ("17", "23")
    for i in range(count):
        total += int(values[i & 1])
    return total


def call_max(count: int) -> int:
    total = 0
    for i in range(count):
        total += max(0, i, i + 1)
    return total


def call_min(count: int) -> int:
    total = 0
    for i in range(count):
        total += min(i + 3, i, i + 1)
    return total


def call_oct(count: int) -> int:
    total = 0
    for i in range(count):
        total += len(oct(i))
    return total


def call_ord(count: int) -> int:
    total = 0
    values = ("A", "B")
    for i in range(count):
        total += ord(values[i & 1])
    return total


def call_pow(count: int) -> int:
    total = 0
    for i in range(count):
        total += pow(2, i & 7, 257)
    return total


def call_repr(count: int) -> int:
    total = 0
    for i in range(count):
        total += len(repr([i]))
    return total


def call_round(count: int) -> int:
    total = 0
    for i in range(count):
        total += round(i + 0.5)
    return total


def call_str(count: int) -> int:
    total = 0
    for i in range(count):
        total += len(str(i))
    return total


def call_sum(count: int) -> int:
    total = 0
    for i in range(count):
        total += sum((i, 1, 2))
    return total


CASES = {
    "core.builtin.abs": (call_abs, 2080),
    "core.builtin.ascii": (call_ascii, 448),
    "core.builtin.bin": (call_bin, 450),
    "core.builtin.bool": (call_bool, 32),
    "core.builtin.chr": (call_chr, 32),
    "core.builtin.complex": (call_complex, 2080),
    "core.builtin.divmod": (call_divmod, 504),
    "core.builtin.float": (call_float, 384),
    "core.builtin.format": (call_format, 256),
    "core.builtin.hash": (call_hash, 2080),
    "core.builtin.hex": (call_hex, 240),
    "core.builtin.int": (call_int, 1280),
    "core.builtin.max": (call_max, 2080),
    "core.builtin.min": (call_min, 2016),
    "core.builtin.oct": (call_oct, 248),
    "core.builtin.ord": (call_ord, 4192),
    "core.builtin.pow": (call_pow, 2040),
    "core.builtin.repr": (call_repr, 246),
    "core.builtin.round": (call_round, 2048),
    "core.builtin.str": (call_str, 118),
    "core.builtin.sum": (call_sum, 2208),
}
