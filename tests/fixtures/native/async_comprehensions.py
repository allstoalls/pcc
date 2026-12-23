"""Comprehensions with ``async for`` or ``await``, and aiter and anext."""


class Later:
    def __init__(self, value):
        self.value = value

    def __await__(self):
        yield "wait " + str(self.value)
        return self.value


async def double(x):
    return await Later(x * 2)


async def ticks(n):
    for i in range(n):
        yield await Later(i)


def run(coro):
    waits = []
    while True:
        try:
            waits.append(coro.send(None))
        except StopIteration as stop:
            print("  waits", waits)
            return stop.value


async def main(scale):
    print([await double(x) for x in range(3)])
    print({x: await double(x) for x in range(3)})
    print(sorted({await double(x) for x in range(3) if await double(x) > 0}))
    print([(a, b) for a in [await double(1), 5] for b in [await double(a)]])
    print([x * scale async for x in ticks(4)])
    print([x async for x in ticks(4) if x % 2])
    print({x: y async for x in ticks(3) for y in range(x)})
    print({x % 2 async for x in ticks(5)})
    print([[y async for y in ticks(x)] for x in range(4)])
    print([(x, y) for x in range(2) async for y in ticks(x + 1) if x or y])
    gen = (x + scale async for x in ticks(3))
    print(type(gen).__name__)
    async for x in gen:
        print("gen", x)
    gen = (await double(x) for x in range(3))
    print(type(gen).__name__, [x async for x in gen])
    gen = ([y async for y in ticks(x)] for x in range(3))
    print(type(gen).__name__, [x async for x in gen])
    gen = ((x, y) for x in range(2) async for y in ticks(x + 1))
    print(type(gen).__name__, [pair async for pair in gen])
    gen = (x + 1 for x in [await double(1), await double(2)])
    print(type(gen).__name__, list(gen))
    gen = (x for x in [y async for y in ticks(3)] if x)
    print(type(gen).__name__, list(gen))
    gen = ((y async for y in ticks(x)) for x in range(2))
    print(type(gen).__name__, [[y async for y in inner] for inner in gen])
    functions = [lambda: x async for x in ticks(3)]
    print([f() for f in functions])
    if [x async for x in ticks(2)] == [0, 1] and (last := [x async for x in ticks(1)]):
        print("condition", last)
    while len([x async for x in ticks(scale)]) > 8:
        scale -= 1
    print("scale", scale)
    print([seen := x async for x in ticks(3)], seen)
    return sum([x async for x in ticks(5)])


print(run(main(10)))


def outside(n):
    return (x async for x in ticks(n))


async def use():
    print([x async for x in outside(3)])
    it = aiter(outside(2))
    print(it is aiter(it))
    print(await anext(it), await anext(it), await anext(it, "none"))
    try:
        await anext(it)
    except StopAsyncIteration:
        print("stop")
    for function, value in ((aiter, 5), (anext, 5)):
        try:
            function(value)
        except TypeError as error:
            print(error)
    try:
        aiter()
    except TypeError as error:
        print(error)
    try:
        anext()
    except TypeError as error:
        print(error)
    try:
        anext(1, 2, 3)
    except TypeError as error:
        print(error)

    class Odd:
        def __aiter__(self):
            return 5

    try:
        aiter(Odd())
    except TypeError as error:
        print(error)


run(use())
gen = (x async for x in ticks(2))
print(run(anext(gen)))


async def nested():
    # An async comprehension makes the generator expression around it async.
    rows = ([x + y async for x in ticks(2)] for y in (10, 20))
    print([row async for row in rows])
    kept = (y for y in (1, 2, 3) if y in {x async for x in ticks(3)})
    print([y async for y in kept])
    both = ({x: y async for x in ticks(2)} async for y in ticks(2))
    print([row async for row in both])
    # A generator expression inside one does not.
    plain = (type((x async for x in ticks(1))).__name__ for y in (1,))
    print(list(plain))


run(nested())
