"""Class feature cases. Each operation returns an integer over all rounds."""

import abc
from abc import ABC, ABCMeta, abstractmethod
from dataclasses import dataclass, field

import class_support
from class_support import Origin as ImportedOrigin


class Scores(list):
    def append(self, value):
        super().append(value + 1)


class Tags(set):
    def add(self, value):
        super().add(value + 2)


class FrozenTags(frozenset):
    pass


def container_bases(count: int) -> int:
    total = 0
    for i in range(count):
        scores = Scores([i])
        scores.append(i)
        tags = Tags([i])
        tags.add(i)
        copied = scores + [i + 3]
        merged = tags | {i + 3}
        frozen = FrozenTags([i]) | {i + 4}
        if type(copied) is list and type(merged) is set and type(frozen) is frozenset:
            total += copied[1] + len(merged) + len(frozen)
    return total


class ImportedChild(ImportedOrigin):
    def __init__(self, value):
        super().__init__(value, step=3)
        self.original = value


def imported_super_init(count: int) -> int:
    """Exercise the closed-world sibling initializer only.

    The unresolved standalone import diagnostic and CPython bridge require
    separate compiler checks.
    """
    total = 0
    for i in range(count):
        item = ImportedChild(i)
        total += item.original + item.read()
    return total


class First:
    def score(self, value):
        return value + 1


class Second:
    def score(self, value):
        return value + 2


def choose_base(value):
    return Second if value % 2 else First


Selected = choose_base(0)


class ByName(Selected):
    def score(self, value):
        return super().score(value) + 1


def runtime_bases(count: int) -> int:
    total = 0
    for i in range(count):
        class ByCall(choose_base(i)):
            pass

        total += ByName().score(i) + ByCall().score(i)
    return total


class Origin:
    """An unrelated class with the same name as the imported base."""


class QualifiedChild(class_support.Origin):
    pass


def make_child(value) -> class_support.Origin:
    return QualifiedChild(value, step=4)


def qualified_factories(count: int) -> int:
    total = 0
    for i in range(count):
        item = make_child(i)
        if isinstance(item, class_support.Origin) and not isinstance(item, Origin):
            total += item.read()
    return total


def published_bases(count: int) -> int:
    total = 0
    for i in range(count):
        class Client(class_support.Published):
            pass

        if Client.__bases__[0] is class_support.Origin:
            total += Client(i).read() + 1
    return total


@dataclass(eq=False, repr=False)
class Token:
    value: int


@dataclass(frozen=True)
class Key:
    value: int


@dataclass(unsafe_hash=True)
class Hashable:
    value: int


@dataclass
class Mutable:
    value: int


@dataclass
class CustomHash:
    value: int

    def __hash__(self):
        return self.value + 1


def dataclass_options(count: int) -> int:
    total = 0
    for i in range(count):
        token = Token(i)
        key = Key(i)
        total += hash(CustomHash(i))
        total += token != Token(i)
        total += repr(token).startswith("<")
        total += key == Key(i)
        total += hash(key) == hash(Key(i))
        total += hash(Hashable(i)) == hash(Hashable(i))
        total += Mutable.__hash__ is None
    return total


def field_hash_options(count: int) -> int:
    total = 0
    for i in range(count):
        @dataclass(frozen=True)
        class Entry:
            key: int
            note: int = field(default=0, hash=i < 0)

        total += i + (hash(Entry(i, 1)) == hash(Entry(i, 2))) + (Entry(i, 1) != Entry(i, 2))
    return total


class Metric(ABC):
    @property
    @abstractmethod
    def score(self):
        pass


class Reading(Metric):
    def __init__(self, value):
        self.value = value

    @property
    def score(self):
        return self.value + 5


def abstract_classes(count: int) -> int:
    total = 0
    for i in range(count):
        try:
            Metric()
        except TypeError:
            if Metric.__abstractmethods__ == frozenset(("score",)) and not Reading.__abstractmethods__:
                total += Reading(i).score
    return total


