# cmath: the special results exactly, the others to 13 digits.
import cmath
import math

VALUES = (0.0, -0.0, 1.0, -1.0, 0.5, -2.5, 1e-320, -1e-310, 1e308, -1.7e308, 710.0, -711.0, 709.5,
          math.inf, -math.inf, math.nan, 1e-160, 3.0, 1e200)


def shown(value):
    if isinstance(value, complex):
        return shown(value.real) + "," + shown(value.imag)
    if isinstance(value, float):
        return format(value, ".13g")
    if isinstance(value, tuple):
        return "(" + " ".join(shown(item) for item in value) + ")"
    return repr(value)


def result(function, *arguments):
    try:
        return shown(function(*arguments))
    except (ValueError, OverflowError, TypeError) as error:
        return type(error).__name__ + ": " + str(error)


for name in ("acos acosh asin asinh atan atanh cos cosh exp log log10 sin sinh sqrt tan tanh "
             "phase polar isfinite isnan isinf").split():
    function = getattr(cmath, name)
    print(name, function.__name__, function.__doc__.splitlines()[0])
    for real in VALUES:
        # glibc reports the underflow of an angle, and CPython then raises OverflowError.
        print(" ", *(result(function, complex(real, imag)) for imag in VALUES
                     if name not in ("phase", "polar") or not (imag and real and math.isfinite(real) and imag / real == 0)))
for z in (complex(2, 3), complex(-1, 0.5), 0j, complex(1, 0)):
    for w in (complex(10, 0), complex(0.5, 2), 0j, complex(1, 0), 2):
        print(result(cmath.log, z, w), result(cmath.isclose, z, w), result(cmath.rect, z.real, abs(w)))
print(result(cmath.rect, math.inf, 2.0), result(cmath.rect, 1.0, math.inf), result(cmath.rect, 0.0, math.inf),
      result(cmath.rect, math.nan, 0.0), result(cmath.rect, 2, -0.0))
print(cmath.isclose(1 + 1e-12j, 1), cmath.isclose(1, 1.1, rel_tol=0.2), cmath.isclose(0j, 1e-5, abs_tol=1e-4),
      result(lambda: cmath.isclose(1, 1, rel_tol=-1)))


class Number:
    def __init__(self, value):
        self.value = value

    def __complex__(self):
        return self.value


class Index:
    def __index__(self):
        return 4


class Float:
    def __float__(self):
        return 0.25


for value in (Number(3 + 4j), Index(), Float(), 9, True, "1", b"1", [], None, Number(3)):
    print(result(cmath.sqrt, value))
print(cmath.pi, cmath.e, cmath.tau, cmath.inf, cmath.infj, cmath.nan, cmath.nanj)
print(sorted(name for name in dir(cmath) if not name.startswith("_")))
