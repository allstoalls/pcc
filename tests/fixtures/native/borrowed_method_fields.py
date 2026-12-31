"""Methods that run on an object of a class that has nothing to do with theirs."""
import dataclasses
import functools
import types


class Lender:
    kind = "lender"

    def __init__(self):
        self.first = 1
        self.count = 0
        self.ratio = 0.5
        self.ready = False
        self.names = []

    def show(self):
        return self.first, self.count

    def mark(self):
        self.ready = True
        return self.ready

    def add(self, amount: int):
        self.count += amount
        self.count = self.count * 2 + 1
        return self.count

    def scale(self):
        self.ratio = self.ratio * 2.0 + 0.25
        return self.ratio

    def collect(self, name):
        self.names.append(name)
        self.names = self.names + [name.upper()]
        return len(self.names)

    def forget(self):
        del self.first
        return hasattr(self, "first")

    def reader(self):
        return lambda: (self.count, self.kind)

    def each(self):
        for name in self.names:
            yield name, self.count

    def compare(self, other):
        return self.count < other.count, self.count == other.count


class Borrower:
    """The same names at other places, and some that Lender does not have."""
    kind = "borrower"

    def __init__(self):
        self.own = "own"
        self.names = ["n"]
        self.ratio = 4.0
        self.count = 10
        self.other = None


class Empty:
    pass


class Slotted:
    __slots__ = ("count", "first")

    def __init__(self):
        self.count = 7
        self.first = "slot"


class Checked:
    def __init__(self):
        self.stored = []

    @property
    def count(self):
        return 100 + len(self.stored)

    @count.setter
    def count(self, value):
        self.stored.append(value)


class Hooked:
    def __init__(self):
        object.__setattr__(self, "log", [])

    def __setattr__(self, name, value):
        self.log.append((name, value))
        object.__setattr__(self, name, value)

    def __getattr__(self, name):
        if name == "count":
            return 3
        raise AttributeError("no " + name)


class Taken:
    """Borrows in the class body and afterwards."""
    add = Lender.add
    show = Lender.show

    def __init__(self):
        self.last = "last"
        self.count = 1


Taken.scale = Lender.scale
Taken.each = Lender.each


class Later(Lender):
    def __init__(self):
        super().__init__()
        self.extra = "extra"


@dataclasses.dataclass
class Point:
    x: int = 0
    y: int = 0

    def moved(self, by: int):
        self.x += by
        self.y -= by
        return self.x, self.y


@dataclasses.dataclass
class Named:
    name: str
    y: int = 5
    x: int = 6


def state(value):
    return sorted(vars(value).items(), key=lambda item: item[0])


def attempt(label, call, *args):
    try:
        print(label, call(*args))
    except (AttributeError, TypeError) as error:
        print(label, type(error).__name__, error)


def main():
    made = Borrower()
    print(Lender.mark(made), state(made))
    print(Lender.add(made, 5), Lender.add(made, 1), state(made))
    print(Lender.scale(made), Lender.collect(made, "b"), state(made))
    print(Lender.reader(made)(), list(Lender.each(made)))
    print(Lender.compare(made, Lender()), Lender.compare(Lender(), made))
    attempt("show", Lender.show, made)
    attempt("forget", Lender.forget, made)
    made.first = "given"
    print(Lender.show(made), Lender.forget(made), state(made))

    empty = Empty()
    print(Lender.mark(empty), state(empty))
    attempt("add", Lender.add, empty, 1)
    empty.count = 2
    print(Lender.add(empty, 1), state(empty))
    Lender.__init__(empty)
    print(state(empty))

    slotted = Slotted()
    print(Lender.show(slotted), Lender.add(slotted, 2), slotted.count, slotted.first)
    attempt("mark", Lender.mark, slotted)

    checked = Checked()
    print(Lender.add(checked, 1), checked.stored, state(checked))
    hooked = Hooked()
    print(Lender.add(hooked, 1), hooked.log)
    attempt("hooked", Lender.show, hooked)

    taken = Taken()
    print(taken.add(3), taken.scale.__name__, state(taken))
    taken.ratio = 1.0
    print(taken.scale(), state(taken))
    attempt("taken", taken.show)
    taken.names = "ab"
    print(list(taken.each()))

    bound = types.MethodType(Lender.add, made)
    print(bound(1), functools.partial(Lender.mark, made)(), state(made))
    print(getattr(Lender, "add")(made, 2), Lender.__dict__["show"].__name__)

    later = Later()
    print(later.add(4), later.mark(), later.forget(), state(later))
    print(Lender.add(later, 1), Lender.collect(later, "z"), later.extra)

    named = Named("n")
    print(Point.moved(named, 3), named)
    Point.__init__(named, 8, 9)
    print(named)
    point = Point(1, 2)
    print(point.moved(1), point)

    for value in (5, "text", [1], None, 2.5, print):
        attempt("read", Lender.show, value)
    for value in (5, "text", [1], None):
        attempt("store", Lender.mark, value)

    text = Borrower()
    text.count = "seven"
    text.ratio = "half"
    print(Lender.reader(text)(), list(Lender.each(text)))
    attempt("text", Lender.add, text, 1)
    attempt("text", Lender.scale, text)
    text.count = 2 ** 80
    print(Lender.add(text, 1), Lender.compare(text, made))


main()