class ReadingMeta(ABCMeta):
    pass


class Instrument(metaclass=ReadingMeta):
    pass


def abcmeta_values(count: int) -> int:
    total = 0
    for i in range(count):
        from abc import ABCMeta as LocalMeta

        if LocalMeta is abc.ABCMeta and LocalMeta is type(Reading):
            if type(Instrument) is ReadingMeta and issubclass(ReadingMeta, LocalMeta):
                total += i + 2
    return total


def pending(value):
    return value + 2


def abstract_decorator(count: int) -> int:
    total = 0
    mark = abstractmethod
    for i in range(count):
        method = mark(pending)
        if method is pending and method.__isabstractmethod__:
            total += method(i)
    return total


class Plain:
    pass


def subscription_error(count: int) -> int:
    total = 0
    for i in range(count):
        try:
            class Rejected(Plain[i]):
                pass
        except TypeError as error:
            if str(error) == "type 'Plain' is not subscriptable":
                total += i + 1
    return total


def subscripted_bases(count: int) -> int:
    total = 0
    for i in range(count):
        class Batch(list[int]):
            pass

        row = Batch([i])
        row.append(i + 2)
        if Batch.__bases__[0] is list and Batch.__orig_bases__[0] == list[int] and isinstance(row, list):
            total += row[1]
    return total


class Score:
    def __set_name__(self, owner, name):
        self.width = len(name)

    def __get__(self, obj, owner):
        if obj is None:
            return self
        return obj.stored

    def __set__(self, obj, value):
        obj.stored = value + self.width


class Hooked:
    def __init_subclass__(cls):
        cls.width = cls.score.width + 1

    def __class_getitem__(cls, key):
        return key + cls.width


def class_hooks(count: int) -> int:
    total = 0
    for i in range(count):
        class Row(Hooked):
            score = Score()

        row = Row()
        row.score = i
        total += row.score + Row[i]
    return total


class Doubled:
    def __get__(self, obj, owner):
        return self if obj is None else 2 * obj.amount


class Annotated:
    width: int = Doubled()
    amount: int = None

    def __init__(self, amount):
        self.amount = amount


def annotated_defaults(count: int) -> int:
    total = 0
    for i in range(count):
        item = Annotated(i)
        total += item.width + (type(Annotated.width) is Doubled) + (Annotated.amount is None)
    return total


class Preparing(type):
    @classmethod
    def __prepare__(metacls, name, bases, **options):
        return {"base": options["base"]}

    def __new__(metacls, name, bases, namespace, **options):
        return super().__new__(metacls, name, bases, namespace)

    def __init__(cls, name, bases, namespace, **options):
        super().__init__(name, bases, namespace)


def prepared_namespaces(count: int) -> int:
    total = 0
    for i in range(count):
        class Row(metaclass=Preparing, base=i):
            total = base + 2

        total += Row.total + Row.base
    return total


def _index(self):
    return self.amount % 2


def _round(self, digits=0):
    return self.amount + digits


Number = type("Number", (), {"__index__": _index, "__round__": _round})


class Defaults(dict):
    pass


def _missing(self, key):
    return key + 4


Defaults.__missing__ = _missing


def namespace_methods(count: int) -> int:
    total = 0
    defaults = Defaults()
    for i in range(count):
        number = Number()
        number.amount = i
        total += [i + 1, i + 2][number] + round(number, 3) + defaults[i]
    return total


class Increment(int):
    def __new__(cls, value):
        return super().__new__(cls, value + 1)

    def __add__(self, other):
        return super().__add__(other) + 2


class HalfStep(float):
    def __new__(cls, value):
        return super().__new__(cls, value + 0.5)


def number_subclasses(count: int) -> int:
    total = 0
    for i in range(count):
        step = Increment(i)
        half = HalfStep(i)
        total += (step + 3) + int(2 * half)
    return total


