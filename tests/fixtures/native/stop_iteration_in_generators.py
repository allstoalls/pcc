"""A StopIteration that leaves a generator or coroutine body is a RuntimeError."""


def gen(error):
    yield 1
    raise error


def inner():
    yield 1
    next(iter([]))
    yield 2


for error in (StopIteration(5), StopIteration(), StopAsyncIteration(6), ValueError(7), GeneratorExit()):
    g = gen(error)
    next(g)
    try:
        print("value", next(g))
    except BaseException as caught:
        print(repr(caught), repr(caught.__cause__), repr(caught.__context__), caught.__suppress_context__)

try:
    print(list(inner()))
except RuntimeError as caught:
    print(caught, repr(caught.__cause__))

g = gen(ValueError())
next(g)
try:
    g.throw(StopIteration(3))
except RuntimeError as caught:
    print(caught, repr(caught.__cause__))


def returns():
    yield 1
    return 9


def delegating():
    result = yield from returns()
    print("result", result)
    try:
        yield from gen(StopIteration(8))
    except RuntimeError as caught:
        print("caught", caught)


print(list(delegating()))


async def stops(error):
    raise error


for error in (StopIteration(5), StopAsyncIteration(6), ValueError(7)):
    try:
        stops(error).send(None)
    except Exception as caught:
        print(repr(caught), repr(caught.__cause__))
