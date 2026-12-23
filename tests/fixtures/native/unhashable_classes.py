"""``__eq__`` without ``__hash__``, ``__hash__ = None``, and hashes of frozensets."""


def equal(self, other):
    return True


def show(cls):
    try:
        result = "hash" if hash(cls()) is not None else ""
    except TypeError as error:
        result = str(error)
    print(cls.__name__, "__hash__" in vars(cls), cls.__hash__ is None, result)


class Defines:
    def __eq__(self, other):
        return True


class Inherits(Defines):
    pass


class Restores(Defines):
    __hash__ = object.__hash__


class Number(int):
    def __eq__(self, other):
        return True


class Assigned:
    __eq__ = equal


class Meta(type):
    pass


Made = type("Made", (), {"__eq__": equal})
Both = type("Both", (), {"__eq__": equal, "__hash__": lambda self: 3})
Refuses = type("Refuses", (), {"__hash__": None})
Managed = Meta("Managed", (), {"__eq__": equal})


class Plain:
    pass


for cls in (Defines, Inherits, Restores, Number, Assigned, Made, Both, Refuses, Managed, Plain):
    show(cls)
Defines.__hash__ = lambda self: 7
show(Defines)
show(Inherits)
Defines.__hash__ = None
Plain.__hash__ = None
show(Defines)
show(Inherits)
show(Plain)
del Defines.__hash__
show(Defines)
try:
    print({Number(1): 1})
except TypeError as error:
    print(error)


class Raises:
    def __hash__(self):
        raise ValueError("asked")


def is_missing(value):
    return hash(value) is None


try:
    print(is_missing(Raises()))
except ValueError as error:
    print(error)

print(hash(frozenset("abc")) == hash(frozenset("cba")), hash(frozenset([1, 2 ** 40])) == hash(frozenset([2 ** 40, 1])))
print({frozenset("ab"): 1}[frozenset("ba")], len({frozenset(("x", 2.5)), frozenset((2.5, "x"))}))
