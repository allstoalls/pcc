"""Tuple, list, starred, attribute and subscript targets in every binding form."""


class Box:
    def __repr__(self):
        return repr(sorted(self.__dict__.items()))


def loops():
    box = Box()
    holder = {}
    items = [0, 0]
    for box.x in [1, 2, 3]:
        print(box.x)
    for holder["k"] in "ab":
        print(holder)
    for (lambda: box)().called in "ab":
        print(box.called)
    for dict(k=box)["k"].called in [7]:
        print(box.called)
    for items[1] in range(2):
        print(items)
    for box.y, holder["z"] in [(1, 2), (3, 4)]:
        print(box.y, holder)
    for [a, b] in [(1, 2), (3, 4)]:
        print(a, b)
    for [a, [b, *c]] in [(1, "xyz")]:
        print(a, b, c)
    for i, box.z in enumerate("ab", 5):
        print(i, box.z)
    for box.i, v in enumerate("ab"):
        print(box.i, v)
    for i, *rest in enumerate("ab"):
        print(i, rest)
    for *front, v in enumerate("ab"):
        print(front, v)
    for holder["e"] in enumerate("ab", start=2):
        print(holder["e"])
    for i, [a, b] in enumerate([(1, 2)]):
        print(i, a, b)
    for [i, a] in enumerate("xy"):
        print(i, a)
    for box.p, box.q in zip([1, 2], "ab"):
        print(box.p, box.q)
    for box.pair in zip([1, 2], "ab"):
        print(box.pair)
    for a, (b, *c) in zip([1, 2], ["ab", "cd"]):
        print(a, b, c)
    for box.key, box.value in {"m": 1}.items():
        print(box.key, box.value)
    try:
        for a, b, c in enumerate("ab"):
            print(a, b, c)
    except ValueError as error:
        print(error)
    for box.last in []:
        pass
    else:
        print("else", hasattr(box, "last"))
    print([box.c for box.c in range(3)], box.c)
    print([holder["n"] + 1 for holder["n"] in range(3)], holder["n"])
    print({a: c for a, *c in ["abc", "d"]})


def gen():
    box = Box()
    holder = {}
    for box.x in [1, 2]:
        yield box.x
        yield box.x
    for i, holder["k"] in enumerate("ab"):
        yield i, holder["k"]
    for i, *rest in enumerate("ab"):
        yield i
        yield rest
    for [a, b] in [(1, 2)]:
        yield a
        yield b


loops()
print(list(gen()))
holder = {}
for holder["g"] in range(3):
    pass
for g, *h in enumerate("ab"):
    print(g, h)
print(holder)
