"""Use the operator protocol and split exception groups in Python."""


class Row:
    def __init__(self, a, b):
        self.a = a
        self.b = b

    def __matmul__(self, other):
        return self.a * other.a + self.b * other.b


def product(count: int) -> int:
    row = Row(3, 4)
    columns = (Row(2, 3), Row(7, 1))
    total = 0
    for i in range(count):
        total += row @ columns[i & 1]
    return total


def split_errors(count: int) -> int:
    total = 0
    for i in range(count):
        try:
            raise ExceptionGroup("two", [KeyError(i), ValueError(i + 1)])
        except* ValueError as wrong:
            total += wrong.exceptions[0].args[0]
        except* KeyError as missing:
            total += len(missing.exceptions)
    return total


CASES = {
    "core.operator.matrix-product": (product, 1376),
    "core.exception.except-star": (split_errors, 2144),
}
