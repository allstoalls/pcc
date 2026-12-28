"""Calls through a class value with both allocation and initialization hooks."""


class Reading:
    def __new__(cls, count, unit=1):
        return object.__new__(cls)

    def __init__(self, count, unit=1):
        self.value = count * unit


class Scaled(Reading):
    pass


class Unboxed:
    def __new__(cls, value):
        return value

    def __init__(self, value):
        raise AssertionError("foreign result was initialized")


def _positional(factory, count: int) -> int:
    total = 0
    for i in range(count):
        total += factory(i, 2).value
    return total


def _keywords(factory, count: int) -> int:
    total = 0
    for i in range(count):
        total += factory(i, unit=3).value
    return total


def _foreign(factory, count: int) -> int:
    total = 0
    for i in range(count):
        total += factory(i + 1)
    return total


def positional(count: int) -> int:
    return _positional(Reading, count)


def keywords(count: int) -> int:
    return _keywords(Scaled, count)


def foreign(count: int) -> int:
    return _foreign(Unboxed, count)


CASES = {
    "core.call.constructor-positional": (positional, 4032),
    "core.call.constructor-keywords": (keywords, 6048),
    "core.call.constructor-foreign-result": (foreign, 2080),
}
