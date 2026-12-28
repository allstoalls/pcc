"""Expression evaluation, assignment and unpacking over ordinary Python values."""


def conditional(count: int) -> int:
    total = 0
    for i in range(count):
        total += -i if i % 3 == 0 else i + 2
    return total


def boolean_operands(count: int) -> int:
    total = 0
    for i in range(count):
        total += (i % 3 and i + 1) or 7
    return total


def short_circuit(count: int) -> int:
    total = 0
    for i in range(count):
        divisor = i % 4
        total += divisor != 0 and 12 // divisor
    return total


def logical_not(count: int) -> int:
    total = 0
    for i in range(count):
        total += not (i % 4)
    return total


def chained_compare(count: int) -> int:
    total = 0
    for i in range(count):
        total += 0 < i % 6 <= 3
    return total


def assign_expression(count: int) -> int:
    total = 0
    for i in range(count):
        if (remainder := i % 5) > 1:
            total += remainder
        else:
            total += 7
    return total


def identity(count: int) -> int:
    total = 0
    values = (None, False, 0, "")
    for i in range(count):
        total += values[i % 4] is not None
    return total


def negative_membership(count: int) -> int:
    total = 0
    for i in range(count):
        total += i % 5 not in (0, 3, 4)
    return total


def unary_ops(count: int) -> int:
    total = 0
    for i in range(count):
        total += (+i) - (~i) + (-i)
    return total


def bitwise_ops(count: int) -> int:
    total = 0
    for i in range(count):
        total += ((i & 7) ^ 5) | 8
    return total


def signed_shift(count: int) -> int:
    total = 0
    for i in range(count):
        total += i + ((-i << 1) >> 3)
    return total


def integer_power(count: int) -> int:
    total = 0
    for i in range(count):
        total += (i % 7) ** 3
    return total


def true_division(count: int) -> int:
    total = 0.0
    for i in range(count):
        total += (i + 1) / 2
    return int(total)


def floor_division(count: int) -> int:
    total = 0
    for i in range(count):
        total += -i // 5
    return total


def modulo(count: int) -> int:
    total = 0
    for i in range(count):
        total += i % -5
    return total


def chained_assignment(count: int) -> int:
    total = 0
    for i in range(count):
        left = right = i + 1
        total += left + right
    return total


def parallel_assignment(count: int) -> int:
    total = 0
    left, right = 2, 5
    for _ in range(count):
        left, right = right, left
        total += left
    return total


def nested_unpack(count: int) -> int:
    total = 0
    for i in range(count):
        value, (left, right) = i, (3, 4)
        total += value + left * right
    return total


def list_unpack(count: int) -> int:
    total = 0
    pair = (2, 3)
    for i in range(count):
        items = [i, *pair, 7]
        total += items[0] + items[1] + items[2] + items[3]
    return total


def filtered_nested(count: int) -> int:
    total = 0
    for i in range(count):
        total += sum([x + y for x in (i, i + 1) for y in (1, 2) if (x + y) & 1])
    return total


def repr_format(count: int) -> int:
    total = 0
    for i in range(count):
        total += len(f"{i!r:>2}")
    return total


CASES = {
    "core.expression.conditional": (conditional, 714),
    "core.expression.boolean-operands": (boolean_operands, 1519),
    "core.expression.short-circuit": (short_circuit, 352),
    "core.expression.not": (logical_not, 16),
    "core.expression.chained-comparison": (chained_compare, 33),
    "core.expression.walrus": (assign_expression, 295),
    "core.expression.identity": (identity, 48),
    "core.expression.not-in": (negative_membership, 26),
    "core.expression.unary": (unary_ops, 2080),
    "core.expression.bitwise": (bitwise_ops, 736),
    "core.expression.signed-shifts": (signed_shift, 1488),
    "core.expression.power": (integer_power, 3969),
    "core.expression.true-division": (true_division, 1040),
    "core.expression.floor-division": (floor_division, -429),
    "core.expression.modulo": (modulo, -129),
    "core.assignment.chained": (chained_assignment, 4160),
    "core.assignment.parallel": (parallel_assignment, 224),
    "core.assignment.nested": (nested_unpack, 2784),
    "core.expression.list-unpacking": (list_unpack, 2784),
    "core.comprehension.nested-filter": (filtered_nested, 4288),
    "core.expression.repr-format": (repr_format, 128),
}
