"""Methods and classmethods used as values: their attributes, equality and hash."""


class C:
    @classmethod
    def made(cls, value):
        """made doc"""
        return value

    @staticmethod
    def fixed(value):
        """fixed doc"""
        return value


print(C.made.__doc__, C().made.__doc__, C.made.__func__.__doc__, vars(C)["made"].__func__.__doc__, vars(C)["made"].__doc__)
print(C.fixed.__doc__, vars(C)["fixed"].__doc__, vars(C)["fixed"].__func__.__doc__)
print(C.made.__name__, vars(C)["made"].__name__, vars(C)["made"].__qualname__, vars(C)["fixed"].__name__)


class D(C):
    @classmethod
    def made(cls, value=1, *rest, key=None):
        return cls.__name__, value, rest, key, super().made(value)


f, g = C.made, D.made
print(f(3), g(), g(4, 5, key=6), D().made(7), f.__self__ is C, g.__self__ is D, g.__qualname__)
print(list(map(D.made, [1, 2])), sorted([3, 1], key=C.made))
print(D.fixed(2), D.made.__func__ is vars(D)["made"].__func__)


class E:
    def m(self):
        return 1

    @classmethod
    def made(cls, value):
        return value


c = E()
d = E()
print(c.m == c.m, c.m == d.m, E.made == E.made, hash(c.m) == hash(c.m), {c.m: 1}[c.m], c.m != c.m)
replacement = classmethod(lambda cls, value: ("new", cls.__name__, value))
setattr(E, "made", replacement)
print(E.made(1), vars(E)["made"] is replacement)


class F(C):
    @staticmethod
    def helper(value):
        return "old", value


F.helper = staticmethod(lambda value: ("replaced", value))
C.fixed = staticmethod(lambda value: ("base replaced", value))
print(F.helper(1), F().helper(2), F.fixed(3), C.fixed(4))
del F.helper
try:
    F.helper(1)
except AttributeError as error:
    print(error)
