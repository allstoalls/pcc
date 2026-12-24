"""A class whose base is a run-time value is made by that base's metaclass."""
import enum


class Recording(type):
    def __new__(mcls, name, bases, namespace, **keywords):
        print("new", name, bases, sorted(key for key in namespace if key[:2] != "__"), keywords)
        return super().__new__(mcls, name, bases, namespace)

    def __init__(cls, name, bases, namespace, **keywords):
        print("init", cls.__name__, len(bases), keywords)
        super().__init__(name, bases, namespace)


class Recorded(metaclass=Recording):
    first = 1


class Tagging(type):
    def __init__(cls, name, bases, namespace):
        super().__init__(name, bases, namespace)
        cls.tag = name.lower()


class Tagged(metaclass=Tagging):
    pass


def derive(base):
    class Derived(base):
        second = 2

        def total(self):
            return self.second + 1

    return Derived


def derive_twice(base):
    class Middle(base):
        third = 3

    class Last(Middle):
        fourth = 4

    return Last


made = derive(Recorded)
print(type(made), made.first, made.second, made().total())
last = derive_twice(Recorded)
print(type(last), last.third, last.fourth, [cls.__name__ for cls in last.__mro__])
print(type(derive(Tagged)), derive(Tagged).tag, derive_twice(Tagged).tag, derive(object)().total())

bases = [Recorded]


class Indexed(bases[0], option=5):
    value = 3


class Starred(*bases):
    value = 4


print(type(Indexed), type(Starred), Indexed.value + Starred.value)


def members(base):
    class Members(base):
        A = 1
        B = 2

    return Members


Plain = members(enum.Enum)
print(Plain, list(Plain), Plain(2) is Plain.B, Plain["A"].name)
Bits = members(enum.IntFlag)
print(list(Bits), Bits.A | Bits.B)
kinds = {"text": enum.StrEnum}


class Words(kinds["text"]):
    A = enum.auto()
    B = enum.auto()


print(list(Words), Words.A == "a")
