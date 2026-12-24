import timeit
n = []
t = timeit.Timer(lambda: n.append(1)); r = t.timeit(7); print(len(n), r >= 0, len(t.repeat(2, 3)), len(n))
print(timeit.default_number, timeit.default_repeat, timeit.default_timer() > 0)
