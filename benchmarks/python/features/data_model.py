"""Steady-state Python object protocols and bounded collection mutations."""


class Scale:
    def __get__(self, instance, owner):
        if instance is None:
            return self
        return instance.units + 1

    def __set__(self, instance, value):
        instance.units = value * 2


class Reading:
    scaled = Scale()

    @property
    def amount(self):
        return self.units + 2

    @amount.setter
    def amount(self, value):
        self.units = value * 3


def descriptor(count: int) -> int:
    reading = Reading()
    total = 0
    for i in range(count):
        reading.scaled = i
        total += reading.scaled
    return total


def property_access(count: int) -> int:
    reading = Reading()
    total = 0
    for i in range(count):
        reading.amount = i
        total += reading.amount
    return total


def dynamic_attributes(count: int) -> int:
    reading = Reading()
    names = ("left", "right")
    total = 0
    for i in range(count):
        name = names[i & 1]
        setattr(reading, name, i + 1)
        total += getattr(reading, name)
        delattr(reading, name)
        total += getattr(reading, name, 3)
    return total


class Defaults:
    def __getattr__(self, name):
        return self.base + len(name)


def missing_attribute(count: int) -> int:
    obj = Defaults()
    total = 0
    for i in range(count):
        obj.base = i
        total += obj.price
    return total


class Point:
    __slots__ = ("x", "y")


def slots(count: int) -> int:
    point = Point()
    point.y = 3
    total = 0
    for i in range(count):
        point.x = i
        total += point.x + point.y
    return total


class Base:
    def score(self, value):
        return 2 * value


class Child(Base):
    def score(self, value):
        return super().score(value) + 3


def super_method(count: int) -> int:
    child = Child()
    total = 0
    for i in range(count):
        total += child.score(i)
    return total


# Keep the receiver, base implementation and argument sequence identical.
# Each variant moves one more operation out of the loop.
def super_explicit(count: int) -> int:
    child = Child()
    total = 0
    for i in range(count):
        total += super(Child, child).score(i)
    return total


def super_proxy(count: int) -> int:
    child = Child()
    proxy = super(Child, child)
    total = 0
    for i in range(count):
        total += proxy.score(i)
    return total


def super_bound(count: int) -> int:
    child = Child()
    score = super(Child, child).score
    total = 0
    for i in range(count):
        total += score(i)
    return total


class Scope:
    def __enter__(self):
        self.value += 1
        return self.value

    def __exit__(self, kind, error, traceback):
        if kind is ValueError:
            self.value += 5
            return True
        self.value += 3
        return False


def context_exit(count: int) -> int:
    scope = Scope()
    total = 0
    for i in range(count):
        scope.value = i
        with scope as entered:
            total += entered
        total += scope.value
    return total


def context_suppress(count: int) -> int:
    scope = Scope()
    total = 0
    for i in range(count):
        scope.value = i
        with scope as entered:
            total += entered
            raise ValueError(i)
        total += scope.value
    return total


class Counter:
    def __init__(self, limit):
        self.limit = limit
        self.value = 0

    def __iter__(self):
        return self

    def __next__(self):
        if self.value >= self.limit:
            raise StopIteration
        self.value += 1
        return self.value


def iterator(count: int) -> int:
    total = 0
    for value in Counter(count):
        total += value
    return total


def replies():
    value = yield 0
    while True:
        value = yield value + 2


def delegate():
    yield from replies()


def exchange(stream, count):
    next(stream)
    total = 0
    for i in range(count):
        total += stream.send(i)
    stream.close()
    return total


def generator_send(count: int) -> int:
    return exchange(replies(), count)


def delegated_send(count: int) -> int:
    return exchange(delegate(), count)


class Key:
    def __init__(self, value):
        self.value = value

    def __hash__(self):
        return self.value

    def __eq__(self, other):
        return self.value == other.value

    def __lt__(self, other):
        return self.value < other.value

    def __index__(self):
        return self.value

    def __bool__(self):
        return self.value != 0


def equal_key_lookup(count: int) -> int:
    table = {Key(0): 2, Key(1): 5}
    probes = (Key(0), Key(1))
    total = 0
    for i in range(count):
        total += table[probes[i & 1]]
    return total


def rich_compare(count: int) -> int:
    current = Key(0)
    pivot = Key(2)
    total = 0
    for i in range(count):
        current.value = i & 3
        if current < pivot:
            total += i + 1
        else:
            total += i + 4
    return total


def index_key(count: int) -> int:
    position = Key(0)
    values = [9, 4]
    total = 0
    for i in range(count):
        position.value = -1 - (i & 1)
        total += values[position]
    return total


