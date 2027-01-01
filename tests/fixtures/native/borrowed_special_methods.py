"""An operation on ``self`` in a function that another class has borrowed."""


class Lender:
    size = 4

    def __len__(self) -> int:
        return 4

    def __getitem__(self, key):
        return "lender", key

    def __neg__(self):
        return "lender neg"

    def __invert__(self):
        return 4

    def __abs__(self):
        return 4.5

    def __eq__(self, other):
        return True

    def __lt__(self, other: int) -> bool:
        return self.size < other

    def __gt__(self, other):
        return NotImplemented

    def __add__(self, other):
        return NotImplemented

    def __contains__(self, item) -> bool:
        return True

    def length(self):
        return len(self)

    def item(self):
        return self[1]

    def nested(self):
        return self[self[len(self)]]

    def unary(self):
        return -self, ~self, abs(self)

    def compared(self):
        return self == 1, self != 1, self < 5

    def branched(self):
        return "less" if self < 5 else "not less"

    def reflected(self, other):
        return self > other, self + other

    def holds(self):
        return 5 in self

    def explicit(self):
        return self.__len__(), self.__getitem__(3)

    def discarded(self):
        -self
        self[1]
        return len(self)

    def produced(self):
        yield len(self)
        yield self[2]
        yield -self

    def captured(self):
        return (lambda: (len(self), self[2], -self))()

    def starred(self):
        return [*self]

    def starred_twice(self):
        return 0, *self, *(1, 2)


class Child(Lender):
    size = 6


class Borrower:
    size = 7

    def __len__(self):
        return 7

    def __getitem__(self, key):
        if type(key) is int and key > 9:
            raise IndexError(key)
        return "borrower", key

    def __neg__(self):
        return [7]

    def __invert__(self):
        return "borrower invert"

    def __abs__(self):
        return "borrower abs"

    def __eq__(self, other):
        return "borrower eq"

    def __lt__(self, other):
        return other == 5

    def __gt__(self, other):
        return "borrower gt"

    def __add__(self, other):
        return "borrower add"

    def __contains__(self, item):
        return False


class Reflected:
    def __radd__(self, other):
        return "radd of " + type(other).__name__

    def __lt__(self, other):
        return "lt of " + type(other).__name__


class Nothing:
    """No operation but the ones of every object."""


NAMES = (
    "length", "item", "nested", "unary", "compared", "branched", "holds", "explicit", "discarded", "captured",
    "starred", "starred_twice",
)
for name in NAMES + ("reflected", "produced"):
    setattr(Borrower, name, getattr(Lender, name))


def attempt(label, function, *args):
    try:
        print(label, function(*args))
    except (IndexError, TypeError) as error:
        print(label, type(error).__name__, error)


def main():
    for turn in range(2):
        for value in (Lender(), Child(), Borrower()):
            for name in NAMES:
                if name.startswith("starred") and not isinstance(value, Borrower):
                    continue
                attempt(type(value).__name__ + " " + name, getattr(value, name))
            attempt("reflected", value.reflected, Reflected())
            attempt("reflected", value.reflected, None)
            attempt("produced", lambda: list(value.produced()))
    for value in (Nothing(), 3, None, "text", [1, 2, 3, 4, 5]):
        for name in NAMES:
            if name not in ("explicit",):
                attempt(type(value).__name__ + " " + name, getattr(Lender, name), value)


main()
