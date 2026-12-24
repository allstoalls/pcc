# What a bound method answers itself and what its function answers for it.
import pickle


class Shape:
    @classmethod
    def make(cls, sides):
        """Make one."""
        shape = cls()
        shape.sides = sides
        return shape

    def area(self, scale=2):
        return scale

    def __eq__(self, other):
        return type(self) is type(other) and self.sides == other.sides


class Copied(Shape):
    def __reduce__(self):
        return self.__class__.make, (self.sides,)


for method in (Shape.make, Shape.make(3).area):
    build, arguments = method.__reduce_ex__(4)
    print(build is getattr, type(arguments[0]).__name__, arguments[1:])
    build, arguments = method.__reduce__()
    print(build is getattr, arguments[1:])
    print(method.__repr__() == repr(method), method.__str__() == str(method), method.__hash__() == hash(method))
    print(method.__qualname__, method.__module__, method.__doc__, method.__defaults__, method.__name__)
    print(method.__func__.__qualname__, type(method.__self__).__name__)

restored = pickle.loads(pickle.dumps(Shape.make))
print(restored == Shape.make, restored(4).sides)
copied = pickle.loads(pickle.dumps(Copied.make(5)))
print(type(copied).__name__, copied.sides, copied == Copied.make(5))
bound = pickle.loads(pickle.dumps(Copied.make(6).area))
print(bound(), bound.__self__.sides)
