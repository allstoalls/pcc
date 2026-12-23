"""Reading a generator's local before it is bound raises UnboundLocalError."""

import asyncio


def show(label, action):
    try:
        print(label, action())
    except Exception as error:
        print(label, type(error).__name__, error)


def branch(flag):
    if flag:
        x = 1
    yield 0
    yield x


def later(flag):
    yield 0
    if flag:
        yield x
    x = 2
    yield x


def removed(x):
    yield x
    del x
    yield 1
    try:
        yield x
    except UnboundLocalError as error:
        yield str(error)
    x = 5
    yield x


def twice():
    x = [1]
    del x
    yield 0
    del x


def loop(items):
    for x in items:
        yield x
    yield "after", x


def loop_del(items):
    for i in items:
        if i > 1:
            yield x
            del x
        x = i
        yield "set", x


def handler(kind):
    try:
        if kind:
            raise ValueError(kind)
    except ValueError as error:
        yield repr(error)
    yield error


def in_try(flag):
    try:
        if flag:
            raise KeyError("k")
        y = 1
        yield y
    except KeyError:
        pass
    finally:
        yield "finally"
    yield y


def imported(flag):
    if flag:
        import math
        from math import floor as fl
    yield 0
    yield math.sqrt(4.0), fl(2.5)


def defined(flag):
    if flag:
        def f():
            return "f"

        class C:
            pass
    yield 0
    yield f()
    yield C.__name__


def walrus(flag):
    if flag and (n := 5):
        yield n
    yield n


def walrus_comp(items):
    out = [last := v for v in items]
    yield out
    yield last


def comp_uses(flag):
    if flag:
        k = 3
    yield 0
    yield [k + v for v in range(2)]


def lam_uses(flag):
    if flag:
        k = 3
    yield 0
    yield (lambda: k)()


def augmented(flag):
    if flag:
        total = 1
    yield 0
    total += 1
    yield total


def unpacked(flag):
    if flag:
        a, (b, *c) = 1, (2, 3)
    yield 0
    yield a, b, c


def withed(flag):
    class Ctx:
        def __enter__(self):
            return 7

        def __exit__(self, *info):
            return True
    if flag:
        with Ctx() as w:
            yield w
            raise ValueError
    yield w


def nested(flag):
    if flag:
        cell = 1

    def read():
        return cell
    yield 0
    yield read()
    yield cell


def nonlocal_set():
    def put():
        nonlocal cell
        cell = 9
    yield 0
    put()
    yield cell
    del cell
    yield 1
    yield cell


def shadow(flag):
    if flag:
        len = 3
    yield 0
    yield len


def attr_and_index(flag):
    if flag:
        box = {"a": [1]}
    yield 0
    box["a"][0] = 4
    yield box["a"]
    yield box.get("a")


def deleg(flag):
    if flag:
        src = [1, 2]
    yield from src


def early():
    return z
    yield
    z = 1


async def co(flag):
    if flag:
        v = 1
    await asyncio.sleep(0)
    return v


def many(n):
    # The marker must hold across many suspensions.
    for i in range(n):
        if i == n - 1:
            found = i
        yield i
    yield found


for flag in (True, False):
    for function in (branch, later, in_try, imported, defined, walrus, comp_uses, lam_uses, augmented,
                     unpacked, withed, nested, shadow, attr_and_index, deleg):
        def drain():
            got = []
            try:
                for item in function(flag):
                    got.append(item)
            finally:
                print(function.__name__, flag, got)
            return "done"
        show(function.__name__, drain)
    show("co", lambda: asyncio.run(co(flag)))
show("removed", lambda: list(removed(3)))
show("twice", lambda: list(twice()))
show("loop", lambda: list(loop([1, 2])))
show("loop empty", lambda: list(loop([])))
show("loop del", lambda: list(loop_del([1, 2, 3])))
show("loop del", lambda: list(loop_del([2])))
show("handler", lambda: list(handler("v")))
show("handler", lambda: list(handler("")))
show("walrus comp", lambda: list(walrus_comp([1, 2])))
show("walrus comp", lambda: list(walrus_comp([])))
show("nonlocal", lambda: list(nonlocal_set()))
show("early", lambda: list(early()))
show("many", lambda: sum(many(2000)))
