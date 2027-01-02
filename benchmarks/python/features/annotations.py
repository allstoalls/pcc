"""Runtime operations selected from the supported Python typing features.

The declarations run once at import. In particular, static_declarations
measures calls through the selected class body and reads of the annotated
mapping. It excludes parsing, type checking and evaluating annotations.
"""

import typing
from typing import (
    TYPE_CHECKING, Callable, Dict, FrozenSet, Generic, List, NamedTuple, Protocol, Sequence, Set, Tuple, TypeVar, cast,
    final, overload,
)


if TYPE_CHECKING:
    from typing import TypedDict

    class Payload(TypedDict):
        value: int
else:
    adjustment = 2


class Reader:
    if typing.TYPE_CHECKING:
        factor: int
    else:
        factor = 3

    def read(self, row: "Payload") -> int:
        return self.factor * row["value"] + adjustment


def static_declarations(count: int) -> int:
    total = 0
    reader = Reader()
    for i in range(count):
        total += reader.read({"value": i})
    return total


class Measure(Protocol):
    def value(self) -> int: ...

    def score(self) -> int:
        return self.value() + 4


class Structural:
    def __init__(self, amount):
        self.amount = amount

    def value(self) -> int:
        return self.amount

    def score(self) -> int:
        return 2 * self.value() + 1


class Inherited(Measure):
    def __init__(self, amount):
        self.amount = amount

    def value(self) -> int:
        return self.amount


def read_score(source: Measure) -> int:
    return source.score()


def protocol_annotations(count: int) -> int:
    total = 0
    for i in range(count):
        total += read_score(Structural(i)) + read_score(Inherited(i))
    return total


T = TypeVar("T")
U = TypeVar("U")


def aliases_and_unions(count: int) -> int:
    total = 0
    for i in range(count):
        template = dict[T, list[U]]
        applied = template[str, int]
        allowed = str | int | str | None
        if template.__parameters__ == (T, U) and applied.__origin__ is dict:
            total += i + 1
        total += applied.__args__ == (str, list[int])
        total += allowed == (int | None | str)
        total += isinstance(i, allowed)
        total += not isinstance(0.5, allowed)
        total += issubclass(bool, allowed)
    return total


class Samples(Sequence[int]):
    def __init__(self, value):
        self.items = (value, value + 1, value)

    def __getitem__(self, index):
        return self.items[index]

    def __len__(self):
        return len(self.items)


def abc_alias_bases(count: int) -> int:
    """Inspect the resolved alias base and use its inherited sequence mixins."""
    total = 0
    for i in range(count):
        row = Samples(i)
        if Samples.__bases__[0] is typing.get_origin(Sequence):
            if typing.get_args(Samples.__orig_bases__[0]) == (int,):
                total += row[0] + row.index(i + 1) + row.count(i)
    return total


class Hint:
    def __init__(self, events):
        self.events = events
        events.append(1)

    def __del__(self):
        self.events.append(3)


def operand(events, value):
    events.append(2)
    if value is None:
        raise ValueError("missing value")
    return value


def cast_operands(count: int) -> int:
    total = 0
    for i in range(count):
        events = []
        item = [i]
        result = typing.cast(Hint(events), operand(events, item))
        if result is item and events == [1, 2, 3]:
            total += result[0] + 1
        events.clear()
        try:
            cast(Hint(events), operand(events, None))
        except ValueError:
            total += events == [1, 2, 3]
    return total


class Pair(Generic[T, U]):
    def __init__(self, first, second):
        self.first = first
        self.second = second


def generic_runtime(count: int) -> int:
    total = 0
    for i in range(count):
        alias = Pair[int, T][str]
        pair = alias(i, "ok")
        if alias.__origin__ is Pair and alias.__args__ == (int, str):
            if Pair.__parameters__ == (T, U) and pair.__orig_class__ is alias:
                total += pair.first + len(pair.second)
    return total


class Point(NamedTuple):
    x: int
    y: int = 2

    def sum_fields(self):
        return self.x + self.y


