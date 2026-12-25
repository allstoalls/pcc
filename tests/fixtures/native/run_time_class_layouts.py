"""Classes over several compiled bases that only the running program knows."""
import copy
import dataclasses


class Account:
    def __init__(self, owner, balance):
        self.owner = owner
        self.balance = balance

    def pay(self, amount):
        self.balance += amount
        return self.balance

    def described(self):
        return self.owner + ":" + str(self.balance)


class Counter:
    limit = 5

    def __init__(self):
        self.count = 0
        self.names = []

    def step(self, name):
        self.count = self.count + 1
        self.names.append(name)
        if self.count > self.limit:
            self.count = 0
        return self.count

    def each(self):
        for name in self.names:
            yield name, self.count

    def forget(self):
        del self.names
        return hasattr(self, "names")


class Tagged:
    def __init__(self, tag):
        self.tag = tag
        self.count = 100

    def text(self):
        return f"{self.tag}/{self.count}"


class Loud(Counter):
    def __init__(self):
        super().__init__()
        self.volume = 11

    def step(self, name):
        return super().step(name.upper()) * self.volume


class Watched:
    def __init__(self):
        self.stored = []

    def note(self, value):
        self.last = value
        return self.last


@dataclasses.dataclass
class Point:
    x: int
    y: int = 7

    def moved(self, by):
        self.x += by
        return self.x * self.y


@dataclasses.dataclass(frozen=True)
class Frozen:
    left: int
    right: str = "r"

    def shown(self):
        return self.right * self.left


class SlotA:
    __slots__ = ("a",)

    def __init__(self):
        self.a = 1


class SlotB:
    __slots__ = ("b",)

    def set_b(self, value):
        self.b = value
        return self.b


class SlotNone:
    __slots__ = ()

    def none(self):
        return "none"


class SlotAA(SlotA):
    __slots__ = ("aa",)

    def both(self):
        self.aa = self.a + 1
        return self.a, self.aa


SOURCE = '''
class Both(Account, Counter):
    def __init__(self):
        Account.__init__(self, "ann", 10)
        Counter.__init__(self)
        self.extra = "e"

class Turned(Counter, Account):
    def __init__(self):
        Counter.__init__(self)
        Account.__init__(self, "bob", 20)

class Three(Tagged, Account, Loud):
    def __init__(self):
        Tagged.__init__(self, "t")
        Account.__init__(self, "cat", 30)
        Loud.__init__(self)

class Below(Three):
    limit = 1

class Dates(Counter, Point):
    def __init__(self, *args):
        Counter.__init__(self)
        Point.__init__(self, *args)

class Ices(Counter, Frozen):
    def __init__(self, *args):
        Counter.__init__(self)

class Seen(Counter, Watched):
    def __init__(self):
        Counter.__init__(self)
        Watched.__init__(self)
    def __setattr__(self, name, value):
        if "stored" in self.__dict__:
            self.stored.append(name)
        super().__setattr__(name, value)

class Hidden(Counter, Watched):
    def __init__(self):
        Counter.__init__(self)
    @property
    def last(self):
        return "property"
    @last.setter
    def last(self, value):
        self.names.append(("last", value))

class Mixed(Account, SlotB):
    pass

class Under(Counter):
    def __init__(self):
        super().__init__()
        self.under = 1

class Over(Account, Under):
    def __init__(self):
        Account.__init__(self, "dan", 40)
        Under.__init__(self)

class Slotted(SlotA, Counter):
    __slots__ = ("own",)
    def __init__(self):
        SlotA.__init__(self)
        Counter.__init__(self)
        self.own = 3
'''


def use(value):
    print(type(value).__name__, value.step("one"), value.step("two"), value.pay(5), value.described())
    print(sorted(vars(value).items()), list(value.each()))
    value.count = 40
    value.owner = "new"
    print(value.count, value.step("x"), value.described(), value.names)


space = dict(globals())
exec(SOURCE, space)
use(space["Both"]())
use(space["Turned"]())
use(space["Three"]())
use(space["Over"]())
three = space["Three"]()
three.step("q")
print(three.text(), three.tag, three.volume, three.count)
three.tag = "changed"
print(three.text())
below = space["Below"]()
print([below.step(str(n)) for n in range(4)], below.text(), below.balance)
again = copy.copy(below)
again.pay(1)
print(again.balance, below.balance, again.names is below.names)
deep = copy.deepcopy(below)
deep.step("deep")
print(len(deep.names), len(below.names))

date = space["Dates"](4)
print(date.moved(3), date.x, date.y, date.step("d"), date.count)
ice = space["Ices"].__new__(space["Ices"])
Frozen.__init__(ice, 3)
print(sorted(vars(ice).items()), ice.shown())
try:
    Counter.__init__(ice)
except dataclasses.FrozenInstanceError as error:
    print(type(error).__name__, error)

seen = space["Seen"]()
print(seen.note(5), seen.step("a"), seen.stored, sorted(vars(seen)))
hidden = space["Hidden"]()
print(hidden.note(6), hidden.names)
both = space["Both"]()
print(both.forget(), "names" in vars(both), both.extra)
try:
    both.names[0]
except (AttributeError, TypeError) as error:
    print(type(error).__name__)
both.__dict__["balance"] = 1000
print(both.pay(1), both.described())
both.__dict__ = {"owner": "fresh", "balance": 1, "count": 2, "names": []}
print(both.pay(1), both.step("n"), both.described(), both.names)

mixed = space["Mixed"]("m", 1)
print(mixed.set_b(9), mixed.pay(1), sorted(vars(mixed)), mixed.b, mixed.owner)
slotted = space["Slotted"]()
print(slotted.a, slotted.step("s"), slotted.own, sorted(vars(slotted)))

for bases in ("SlotA, SlotB", "SlotB, SlotAA", "SlotAA, SlotNone", "SlotNone, SlotAA", "SlotNone, SlotA, SlotAA",
              "SlotAA, SlotA", "Mixed, SlotA"):
    try:
        exec(f"class New({bases}): pass", space)
        made = space["New"]()
        print(bases, [name for name in ("none", "both") if hasattr(made, name)], made.a)
        if hasattr(made, "both"):
            print(made.both())
    except TypeError as error:
        print(bases, "TypeError", str(error)[:32])

made = type("Made", (Tagged, Loud), {"limit": 2})("made")
made.names = []
made.volume = 2
print([made.step(name) for name in "abcd"], made.text(), made.names)
for kind in (Account, Counter, Tagged, Loud):
    print(kind.__name__, isinstance(made, kind))
plain = Loud()
print(plain.step("plain"), plain.names, plain.count, Point(1, 2).moved(1), Frozen(2).shown())
