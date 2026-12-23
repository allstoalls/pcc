"""What ``x = yield`` and ``x = yield from`` bind is released with x."""

import gc
import weakref

alive = 0


class Value:
    def __init__(self, name):
        global alive
        alive += 1
        self.name = name

    def __del__(self):
        global alive
        alive -= 1

    def __iter__(self):
        return iter((self.name, Value(self.name + "'")))


class Box:
    pass


def child(value):
    yield "child"
    return value


shared = None


def bindings(parameter, box):
    global shared
    name = yield 1
    name = yield 2
    name = yield from child(Value("delegated"))
    parameter = yield 3
    parameter = yield from child(Value("parameter"))
    shared = yield 4
    shared = yield from child(Value("shared"))
    box.attribute = yield 5
    box.attribute = yield from child(Value("attribute"))
    box.table = {}
    box.table["key"] = yield 6
    box.table["key"] = yield from child(Value("key"))
    first, second = yield 7
    [first, (second, *rest)] = yield from child((Value("first"), "xyz"))
    captured = yield from child(Value("captured"))
    show = lambda: captured.name
    yield show()
    captured = yield 8
    yield show()
    return [name.name, parameter.name, first.name, second, rest]


def drive(box):
    generator = bindings(Value("argument"), box)
    seen = [next(generator)]
    count = 0
    while True:
        count += 1
        try:
            seen.append(generator.send(Value("sent%d" % count)))
        except StopIteration as stop:
            return seen, stop.value


for _ in range(3):
    box = Box()
    print(drive(box))
    print(shared.name, box.attribute.name, box.table["key"].name)
    box = shared = None
    gc.collect()
    print("alive", alive)


def stopped(box):
    generator = bindings(Value("argument"), box)
    next(generator)
    for count in range(9):
        generator.send(Value("sent"))
    generator.close()


stopped(Box())
shared = None
gc.collect()
print("alive", alive)


def keeps():
    value = yield
    watcher = weakref.ref(value)
    yield watcher
    value = yield "rebinds"
    yield watcher() is None


generator = keeps()
next(generator)
watcher = generator.send(Value("watched"))
print(watcher().name)
print(next(generator), generator.send(None), watcher())