def namedtuple_fields(count: int) -> int:
    total = 0
    for i in range(count):
        point = Point(x=i)
        x, y = point._replace(y=i + 3)
        total += point.sum_fields() + x + y
    return total


def container_sizes(rows: List, names: Dict, tags: Set, fixed: FrozenSet, pair: Tuple) -> int:
    rows.append(names["a"])
    tags.add(-1)
    return rows[-1] + len(rows) + len(tags) + len(fixed) + pair[1]


def bare_containers(count: int) -> int:
    total = 0
    for i in range(count):
        total += container_sizes([i], {"a": i}, {i}, frozenset((1, 2)), (0, 3))
    return total


class Window:
    def __init__(self, start):
        self.start = start

    def __getitem__(self, index):
        return self.start + index


def add_first(step: Callable, rows: Sequence, record: "Payload") -> int:
    return step(rows[1], record["value"])


def structural_imports(count: int) -> int:
    """Pass a list, a tuple and an own class where the hint is a bare Sequence."""
    total = 0
    for i in range(count):
        record = {"value": i}
        total += add_first(lambda a, b: a + b, [0, 1], record)
        total += add_first(max, (0, i), record)
        total += add_first(min, Window(i), record)
    return total


Words = set[str]
converters: tuple[type, ...] = (int, str)


def convert(kind: type, value):
    return kind(value)


def distinct(values: Words) -> int:
    return len(values)


def class_values(count: int) -> int:
    total = 0
    for i in range(count):
        number, text = converters
        total += convert(number, "3") + len(convert(text, 1234)) + number(i)
        total += number is int
        total += isinstance(i, converters)
        total += distinct({"a", text(5), "5"})
    return total


class Form(typing._Final, _root=True):
    def __init__(self, name):
        self._name = name

    @typing._tp_cache
    def __getitem__(self, parameters):
        return typing._GenericAlias(self, parameters)


Both = Form("Both")


def private_names(count: int) -> int:
    total = 0
    for i in range(count):
        alias = Both[int, str]
        total += Both[int, str] is alias
        total += isinstance(alias, typing._GenericAlias) + isinstance(typing.Optional, typing._SpecialForm)
        total += alias.__args__[0](i) + (typing._type_check(int, "one type") is int)
    return total


@overload
def pending(value: int) -> int: ...


def kept_decorators(count: int) -> int:
    """Run the two decorators on definitions that no other one replaces."""
    total = 0
    for i in range(count):
        @final
        def step(value):
            return value + 1

        total += step(i) + step.__final__
        try:
            pending(i)
        except NotImplementedError:
            total += 1
    return total


def made(base):
    class Made(base):
        if TYPE_CHECKING:
            missing = 1
        else:
            selected = 2
        if typing.TYPE_CHECKING:
            selected = 5

    return Made


def guarded_class_code(count: int) -> int:
    total = 0
    for i in range(count):
        row = made(Structural if i % 2 else Window)
        total += i + row.selected + (not hasattr(row, "missing"))
    return total


CASES = {
    "python.typing.static-declarations": (static_declarations, 6176),
    "python.typing.protocol-annotations": (protocol_annotations, 6368),
    "python.types.generic-alias-and-union": (aliases_and_unions, 2400),
    "python.typing.abc-alias-bases": (abc_alias_bases, 2208),
    "python.typing.cast-operands": (cast_operands, 2144),
    "python.typing.generic-runtime": (generic_runtime, 2144),
    "python.typing.namedtuple-fields": (namedtuple_fields, 6368),
    "python.typing.bare-container-aliases": (bare_containers, 2592),
    "python.typing.structural-imports": (structural_imports, 6112),
    "python.typing.class-values-and-container-aliases": (class_values, 2720),
    "python.typing.private-names": (private_names, 2272),
    "python.typing.decorators": (kept_decorators, 2208),
    "python.typing.type-checking-in-class-code": (guarded_class_code, 2208),
}
