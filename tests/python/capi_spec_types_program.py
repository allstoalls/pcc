import abc
import weakref

import specprobe


def add(left, right=10, *, scale=1):
    return (left + right) * scale


made = specprobe.wrap(add)
print(specprobe.facts(specprobe.wrapper))
for forbidden in (specprobe.wrapper, lambda: setattr(specprobe.wrapper, "note", 1)):
    try:
        forbidden()
    except TypeError as error:
        print(error)
print(made(1), made(1, 2), made(1, right=3, scale=2))
try:
    made.missing
except AttributeError as error:
    print(error)
made.note = "kept"
print(made.note, made.__dict__, made.function is add)
made.__dict__["other"] = 4
print(made.other, sorted(vars(made)))
del made.note
print(hasattr(made, "note"), weakref.ref(made)() is made)


class Holder:
    def __init__(self, start):
        self.start = start

    add = specprobe.wrap(lambda self, value: self.start + value)


holder = Holder(5)
print(holder.add(6), holder.add(value=7), Holder.add(Holder(1), 2), getattr(holder, "add")(8))
bound = holder.add
print(type(bound).__name__, bound.__self__ is holder, bound.__func__ is Holder.add, bound == holder.add)
print(repr(bound).split(" of ")[0])
Holder.late = specprobe.wrap(lambda self, *values, **options: (self.start, values, options))
print(holder.late(1, 2, k=3), holder.late())

abstract = abc.abstractmethod
print(abstract(made) is made, made.__isabstractmethod__)
Shape = abc.ABCMeta("Shape", (), {"area": made, "side": specprobe.wrap(add), "size": 3})
print(sorted(Shape.__abstractmethods__))
try:
    Shape()
except TypeError as error:
    print(error)
Square = abc.ABCMeta("Square", (Shape,), {"area": specprobe.wrap(lambda self: 9)})
print(sorted(Square.__abstractmethods__), Square().area())
