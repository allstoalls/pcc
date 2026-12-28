"""Object identity, introspection, descriptors and attribute access."""

class Base:
    def read(self, value):
        return value + 1


class Row(Base):
    def __init__(self, value):
        self.value = value


def increment(value):
    return value + 1


def read(row):
    return row.value


def call_callable(count: int) -> int:
    total = 0
    values = (increment, 3)
    for i in range(count):
        total += callable(values[i & 1])
    return total


def call_classmethod(count: int) -> int:
    total = 0
    for i in range(count):
        method = classmethod(read)
        total += method.__func__ is read
    return total


def call_delattr(count: int) -> int:
    total = 0
    row = Row(0)
    for i in range(count):
        row.value = i
        delattr(row, "value")
        total += not hasattr(row, "value")
    return total


def call_dir(count: int) -> int:
    total = 0
    row = Row(0)
    for i in range(count):
        total += "value" in dir(row)
    return total


def call_getattr(count: int) -> int:
    total = 0
    row = Row(7)
    for i in range(count):
        total += getattr(row, "value")
    return total


def call_hasattr(count: int) -> int:
    total = 0
    row = Row(7)
    for i in range(count):
        total += hasattr(row, "value")
    return total


def call_id(count: int) -> int:
    total = 0
    values = (Row(3), Row(3))
    for i in range(count):
        total += id(values[i & 1]) != id(values[(i + 1) & 1])
    return total


def call_isinstance(count: int) -> int:
    total = 0
    values = (Row(3), 3)
    for i in range(count):
        total += isinstance(values[i & 1], Base)
    return total


def call_issubclass(count: int) -> int:
    total = 0
    types = (Row, int)
    for i in range(count):
        total += issubclass(types[i & 1], Base)
    return total


def call_object(count: int) -> int:
    total = 0
    previous = None
    for i in range(count):
        current = object()
        total += current is not previous
        previous = current
    return total


def call_property(count: int) -> int:
    total = 0
    for i in range(count):
        item = property(read)
        total += item.fget is read
    return total


def call_sentinel(count: int) -> int:
    total = 0
    for i in range(count):
        item = sentinel("BUSY")
        total += item.__name__ == "BUSY"
    return total


def call_setattr(count: int) -> int:
    total = 0
    row = Row(0)
    for i in range(count):
        setattr(row, "value", i)
        total += row.value
    return total


def call_staticmethod(count: int) -> int:
    total = 0
    for i in range(count):
        method = staticmethod(increment)
        total += method(i)
    return total


def call_super(count: int) -> int:
    total = 0
    row = Row(0)
    for i in range(count):
        total += super(Row, row).read(i)
    return total


def call_type(count: int) -> int:
    total = 0
    values = (Row(3), 3)
    for i in range(count):
        total += type(values[i & 1]) is Row
    return total


def call_vars(count: int) -> int:
    total = 0
    row = Row(5)
    for i in range(count):
        total += vars(row)["value"]
    return total


CASES = {
    "core.builtin.callable": (call_callable, 32),
    "core.builtin.classmethod": (call_classmethod, 64),
    "core.builtin.delattr": (call_delattr, 64),
    "core.builtin.dir": (call_dir, 64),
    "core.builtin.getattr": (call_getattr, 448),
    "core.builtin.hasattr": (call_hasattr, 64),
    "core.builtin.id": (call_id, 64),
    "core.builtin.isinstance": (call_isinstance, 32),
    "core.builtin.issubclass": (call_issubclass, 32),
    "core.builtin.object": (call_object, 64),
    "core.builtin.property": (call_property, 64),
    "core.builtin.sentinel": (call_sentinel, 64),
    "core.builtin.setattr": (call_setattr, 2016),
    "core.builtin.staticmethod": (call_staticmethod, 2080),
    "core.builtin.super": (call_super, 2080),
    "core.builtin.type": (call_type, 32),
    "core.builtin.vars": (call_vars, 320),
}
