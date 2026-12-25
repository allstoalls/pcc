"""Assignment to ``__bases__``: what the class, its instances and its
subclasses do afterwards."""
import dataclasses


class Quiet:
    label = "quiet"

    def __init__(self, name):
        self.name = name
        self.volume = 1

    def speak(self):
        return f"{self.name} says nothing at {self.volume}"

    def describe(self):
        return self.speak() + ", " + self.label


class Loud:
    label = "loud"
    pitch = 7

    def __init__(self, name, volume=9):
        self.volume = volume
        self.name = name
        self.echo = [name]

    def speak(self):
        return f"{self.name.upper()}! at {self.volume}"

    def describe(self):
        self.volume += 1
        return "<" + self.speak() + ", " + self.label + ">"

    def shout(self):
        self.echo = [self.name] * 2
        return self.echo, self.pitch

    @property
    def level(self):
        return self.volume * 10

    @classmethod
    def make(cls, name):
        return cls(name)

    @staticmethod
    def rule():
        return "loud rule"

    def __len__(self):
        return self.volume

    def __eq__(self, other):
        return isinstance(other, Loud) and self.name == other.name

    __hash__ = None


class Animal(Quiet):
    def __init__(self, name, legs):
        super().__init__(name)
        self.legs = legs

    def walk(self):
        return self.speak() + f" on {self.legs} legs"


class Dog(Animal):
    label = "dog"

    def __init__(self, name):
        super().__init__(name, 4)
        self.tail = True

    def describe(self):
        return "dog: " + super().describe()


def show(title, value):
    print(title, value, sep=": ")


def describe_all(items):
    return [item.describe() for item in items]


animal = Animal("cat", 4)
dog = Dog("rex")
speak = animal.speak
show("before", describe_all([animal, dog]))
show("isinstance", (isinstance(dog, Quiet), isinstance(dog, Loud), issubclass(Dog, Loud)))
show("missing", (hasattr(dog, "shout"), hasattr(Dog, "rule"), hasattr(dog, "level")))
show("subclasses", (Quiet.__subclasses__(), Loud.__subclasses__()))

Animal.__bases__ = (Loud,)
show("bases", (Animal.__bases__, Animal.__base__, Animal.__mro__, Dog.__mro__))
show("after", describe_all([animal, dog]))
show("bound before", speak())
show("isinstance", (isinstance(dog, Quiet), isinstance(dog, Loud), issubclass(Dog, Loud)))
show("subclasses", (Quiet.__subclasses__(), Loud.__subclasses__()))
show("shout", (animal.shout(), dog.shout(), dog.echo))
show("level", (animal.level, dog.level, len(dog), dog == Loud("rex"), dog == animal))
show("walk", (animal.walk(), dog.walk()))
show("rule", (Dog.rule(), dog.rule(), Dog.pitch))
show("fields", (sorted(vars(animal)), sorted(vars(dog))))
try:
    show("hash", hash(dog))
except TypeError as error:
    show("hash", error)

fresh = Dog("fido")
show("fresh", (fresh.describe(), fresh.volume, fresh.echo, fresh.legs, fresh.tail))


class Maker(Quiet):
    pass


Maker.__bases__ = (Loud,)
made = Maker.make("robot")
show("made", (type(made).__name__, made.describe(), made.echo))
Loud.pitch = 8
Loud.added = lambda self: "added to " + self.name
show("later attributes", (made.pitch, made.added(), dog.added()))


class Mixin:
    def mix(self):
        return "mixed " + self.name

    def describe(self):
        return "mixin then " + super().describe()


Animal.__bases__ = (Mixin,) + Animal.__bases__
show("mixed", (dog.mix(), dog.describe(), [k.__name__ for k in Dog.__mro__]))
Animal.__bases__ = (Quiet,)
show("back", (describe_all([animal, dog]), hasattr(dog, "mix"), len([d for d in (dog,) if d])))
dog.volume = 3
show("stored", (dog.speak(), vars(dog)["volume"]))
del dog.volume
try:
    dog.speak()
except AttributeError as error:
    show("deleted", error)


# A diamond, whose order the base classes further up decide.
class Root:
    def who(self):
        return ["Root"]


class Left(Root):
    def who(self):
        return ["Left"] + super().who()


class Right(Root):
    def who(self):
        return ["Right"] + super().who()


class Bottom(Left):
    def who(self):
        return ["Bottom"] + super().who()


class Lower(Bottom):
    def who(self):
        return ["Lower"] + super().who()