class Word(bytes):
    def __new__(cls, value):
        return super().__new__(cls, value)

    def find(self, part):
        return super().find(part) + 1


def bytes_subclasses(count: int) -> int:
    total = 0
    for i in range(count):
        word = Word(b"abc" if i % 2 else b"ab")
        joined = word + b"!"
        if type(joined) is bytes and joined[0] == word[0]:
            total += i + word.find(b"b") + len(joined)
    return total


class Phasor(complex):
    def turned(self):
        return self * 1j


def complex_subclasses(count: int) -> int:
    total = 0
    for i in range(count):
        value = Phasor(i, 2)
        value.label = 3
        total += int(value.real) + int(value.turned().imag) + value.label
        total += isinstance(value, complex) + (type(value.conjugate()) is complex)
        total += int(abs(Phasor(3, 4)))
    return total


class Calculator:
    def __init__(self):
        self.calls = 0

    def add(self, left, right=2, *, extra=3):
        self.calls += 1
        return left + right + extra


class Forwarder(Calculator):
    def packed(self, args, kwargs):
        return super().add(*args, **kwargs)

    def literal(self, value):
        return super().add(*(value, 3), **{"extra": 5})


def super_unpack(count: int) -> int:
    total = 0
    for i in range(count):
        item = Forwarder()
        total += item.packed((i,), {"extra": 4}) + item.literal(i) + item.calls
    return total


class Methods:
    @staticmethod
    def combine(*, left: int, right: int) -> int:
        return left + right

    def scale(self, value: int, *, factor: int) -> int:
        return value * factor


def keyword_methods(count: int) -> int:
    total = 0
    item = Methods()
    for i in range(count):
        total += Methods.combine(right=2, left=i)
        total += item.scale(i, factor=2)
        total += Methods.scale(item, i, **{"factor": 3})
    return total


class Prepared:
    def __new__(cls, value):
        return object.__new__(cls).prepare(value)

    def prepare(self, value):
        if value < 0:
            raise ValueError("negative value")
        self.value = value + 1
        return self


class Inherited(Prepared):
    pass


def new_owner(count: int) -> int:
    total = 0
    for i in range(count):
        item = Inherited(i)
        try:
            Inherited(-1)
        except ValueError:
            if type(item) is Inherited:
                total += item.value
    return total


CASES = {
    "python.classes.list-set-bases": (container_bases, 2400),
    "python.classes.cpython-import-super-init": (imported_super_init, 4224),
    "python.classes.module-runtime-bases": (runtime_bases, 4256),
    "python.classes.qualified-base-factories": (qualified_factories, 2272),
    "python.classes.imported-runtime-attributes": (published_bases, 2080),
    "python.dataclasses.eq-repr-hash-options": (dataclass_options, 2464),
    "python.dataclasses.field-hash-expression": (field_hash_options, 2144),
    "python.classes.annotated-default-objects": (annotated_defaults, 4160),
    "python.classes.metaclass-preparation": (prepared_namespaces, 4160),
    "python.classes.abstract-base-classes": (abstract_classes, 2336),
    "python.abc.abcmeta-values": (abcmeta_values, 2144),
    "python.abc.decorator-values": (abstract_decorator, 2144),
    "python.classes.subscripted-bases": (subscripted_bases, 2144),
    "python.classes.subscripted-bases-unlowered": (subscription_error, 2080),
    "python.classes.init-subclass-and-class-getitem": (class_hooks, 4736),
    "python.classes.namespace-special-methods": (namespace_methods, 6592),
    "python.classes.int-float-subclasses": (number_subclasses, 6496),
    "python.classes.bytes-subclasses": (bytes_subclasses, 2368),
    "python.classes.complex-subclasses": (complex_subclasses, 4672),
    "python.super.unpack": (super_unpack, 5056),
    "python.calls.keyword-only-methods": (keyword_methods, 12224),
    "python.calls.new-owner": (new_owner, 2080),
}
