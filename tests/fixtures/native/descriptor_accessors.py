"""``@name.setter`` on a descriptor that is not a property calls the method the
descriptor has."""
from types import DynamicClassAttribute


class Doubled:
    @DynamicClassAttribute
    def v(self):
        "The value."
        return self._v

    @v.setter
    def v(self, x):
        self._v = x * 2

    @v.deleter
    def v(self):
        print("deleted")


d = Doubled()
d.v = 5
print(d.v, type(Doubled.__dict__["v"]), Doubled.__dict__["v"].__doc__)
del d.v
try:
    Doubled.v
except AttributeError as e:
    print("AttributeError:", e)


class Read:
    def get(self):
        return 1

    x = DynamicClassAttribute(get)
    x = x.setter(get)


print(Read().x)


class Own:
    def __init__(self, f):
        self.f = f

    def setter(self, f):
        print("setter called")
        return Own(f)

    def __get__(self, instance, owner):
        return self.f(instance)


class Uses:
    @Own
    def v(self):
        return 1

    @v.setter
    def v(self):
        return 2


print(Uses().v, type(Uses.__dict__["v"]).__name__)


class Plain:
    @property
    def w(self):
        return 1

    @w.setter
    def w(self, x):
        print("set", x)


Plain().w = 3
print(Plain().w, type(Plain.__dict__["w"]))