lower = Lower()
show("who", lower.who())
Bottom.__bases__ = (Left, Right)
show("who", lower.who())
Left.__bases__ = (object,)
try:
    lower.who()
except AttributeError as error:
    show("who", error)
Bottom.__bases__ = (Right, Left)
show("who", lower.who())

# An order that some subclass cannot have changes nothing.
class First:
    pass


class Second:
    pass


class Middle(Second):
    pass


class Pair(First, Second):
    pass


class Knot(Pair, Middle):
    pass


try:
    Pair.__bases__ = (Second, First)
    Middle.__bases__ = (First, Second)
except TypeError as error:
    show("knot", error)
show("orders", [[k.__name__ for k in c.__mro__] for c in (Pair, Middle, Knot)])
show("orders", [[k.__name__ for k in c.__bases__] for c in (Pair, Middle, Knot)])


# Builtin and exception bases.
class Stop(Exception):
    pass


class StopNow(Stop):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


try:
    raise StopNow("before")
except ValueError:
    show("caught", "ValueError")
except Stop as error:
    show("caught", (type(error).__name__, error.args, error.reason))
Stop.__bases__ = (ValueError,)
try:
    raise StopNow("after")
except ValueError as error:
    show("caught", (type(error).__name__, error.args, error.reason, isinstance(error, Stop)))


class Numbers(list):
    pass


class Doubled(list):
    def total(self):
        return 2 * sum(self)


class Some(Numbers):
    pass


some = Some([1, 2, 3])
Some.__bases__ = (Doubled,)
show("numbers", (some.total(), some, len(some)))


# Class statements that a decorator or a metaclass takes over.
@dataclasses.dataclass
class Point(Quiet):
    x: int
    y: int = 2


point = Point(1)
Point.__bases__ = (Loud,)
show("dataclass", (point, Point(3, 4), dataclasses.astuple(point), Point.rule(), Point(1) == point))


class Registered(type):
    seen = []

    def __init__(cls, name, bases, namespace):
        super().__init__(name, bases, namespace)
        cls.seen.append(name)

    def mro(cls):
        return super().mro()


class Entry(metaclass=Registered):
    pass


class Plain:
    def hello(self):
        return "hello from " + type(self).__name__


class Special(Entry):
    pass


try:
    Special.__bases__ = (Plain,)
    show("metaclass", (Special().hello(), type(Special).__name__, Registered.seen))
except TypeError as error:
    show("metaclass", error)


# Slots in another order.
class Slotted:
    __slots__ = ("a", "b")

    def total(self):
        return self.a + self.b


class Slotted2:
    __slots__ = ("b", "a")

    def total(self):
        return self.a * 10 + self.b


class Row(Slotted):
    __slots__ = ()

    def __init__(self, a, b):
        self.a = a
        self.b = b


row = Row(1, 2)
show("slots", row.total())
Row.__bases__ = (Slotted2,)
show("slots", (row.total(), Row(3, 4).total(), isinstance(row, Slotted)))
try:
    show("slots", (row.a, row.b))
except TypeError as error:
    show("slots", error)


# Classes made in functions and by type().
def local(base):
    class Inside(base):
        def __init__(self):
            super().__init__("inside")

    return Inside


Inside = local(Quiet)
inside = Inside()
show("local", inside.describe())
Inside.__bases__ = (Loud,)
show("local", (inside.describe(), Inside().describe(), Inside.__qualname__))
Made = type("Made", (Quiet,), {"label": "made"})
thing = Made("thing")
show("type", thing.describe())
Made.__bases__ = (Loud,)
show("type", (thing.describe(), Made("other").describe()))


# Special methods, found on the class for an operator.
class Closed:
    pass


class Open:
    def __add__(self, other):
        return "added " + str(other)

    def __call__(self, value):
        return value * 2

    def __getattr__(self, name):
        return "no " + name

    def __iter__(self):
        return iter("ab")

    def __contains__(self, value):
        return value == 5

    def __enter__(self):
        return "entered"

    def __exit__(self, *details):
        return False

    def __bool__(self):
        return False


class Door(Closed):
    pass


door = Door()
show("operators", bool(door))
Door.__bases__ = (Open,)
with door as entered:
    show("operators", (door + 1, door(4), door.handle, list(door), 5 in door, entered, bool(door)))
Door.__bases__ = (Closed,)
try:
    door + 1
except TypeError as error:
    show("operators", error)
try:
    door.handle
except AttributeError as error:
    show("operators", error)
