"""``:=`` with ``await`` or ``yield`` in a condition, and closing a coroutine."""


class Later:
    def __init__(self, value):
        self.value = value

    def __await__(self):
        yield "wait"
        return self.value


async def double(x):
    return await Later(x * 2)


def run(coro):
    while True:
        try:
            coro.send(None)
        except StopIteration as stop:
            return stop.value


async def conditions(n):
    if n and (last := await double(n)):
        print("one", last)
    if (first := await double(n)) > 1 and (last := await double(first)):
        print("two", first, last)
    while (n := n - 1) and (seen := await double(n)):
        print("loop", n, seen)
    print([k := await double(3), k])
    value = (m := await double(4)) + m
    print(value, m)


run(conditions(3))


def gen(n):
    if n and (got := (yield n)):
        print("got", got)
    print("sent", (other := (yield 2)), other)


g = gen(1)
print(next(g), g.send("x"))
try:
    g.send("y")
except StopIteration:
    print("done")


async def cleaned(name):
    try:
        await Later(1)
    except GeneratorExit:
        print("exit", name)
        raise
    finally:
        print("finally", name)


c = cleaned("a")
c.send(None)
c.close()
c = cleaned("b")
c.send(None)
c = None
print("dropped")
c = cleaned("c")
c.send(None)
del c
print("end")
