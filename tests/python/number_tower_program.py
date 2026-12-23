import numbers
from fractions import Fraction


def names(k):
    return sorted(k.__abstractmethods__)


for k in (numbers.Number, numbers.Complex, numbers.Real, numbers.Rational, numbers.Integral):
    print(k.__name__, names(k), k.__hash__)
    try:
        print(type(k()).__name__)
    except TypeError as error:
        print(error)


class Mod(numbers.Integral):
    def __init__(self, v):
        self.v = v

    def __int__(self):
        return self.v

    def _bin(self, other):
        return Mod(self.v)

    def __repr__(self):
        return "Mod(%d)" % self.v

    def __hash__(self):
        return self.v

    __add__ = __radd__ = lambda self, other: Mod(self.v + int(other))
    __mul__ = __rmul__ = lambda self, other: Mod(self.v * int(other))
    __truediv__ = lambda self, other: self.v / int(other)
    __rtruediv__ = lambda self, other: int(other) / self.v
    __floordiv__ = lambda self, other: Mod(self.v // int(other))
    __rfloordiv__ = lambda self, other: Mod(int(other) // self.v)
    __mod__ = lambda self, other: Mod(self.v % int(other))
    __rmod__ = lambda self, other: Mod(int(other) % self.v)
    __lt__ = lambda self, other: self.v < int(other)
    __le__ = lambda self, other: self.v <= int(other)
    __eq__ = lambda self, other: self.v == int(other)
    __neg__ = lambda self: Mod(-self.v)
    __pos__ = lambda self: Mod(self.v)
    __abs__ = lambda self: Mod(abs(self.v))
    __invert__ = lambda self: Mod(~self.v)
    __trunc__ = __floor__ = __ceil__ = lambda self: self.v
    __round__ = lambda self, n=None: self.v
    __pow__ = lambda self, e, m=None: Mod(pow(self.v, int(e), m))
    __rpow__ = __lshift__ = __rlshift__ = __rshift__ = __rrshift__ = _bin
    __and__ = __rand__ = __xor__ = __rxor__ = __or__ = __ror__ = _bin


m = Mod(7)
print(m - 2, 9 - m, divmod(m, 2), divmod(20, m), float(m), complex(m), m.real, m.imag, m.conjugate(), bool(m), bool(Mod(0)))
print(m.numerator, m.denominator, [10, 20, 30, 40, 50, 60, 70, 80][m], isinstance(m, numbers.Real), hash(m))
print(isinstance(Fraction(1, 2), numbers.Rational), issubclass(Fraction, numbers.Integral), float(Fraction(1, 4)))
print(isinstance(5, numbers.Integral), isinstance(2.5, numbers.Real), isinstance("a", numbers.Number), isinstance(1j, numbers.Real))
try:
    numbers.Number.register(5)
except TypeError as error:
    print(error)
try:
    numbers.Integral.register(numbers.Number)
except RuntimeError as error:
    print(error)
print(numbers.Number.register(int) is int, numbers.Number.register(subclass=str) is str, isinstance("a", numbers.Number))
print(numbers.Number.__instancecheck__(b"a"), numbers.Number.__subclasscheck__(str))
try:
    issubclass(5, numbers.Number)
except TypeError as error:
    print(error)
try:
    numbers.Number.register()
except TypeError as error:
    print("missing" in str(error))
