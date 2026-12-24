# __new__ that returns an instance of a derived class: that class's __init__ runs.
class Base:
    def __new__(cls, *args, **kwargs):
        if cls is Base:
            cls = Derived
        return object.__new__(cls)

    def __init__(self, *args):
        self.args = args


class Derived(Base):
    pass


class Slots:
    __slots__ = ("args", "other")

    def __new__(cls, *args, **kwargs):
        if cls is Slots:
            cls = DerivedSlots
        return object.__new__(cls)

    def __init__(self, *args):
        self.args = args


class DerivedSlots(Slots):
    __slots__ = ()


def make(cls, *arguments, **keywords):
    value = cls(*arguments, **keywords)
    return type(value).__name__, value.args


print(make(Base, 1), make(Derived, 2), make(Slots, 3), make(DerivedSlots, 4))
print(Base(1).args, Slots(2).args, Derived(3).args)
print([type(c).__name__ for c in map(Base, [1])], [c.args for c in map(Slots, [1])])


class Exact:
    def __new__(cls, value):
        return object.__new__(Other if value < 0 else cls)

    def __init__(self, value):
        self.seen = "Exact", value


class Other(Exact):
    def __init__(self, value):
        self.seen = "Other", value


class Foreign:
    def __new__(cls, value):
        return object.__new__(Exact)

    def __init__(self, value):
        self.seen = "never"


for cls in (Exact, Other, Foreign):
    for value in (1, -1):
        made = cls(value)
        print(cls.__name__, type(made).__name__, getattr(made, "seen", None))


print(type(Exact(3)).__name__, Exact(3).seen, Exact(-3).seen)
value = -4
print(type(Exact(value)).__name__, Exact(value).seen)
