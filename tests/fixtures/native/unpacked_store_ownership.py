"""Unpacking into attributes and items keeps no reference to the containers."""

import gc

names = []


class Value:
    def __init__(self, name):
        self.name = name
        names.append(name)

    def __del__(self):
        names.remove(self.name)

    def __index__(self):
        return 0


class Table(dict):
    pass


class Refuses:
    name = property(lambda self: "fixed")

    def __setitem__(self, key, value):
        raise KeyError(key)


class Box:
    def __init__(self):
        self.table = Table()
        self.table.marker = Value("table")
        self.items = [Value("item0"), Value("item1")]
        self.inner = Refuses()
        self.inner.marker = Value("inner")


def report(label):
    gc.collect()
    print(label, names)
    names.clear()


def swap(box):
    box.items[0], box.items[1] = box.items[1], box.items[0]
    print([item.name for item in box.items])


def pairs(box):
    box.table["a"], box.table["b"] = Value("a"), Value("b")
    box.table["n"], box.table["f"] = 1 << 70, 2.5
    print(sorted(box.table))


def call(box):
    def two():
        return Value("one"), Value("two")
    box.table["a"], box.table.other = two()
    (box.table["b"], [box.table["c"], *box.table.rest]) = Value("x"), [Value("y"), Value("z")]
    print(sorted(box.table), box.table.other.name, len(box.table.rest))


def loops(box):
    for box.table["loop"] in (Value("l1"), Value("l2")):
        pass
    for box.table.attribute in [Value("l3"), Value("l4")]:
        pass
    for box.items[Value("index")], box.table[(1, "key")] in [(Value("l5"), Value("l6"))]:
        pass
    print(box.table["loop"].name, box.table.attribute.name, box.items[0].name)


def refused(box):
    for attempt in range(2):
        try:
            if attempt:
                box.inner["k"], x = Value("r1"), Value("r2")
            else:
                box.inner.name, x = Value("r3"), Value("r4")
        except (AttributeError, KeyError) as error:
            print(type(error).__name__)


def contexts(box):
    class Manager:
        def __enter__(self):
            return Value("entered")

        def __exit__(self, *error):
            return False

    with Manager() as box.table["m"]:
        print(box.table["m"].name)


for action in (swap, pairs, call, loops, refused, contexts):
    box = Box()
    action(box)
    box = None
    report(action.__name__)
