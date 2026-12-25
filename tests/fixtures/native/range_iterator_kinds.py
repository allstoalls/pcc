import _collections_abc as c, sys
m = sys.maxsize
for r in (range(5), range(m), range(m - 1, m), range(0, m, 2), range(0, m - 1, 2), range(0, m, 3), range(m + 1), range(1 << 1000),
          range(-m - 1, 0), range(-m - 1, m), range(0, -m - 1, -1), range(0, -m - 1, -2), range(0, -m, -2), range(5, 1 << 70, 1 << 69), range(0, 0, 1 << 70), range(m, 0, -m - 1), range(-(1 << 90), 3, 1 << 90),
          range(-m, m, m), range(-m - 1, -m + 5, 3), range(4, -m - 1)):
    it, back = iter(r), reversed(r)
    print(type(it).__name__, type(back).__name__, next(it, "end"), next(it, "end"), next(back, "end"), next(back, "end"))
big = iter(range(1 << 70, (1 << 70) + 4))
print(big.__length_hint__(), list(big), big.__length_hint__(), next(big, None))
print(c.longrange_iterator, c.longrange_iterator is type(iter(range(1 << 70))), c.range_iterator is type(iter(range(3))), c.longrange_iterator is c.range_iterator)
try: c.longrange_iterator()
except TypeError as e: print(e)
try: class_ = type("X", (c.longrange_iterator,), {})
except TypeError as e: print(e)
print(sum(range(m - 2, m + 3)), list(reversed(range(m - 1, m + 2))), len(range(-m - 1, 0, m)))
