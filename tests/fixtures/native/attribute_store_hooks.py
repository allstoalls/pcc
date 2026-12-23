"""User-defined __setattr__ and __delattr__ on every kind of attribute store.

https://docs.python.org/3/reference/datamodel.html#object.__setattr__
"""
import dataclasses


def attempt(label, action):
    try:
        action()
    except AttributeError as error:
        print(label, "->", type(error).__name__, error)
    else:
        print(label, "-> no error")


class Hooks:
    def __init__(self):
        self.kept = 1

    def __setattr__(self, name, value):
        print("set", name)
        object.__setattr__(self, name, value)

    def __delattr__(self, name):
        print("del", name)
        object.__delattr__(self, name)


class Child(Hooks):
    pass


hooked = Hooks()
hooked.x = 2
setattr(hooked, "y", 3)
del hooked.x
delattr(hooked, "y")
print(sorted(vars(hooked)))
child = Child()
child.z = 1


# A hook that the class gains or loses while instances exist.
class Later:
    pass


Later.__setattr__ = lambda self, name, value: print("late", name)
Later().a = 1
del Later.__setattr__
later = Later()
later.a = 5
print(later.a)


class Root:
    pass


class Leaf(Root):
    pass


def on_root(self, name, value):
    print("root", name, value)
    object.__setattr__(self, name, value * 2)


leaf = Leaf()
leaf.p = 1
Root.__setattr__ = on_root
leaf.p = 4
print(leaf.p)
del Root.__setattr__
leaf.p = 9
print(leaf.p)


# Every statement that stores an attribute reaches the hook.
class Refuses:
    count = 1

    def __setattr__(self, name, value):
        raise AttributeError("no " + name)

    def __delattr__(self, name):
        raise AttributeError("keep " + name)


class Manager:
    def __enter__(self):
        return 7

    def __exit__(self, *exc):
        return False


refuses = Refuses()


def unpack():
    refuses.a, other = 1, 2


def loop():
    for refuses.item in [1, 2]:
        pass


def manage():
    with Manager() as refuses.bound:
        pass


def augment():
    refuses.count += 1


def star():
    refuses.first, *refuses.rest = [1, 2, 3]


def chain():
    local = refuses.c = 1


def delete():
    del refuses.gone


for action in (unpack, loop, manage, augment, star, chain, delete):
    attempt(action.__name__, action)
attempt("setattr", lambda: setattr(refuses, "s", 1))


class Super(Hooks):
    def __setattr__(self, name, value):
        print("super", name)
        super().__setattr__(name, value)

    def __delattr__(self, name):
        print("super del", name)
        super().__delattr__(name)


derived = Super()
derived.q = 1
derived.q += 1
print(derived.q)
del derived.q


# Without a hook, a property decides.
class Property:
    @property
    def fixed(self):
        return 1

    @property
    def both(self):
        return self._both

    @both.setter
    def both(self, value):
        self._both = value + 1


def store_fixed():
    prop.fixed = 3


def delete_fixed():
    del prop.fixed


prop = Property()
prop.both = 4
print(prop.both)
attempt("property setattr", lambda: setattr(prop, "fixed", 2))
attempt("property store", store_fixed)
attempt("property delete", delete_fixed)


@dataclasses.dataclass(frozen=True)
class Point:
    x: int
    y: int = 2

    def __post_init__(self):
        object.__setattr__(self, "y", self.y + 1)


def store_point():
    point.x = 3


def delete_point():
    del point.x


point = Point(1)
print(point)
attempt("frozen store", store_point)
attempt("frozen delete", delete_point)


class Slots:
    __slots__ = ("v",)

    def __setattr__(self, name, value):
        print("slot", name)
        object.__setattr__(self, name, value)


slotted = Slots()
slotted.v = 3
print(slotted.v)


class Meta(type):
    def __setattr__(cls, name, value):
        print("meta", name)
        super().__setattr__(name, value)


class Made(metaclass=Meta):
    pass


Made.k = 1
print(Made.k)
