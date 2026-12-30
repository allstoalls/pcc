# math: fma rounds once, fmax and fmin ignore a NaN, and the kinds of a float.
import math
import random

VALUES = (0.0, -0.0, 1.0, -1.5, 5e-324, -1e-310, 2.2250738585072014e-308, 1.7976931348623157e308, -1e200,
          math.inf, -math.inf, math.nan, 3, True, 2 ** 60 + 1)


def result(function, *arguments):
    try:
        return function(*arguments)
    except (ValueError, OverflowError, TypeError) as error:
        return type(error).__name__ + ": " + str(error)


for x in VALUES:
    print(x, math.isnormal(x), math.issubnormal(x), math.signbit(x), [math.fmax(x, y) for y in VALUES if x or y],
          [math.fmin(x, y) for y in VALUES if x or y])  # C leaves the sign of two zeros open
for x in VALUES:
    for y in VALUES:
        print(*(result(math.fma, x, y, z) for z in VALUES))
generator = random.Random(1)
total = 0
for _ in range(3000):
    x, y = (generator.uniform(-1, 1) * 2.0 ** generator.randrange(-600, 500) for _ in range(2))
    z = -x * y * (1 + generator.choice((0, 1e-16, 1e-9, 1))) if generator.random() < 0.7 else generator.random()
    value = math.fma(x, y, z)
    total = hash((total, value))
print(total)
print(result(math.fma, "a", 1, 2), result(math.fmax, 1, "b"), result(math.fmin, None, 1), result(math.isnormal, "x"),
      result(math.signbit, b"1"), result(math.issubnormal, 10 ** 400))
print(math.fma(0.1, 10, -1), math.fma(1e308, 2, -1e308), math.fma(-1e-200, 1e-200, 0.0), math.fma.__doc__)
