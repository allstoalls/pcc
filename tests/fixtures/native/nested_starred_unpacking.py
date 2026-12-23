"""A starred name at any depth of a target, and who owns what it holds."""

import gc


def show(label, action):
    try:
        print(label, action())
    except Exception as error:
        print(label, type(error).__name__, error)


class Items:
    def __iter__(self):
        yield 7
        yield 8

    def __repr__(self):
        return "Items()"


class Loud:
    alive = 0

    def __init__(self, name):
        self.name = name
        Loud.alive += 1

    def __del__(self):
        Loud.alive -= 1

    def __repr__(self):
        return "<" + self.name + ">"


class Box:
    pass


def tail(value):
    x, (y, *rest) = value
    return x, y, rest


def head(value):
    x, (*rest, y) = value
    return x, y, rest


def both(value):
    (a, *b), *c = value
    return a, b, c


def star_nested(value):
    *(a, b), c = value
    return a, b, c


def star_list(value):
    [a, [*b, c]] = value
    return a, b, c


def star_first(value):
    *a, (b, *c) = value
    return a, b, c


def places(value):
    box = Box()
    box.items = {}
    x, (box.first, *box.items["rest"]) = value
    return x, box.first, box.items


def loop(rows):
    out = []
    for x, (y, *z) in rows:
        out.append((x, y, z))
    for x, *(y, z) in [(1, 2, 3)]:
        out.append((x, y, z))
    return out


def enum_loop(rows):
    return [(i, y, z) for i, (y, *z) in enumerate(rows)]


def comp(rows):
    return [(x, y, z) for x, (*y, z) in rows]


def dict_comp(mapping):
    return {key: z for key, (y, *z) in mapping.items()}


def gen(rows):
    for x, (y, *z) in rows:
        yield x
        yield y, z


def gen_assign(value):
    x, (y, *z) = value
    yield x
    x, (y, *z) = (yield y)
    yield x, y, z


def literal():
    x, (y, *z) = 1, (2, 3, 4)
    p, (q, r) = 1, [5, 6]
    return x, y, z, p, q, r


def listed(rows):
    return list(gen(rows))


class Manager:
    def __init__(self, value):
        self.value = value

    def __enter__(self):
        return self.value

    def __exit__(self, kind, error, trace):
        print("exit", kind is None)
        return False


def managed(value):
    with Manager(value) as (x, (y, *z)), Manager(x) as again:
        return x, y, z, again


def managed_places(value):
    found = {}
    with Manager(value) as found["key"]:
        pass
    with (Manager(value) as [a, *b], Manager(a) as c):
        found["b"] = b, c
    return found


def one_star(value):
    first, *_ = value
    return first, _


for value in [(2, 3, 4), [2, 3], "abc", {5: 0, 6: 0}, {5}, "iter", Items(), (), 5, None, "", range(4)]:
    for function in (tail, head, places, star_list):
        show(function.__name__, lambda: function((1, iter([2, 3]) if value == "iter" else value)))
    show("star_first", lambda: star_first((0, 1, iter([2, 3]) if value == "iter" else value)))
    show("star_nested", lambda: star_nested(iter([1, 2, 3]) if value == "iter" else value))
    show("both", lambda: both((iter([2, 3]) if value == "iter" else value, 9)))
    show("one_star", lambda: one_star(iter([2, 3]) if value == "iter" else value))
    if value != "iter":
        for function in (loop, comp, listed):
            show(function.__name__, lambda: function([(1, value), (2, value)]))
        show("enum", lambda: enum_loop([value]))
        show("dict", lambda: dict_comp({"k": value}))
        show("with", lambda: managed((1, value)))
        show("with places", lambda: managed_places(value))
print(literal())
it = gen_assign((1, (2, 3)))
print(next(it), next(it), it.send((4, "xyz")))


def owners():
    a, (b, *c) = Loud("a"), (Loud("b"), Loud("c"), Loud("d"))
    print(a, b, c, Loud.alive)
    a, (b, *c) = 1, (2,)
    print(a, b, c, Loud.alive)
    for _ in range(3):
        try:
            a, (b, c, *d) = Loud("e"), [Loud("f")]
        except ValueError as error:
            print(error)
    try:
        a, (b, *[c, d]) = Loud("e"), [Loud("f"), Loud("g")]
    except ValueError as error:
        print(error)


owners()
gc.collect()
print(Loud.alive)
