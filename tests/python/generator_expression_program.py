class Index:
    def __init__(self, shape):
        self._iter = iter([(i,) for i in range(shape)])

    def __iter__(self):
        return self

    def __next__(self):
        return next(self._iter)


def first(shape):
    inds = Index(shape)
    inds = (ind + (Ellipsis,) for ind in inds)
    try:
        ind0 = next(inds)
    except StopIteration:
        raise ValueError("empty") from None
    rest = []
    for ind in inds:
        rest.append(ind)
    return ind0, rest


def plain(items):
    values = (i + 1 for i in items)
    head = next(values)
    return head, list(values), type(values).__name__


def rebound(items):
    items = (i + 1 for i in items)
    return next(items), list(items)


print(first(3))
try:
    first(0)
except ValueError as error:
    print(error)
print(plain([1, 2, 3]))
print(rebound([1, 2, 3]))


class Table:
    scale = 3

    def __init__(self, rows):
        self.rows = rows
        self.__hidden = 2

    def scaled(self):
        values = (cell * self.scale + self.__hidden for row in self.rows if row for cell in row if cell % 2)
        return values

    def nested(self):
        lines = ((cell + offset for cell in row) for offset, row in enumerate(self.rows))
        return [list(line) for line in lines]


t = Table([[1, 2, 3], [], [5]])
g = t.scaled()
print(type(g).__name__, g.__name__, next(g), list(g), list(g))
print(t.nested())


def lazy():
    seen = []

    def note(x):
        seen.append(x)
        return x

    g = (note(x) for x in [1, 2, 3])
    before = list(seen)
    first = next(g)
    return before, first, list(seen)


print(lazy())


def late():
    k = 1
    g = (x * k for x in [1, 2])
    k = 10
    return list(g)


print(late())
try:
    h = (x for x in 5)
except TypeError as error:
    print(error)


def shadow(iter, name):
    return (x for x in iter), name


g, _ = shadow([1, 2], "n")
print(next(g), next(g))


def consume(values):
    return next(values), sum(values)


print(consume(x * x for x in range(4)))
print(consume(values=(x + 1 for x in range(4))))
print([list((y, x) for y in range(x)) for x in range(3)], (lambda n: list(i for i in range(n)))(3))
walrus = (last := x for x in [4, 5])
print(list(walrus), last)
squares = (x * x for x in range(3))
print(squares.__next__(), [s for s in squares], x if "x" in globals() else "unbound")
for value in (print("make", i) or i for i in range(2)):
    print("use", value)


def close():
    g = (i for i in range(3))
    next(g)
    g.close()
    return list(g)


print(close())


def raising():
    g = (1 // i for i in (1, 0))
    print(next(g))
    try:
        next(g)
    except ZeroDivisionError as error:
        print(type(error).__name__)
    return next(g, "done")


print(raising())