def truth_test(count: int) -> int:
    key = Key(0)
    total = 0
    for i in range(count):
        key.value = i & 1
        if key:
            total += i + 3
        else:
            total += i + 1
    return total


class Offset:
    def __init__(self, value):
        self.value = value

    def __call__(self, other):
        return other * self.value + 1

    def __radd__(self, other):
        return other + self.value

    def __iadd__(self, other):
        self.value += other
        return self


def callable_instance(count: int) -> int:
    scale = Offset(4)
    total = 0
    for i in range(count):
        total += scale(i)
    return total


def reflected_add(count: int) -> int:
    offset = Offset(5)
    total = 0
    for i in range(count):
        total += i + offset
    return total


def inplace_add(count: int) -> int:
    offset = Offset(0)
    alias = offset
    total = 0
    for i in range(count):
        offset += 2
        total += alias.value
    return total


class Pair:
    def __init__(self):
        self.items = [2, 5]

    def __setitem__(self, index, value):
        self.items[index] = value + 1

    def __getitem__(self, index):
        return self.items[index] * 2

    def __contains__(self, value):
        return value in self.items


def item_access(count: int) -> int:
    pair = Pair()
    total = 0
    for i in range(count):
        index = i & 1
        pair[index] = i
        total += pair[index]
    return total


def membership(count: int) -> int:
    pair = Pair()
    total = 0
    for i in range(count):
        if i % 6 in pair:
            total += i + 4
        else:
            total += i + 1
    return total


def self_slice(count: int) -> int:
    total = 0
    for i in range(count):
        values = [i, i + 1, i + 2]
        alias = values
        values[1:2] = values
        total += alias[1] + 2 * alias[2] + 3 * alias[3] + alias[4]
    return total


def extended_slice(count: int) -> int:
    values = [0, 3, 0, 7]
    total = 0
    for i in range(count):
        values[2::-2] = (i, i + 1)
        total += values[0] * 2 + values[1] + values[2]
    return total


def dictionary_defaults(count: int) -> int:
    table = {}
    total = 0
    for i in range(count):
        key = i & 1
        table.setdefault(key, i + 1)
        total += table.setdefault(key, -1) + table.pop(key)
    return total


def dictionary_union(count: int) -> int:
    left = {"x": 2, "y": 3}
    total = 0
    for i in range(count):
        merged = left | {"y": i, "z": i + 1}
        total += merged["x"] + merged["y"] + merged["z"] + left["y"]
    return total


def set_intersection(count: int) -> int:
    selected = {1, 2, 3}
    total = 0
    for i in range(count):
        first = i & 3
        common = selected & {first, first + 1}
        total += len(common)
    return total


CASES = {
    "core.data-model.descriptor": (descriptor, 4096),
    "core.data-model.property-access": (property_access, 6176),
    "core.data-model.dynamic-attributes": (dynamic_attributes, 2272),
    "core.data-model.missing-attribute": (missing_attribute, 2336),
    "core.data-model.slots": (slots, 2208),
    "core.data-model.super-method": (super_method, 4224),
    "core.data-model.super-explicit": (super_explicit, 4032),
    "core.data-model.super-proxy": (super_proxy, 4032),
    "core.data-model.super-bound": (super_bound, 4032),
    "core.data-model.context-exit": (context_exit, 4352),
    "core.data-model.context-suppress": (context_suppress, 4480),
    "core.data-model.iterator": (iterator, 2080),
    "core.data-model.generator-send": (generator_send, 2144),
    "core.data-model.delegated-send": (delegated_send, 2144),
    "core.data-model.equal-key-lookup": (equal_key_lookup, 224),
    "core.data-model.rich-compare": (rich_compare, 2176),
    "core.data-model.index-key": (index_key, 416),
    "core.data-model.truth-test": (truth_test, 2144),
    "core.data-model.callable-instance": (callable_instance, 8128),
    "core.data-model.reflected-add": (reflected_add, 2336),
    "core.data-model.inplace-add": (inplace_add, 4160),
    "core.data-model.item-access": (item_access, 4160),
    "core.data-model.membership": (membership, 2143),
    "core.data-model.self-slice": (self_slice, 14752),
    "core.data-model.extended-slice": (extended_slice, 6368),
    "core.data-model.dictionary-defaults": (dictionary_defaults, 4160),
    "core.data-model.dictionary-union": (dictionary_union, 4416),
    "core.data-model.set-intersection": (set_intersection, 96),
}
