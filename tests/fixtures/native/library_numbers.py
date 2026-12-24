import numbers
from fractions import Fraction
from decimal import Decimal
for v in (1, True, 1.5, 2j, Fraction(1, 2), Decimal(1), "x"):
    print(type(v).__name__, [isinstance(v, k) for k in (numbers.Number, numbers.Complex, numbers.Real, numbers.Rational, numbers.Integral)])
print(issubclass(int, numbers.Integral), issubclass(numbers.Integral, numbers.Real), numbers.Integral.__mro__[-2].__name__, sorted(numbers.Integral.__abstractmethods__)[:5], numbers.__all__)
class N(numbers.Number): pass
try: numbers.Integral()
except TypeError as e: print(e)
try: hash(N())
except TypeError as e: print(e)
class R(numbers.Rational):
    def __init__(s, n, d): s.n, s.d = n, d
    numerator = property(lambda s: s.n); denominator = property(lambda s: s.d)
    def _f(s, *a): return NotImplemented
    __abs__ = __add__ = __ceil__ = __eq__ = __floor__ = __floordiv__ = __le__ = __lt__ = __mod__ = __mul__ = __neg__ = __pos__ = __pow__ = __radd__ = __rfloordiv__ = __rmod__ = __rmul__ = __round__ = __rpow__ = __rtruediv__ = __truediv__ = __trunc__ = _f
    __hash__ = None
r = R(3, 4); print(float(r), complex(r), r.real is not None or 1 if False else r.imag, r.conjugate, bool(R(0, 1)) if False else "") if False else print(float(r), r.imag)
