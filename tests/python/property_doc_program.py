"""A property's __doc__: given, taken from the getter, assigned, and kept by
the copies that getter, setter and deleter make."""
from collections import namedtuple


def show(label, thunk):
    try:
        print(label, repr(thunk()))
    except Exception as error:
        print(label, type(error).__name__, error)


def getter(self):
    "getter doc"
    return 1


def plain(self):
    return 2


def other(self):
    "other doc"
    return 3


def setter(self, value):
    "setter doc"


p = property(getter)
show("from getter", lambda: p.__doc__)
p.__doc__ = "assigned"
show("assigned", lambda: p.__doc__)
show("setter copy after assign", lambda: p.setter(setter).__doc__)
show("getter copy after assign", lambda: p.getter(other).__doc__)
show("getter copy plain", lambda: p.getter(plain).__doc__)
del p.__doc__
show("deleted", lambda: p.__doc__)

q = property(plain)
show("no doc", lambda: q.__doc__)
q.__doc__ = "late"
show("late", lambda: q.__doc__)
show("late setter copy", lambda: q.setter(setter).__doc__)
show("late getter copy", lambda: q.getter(other).__doc__)
show("late deleter copy", lambda: q.deleter(setter).__doc__)

r = property(getter, None, None, "explicit")
show("explicit", lambda: r.__doc__)
show("explicit getter copy", lambda: r.getter(other).__doc__)
show("explicit setter fset", lambda: r.setter(setter).fset is setter)
s = property(getter, doc="keyword")
show("keyword", lambda: s.__doc__)
t = property(fget=plain, doc=None)
show("keyword none", lambda: t.__doc__)
u = property(doc="only doc")
show("only doc", lambda: (u.__doc__, u.fget, u.fset, u.fdel))
show("five args", lambda: property(getter, None, None, "d", 5))
show("bad keyword", lambda: property(getter, name="x"))
show("doc twice", lambda: property(getter, None, None, "d", doc="e"))
show("int doc", lambda: property(plain, doc=7).__doc__)

p.__doc__ = 12
show("non-str", lambda: p.__doc__)


def set_other():
    p.other = 1


def set_fget():
    p.fget = plain


show("other attribute", set_other)
show("fget store", set_fget)


class Box:
    def __init__(self):
        self._v = 1

    @property
    def value(self):
        "value doc"
        return self._v

    @value.setter
    def value(self, new):
        self._v = new

    bare = property(lambda self: 5)
    documented = property(lambda self: 6, doc="documented doc")

    def _get_late(self):
        return 7

    late = property(_get_late, doc="late doc")

    @late.setter
    def late(self, new):
        pass


show("class value", lambda: Box.value.__doc__)
show("class bare", lambda: Box.bare.__doc__)
show("class documented", lambda: Box.documented.__doc__)
show("class late", lambda: Box.late.__doc__)
Box.value.__doc__ = "changed"
show("class changed", lambda: Box.value.__doc__)
b = Box()
b.value = 9
show("still works", lambda: (b.value, b.bare, b.documented, b.late))

Point = namedtuple("Point", "x y")
show("field doc", lambda: (Point.x.__doc__, Point.y.__doc__))
Point.x.__doc__ = "the x"
show("field doc set", lambda: (Point.x.__doc__, Point.y.__doc__))
show("field value", lambda: Point(3, 4).x)



class Kept:
    def _get(self):
        "getter text"
        return 1

    value = property(_get, doc="explicit text")

    @value.setter
    def value(self, new):
        "setter text"

    @value.deleter
    def value(self):
        "deleter text"

    taken = property(_get)

    @taken.setter
    def taken(self, new):
        "setter text"

    @taken.getter
    def taken(self):
        "new getter text"
        return 2

    @property
    def assigned(self):
        "first"
        return 3

    assigned.__doc__ = "second"

    @assigned.setter
    def assigned(self, new):
        pass

    @property
    def late(self):
        return 4

    late.__doc__ = "late text"

    @late.setter
    def late(self, new):
        pass


show("kept explicit", lambda: Kept.value.__doc__)
show("kept deleter", lambda: Kept.value.fdel.__doc__)
show("kept taken", lambda: (Kept.taken.__doc__, Kept().taken))
show("kept assigned", lambda: Kept.assigned.__doc__)
show("kept late", lambda: Kept.late.__doc__)


class Odd:
    @property
    def __doc__(self):
        raise ValueError("no doc here")

    def __call__(self, instance):
        return 5


class Missing:
    def __getattribute__(self, name):
        if name == "__doc__":
            raise AttributeError(name)
        return object.__getattribute__(self, name)

    def __call__(self, instance):
        return 6


show("doc error", lambda: property(Odd()))
show("doc missing", lambda: property(Missing()).__doc__)
show("doc given", lambda: property(Odd(), doc="given").__doc__)


# Derived doc lookup is user code. CPython exposes the tracked property
# at this point, so delaying registration until that code returns would
# change observable semantics. Its already-published doc is mutable.
import gc


class InspectingGetter:
    def __getattribute__(self, name):
        if name == "__doc__":
            count = 0
            for value in gc.get_objects():
                if type(value) is property and value.fget is self:
                    value.__doc__ = "during lookup"
                    count += 1
            print("ctor tracked", count)
            gc.collect()
            return "derived after callback"
        return object.__getattribute__(self, name)

    def __call__(self, receiver):
        return 8


show("ctor doc after callback", lambda: property(InspectingGetter()).__doc__)
