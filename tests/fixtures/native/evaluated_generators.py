"""Generators, coroutines and async generators in source that runs at run time,
and the errors that compiled ones share with them."""
import asyncio
import sys

CASES = {
    "protocol": """
def talk():
    seen = []
    try:
        while True:
            try:
                got = yield len(seen)
            except KeyError as error:
                got = 'caught ' + str(error)
            seen.append(got)
    except ValueError as error:
        yield ('stopping', str(error), sys.exception() is error)
        return seen
    finally:
        log.append('closed')
g = talk()
log.append([next(g), g.send('a'), g.throw(KeyError('k')), g.send('b')])
log.append(g.throw(ValueError('v')))
try:
    next(g)
except StopIteration as stop:
    log.append(stop.value)
h = talk()
next(h)
log.append((h.close(), next(h, 'finished'), list(h)))
try:
    talk().send(1)
except TypeError as error:
    log.append(str(error))
""",
    "delegation": """
def inner():
    try:
        x = yield 1
        y = yield x * 2
    except LookupError as error:
        yield 'inner ' + type(error).__name__
        y = 7
    return y + 1
def outer():
    result = yield from inner()
    log.append(('result', result))
    result = yield from [result, 'list']
    log.append(('empty', result))
    return (yield from iter(()))
g = outer()
log.append([next(g), g.send(5), g.send(9), next(g), next(g, 'end')])
g = outer()
log.append([next(g), g.throw(IndexError()), next(g), next(g)])
g.close()
class Iterator:
    def __iter__(self): return self
    def __next__(self): return 'own'
    def send(self, value): return ('sent', value)
    def throw(self, error): return ('thrown', type(error).__name__)
    def close(self): log.append('close called')
def through(): yield from Iterator()
g = through()
log.append([next(g), g.send(3), g.throw(KeyError())])
g.close()
""",
    "expressions": """
def noted(value):
    log.append(value)
    return value
g = (noted(a) + b for a in noted([1, 2]) for b in noted((10, 20)) if a + b != 21)
log.append('made')
log.append(list(g))
log.append(sum(x * x for x in range(5)))
g = (yielded for yielded in 'abc')
log.append((next(g), g.close(), list(g)))
log.append([(lambda: i)() for i in range(3)])
log.append(list((i, j) for i in range(3) for j in range(i)))
try:
    list(1 // x for x in (1, 0))
except ZeroDivisionError as error:
    log.append(str(error))
try:
    (x for x in 5)
except TypeError as error:
    log.append(str(error))
""",
    "errors": """
def stops(): raise StopIteration(4); yield
try:
    next(stops())
except RuntimeError as error:
    log.append((str(error), type(error.__cause__).__name__))
def stubborn():
    try:
        yield
    finally:
        yield 'more'
g = stubborn()
next(g)
try:
    g.close()
except RuntimeError as error:
    log.append(str(error))
def itself():
    try:
        next(g)
    except ValueError as error:
        yield str(error)
g = itself()
log.append(next(g))
def handled():
    try:
        1 // 0
    except ZeroDivisionError:
        yield type(sys.exception()).__name__
        raise
g = handled()
log.append((next(g), sys.exception()))
try:
    next(g)
except ZeroDivisionError as error:
    log.append((str(error), error.__context__))
try:
    raise KeyError('outer')
except KeyError:
    def bare(): yield sys.exception()
    log.append(type(next(bare())).__name__)
""",
    "managers": """
class Manager:
    def __enter__(self): log.append('enter'); return self
    def __exit__(self, kind, error, trace): log.append(('exit', kind and kind.__name__)); return kind is KeyError
def held():
    with Manager() as m:
        yield 'in'
        raise KeyError
    yield 'after'
    for i in range(3):
        with m:
            if i == 1:
                return i
            yield i
log.append(list(held()))
g = held()
next(g)
g.close()
def nested():
    total = 0
    while total < 6:
        try:
            total += (yield total) or 1
            if total == 3:
                continue
            if total == 5:
                break
        finally:
            log.append(('finally', total))
    else:
        yield 'else'
log.append(list(nested()))
""",
    "coroutines": """
class Value:
    def __init__(self, value): self.value = value
    def __await__(self):
        got = yield self.value
        return (self.value, got)
async def add(a, b):
    first = await Value(a)
    second = await Value(b)
    return first, second
c = add(1, 2)
log.append((c.send(None), c.send('x')))
try:
    c.send('y')
except StopIteration as stop:
    log.append(stop.value)
async def failing():
    try:
        await Value(1)
    except ValueError as error:
        return 'handled ' + str(error)
c = failing()
c.send(None)
try:
    c.throw(ValueError('bad'))
except StopIteration as stop:
    log.append(stop.value)
c = add(1, 2)
c.close()
async def wrong(): await 5
try:
    wrong().send(None)
except TypeError as error:
    log.append(str(error))
""",
    "async": """
class Manager:
    async def __aenter__(self): await asyncio.sleep(0); log.append('aenter'); return 'm'
    async def __aexit__(self, kind, error, trace): log.append(('aexit', kind and kind.__name__)); return kind is KeyError
class Count:
    def __init__(self, n): self.n = n
    def __aiter__(self): return self
    async def __anext__(self):
        if not self.n: raise StopAsyncIteration
        self.n -= 1
        await asyncio.sleep(0)
        return self.n
async def numbers(n):
    try:
        for i in range(n):
            got = yield i
            if got: log.append(('got', got))
            await asyncio.sleep(0)
    finally:
        log.append('generator done')
async def main():
    async with Manager() as m:
        log.append(m)
        raise KeyError
    async for i in Count(2): log.append(i)
    else: log.append('else')
    async for i in numbers(3):
        if i == 1: continue
        log.append(i)
    log.append([i * j async for i in numbers(3) for j in (1, 2)])
    log.append({i async for i in Count(3) if i} == {1, 2})
    log.append({i: await asyncio.sleep(0, i + 1) async for i in Count(2)})
    log.append([await asyncio.sleep(0, i) for i in range(3)])
    lazy = (i + 1 async for i in Count(2))
    log.append([i async for i in lazy])
    g = numbers(5)
    log.append((await g.__anext__(), await g.asend('hi')))
    try:
        await g.athrow(ValueError('stop'))
    except ValueError as error:
        log.append(str(error))
    g = numbers(5)
    await g.__anext__()
    await g.aclose()
    log.append(await asyncio.gather(asyncio.sleep(0, 'a'), numbers(1).__anext__()))
    return 'main done'
log.append(asyncio.run(main()))
""",
    "aiter and anext": """
async def numbers():
    yield 1
    yield 2
async def main():
    steps = aiter(numbers())
    log.append((await anext(steps), await anext(steps, 'none'), await anext(steps, 'none')))
    try:
        await anext(steps)
    except StopAsyncIteration:
        log.append('stopped')
asyncio.run(main())
for call in (aiter, anext):
    try:
        call(3)
    except TypeError as error:
        log.append(str(error))
""",
}


def run(name):
    log = []
    names = {"log": log, "sys": sys, "asyncio": asyncio, "__name__": name}
    try:
        exec(CASES[name], names)
    except Exception as error:
        log.append(("ended with", type(error).__name__, str(error)))
    print(name)
    for item in log:
        print("   ", item)


def top_level_await():
    async def answer():
        return 42

    names = {"answer": answer, "asyncio": asyncio, "found": []}
    code = compile("x = await answer()\nfound.append(x)\nasync with asyncio.Lock(): found.append('locked')\n",
                   "<session>", "exec", 0x2000)
    asyncio.run(eval(code, names))
    print(names["found"], names["x"])
    print(asyncio.run(eval(compile("await answer() + 1", "<session>", "eval", 0x2000), names)))
    print(eval(compile("1 + 1", "<session>", "eval", 0x2000), names))


def types_of_calls():
    names = {}
    exec("def g(): yield\nasync def c(): pass\nasync def a(): yield\ndef e(): return (i for i in ())", names)
    made = [names[name]() for name in "gcae"]
    print([type(item).__name__ for item in made])
    made[1].close()


def refusals():
    def generator():
        yield

    async def waits(value):
        return await value

    for refused in (lambda: generator().send(1), lambda: generator().throw(5), lambda: waits(5).send(None),
                    lambda: waits(None).send(None), lambda: waits([]).send(None)):
        try:
            refused()
        except TypeError as error:
            print(error)
    unstarted = waits(5)
    for refused in (lambda: unstarted.send(1), lambda: unstarted.throw(5)):
        try:
            refused()
        except TypeError as error:
            print(error)
    unstarted.close()


for case in CASES:
    run(case)
refusals()
top_level_await()
types_of_calls()
