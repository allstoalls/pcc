"""``yield from`` hands values, errors and the result between two iterators."""


def child(name):
    try:
        while True:
            try:
                got = yield name
                print(name, "got", got)
                if got == "stop":
                    return "result of " + name
            except ValueError as error:
                print(name, "caught", error)
    finally:
        print(name, "finally")


def parent():
    first = yield from child("a")
    print("first", first)
    pair = (yield from child("b")), (yield from [1, 2])
    print("pair", pair)
    return (yield from child("c")).upper()


g = parent()
print(next(g), g.send(1), g.throw(ValueError("v")), g.send("stop"))
print(g.send("stop"), next(g))
print(next(g))
try:
    g.send("stop")
except StopIteration as stop:
    print("end", stop.value)

g = parent()
next(g)
g.close()
try:
    next(g)
except StopIteration:
    print("closed")

g = parent()
next(g)
try:
    g.throw(KeyError("k"))
except KeyError as error:
    print("out", error)


class Iterator:
    def __init__(self, n):
        self.n = n

    def __iter__(self):
        return self

    def __next__(self):
        self.n -= 1
        if self.n < 0:
            raise StopIteration("iterator value")
        return self.n


def over(iterable):
    try:
        value = yield from iterable
        print("value", value)
    except AttributeError as error:
        print("attribute", error)
    except KeyError as error:
        print("key", error)


print(list(over(Iterator(2))), list(over("xy")), list(over({1: 2})), list(over(range(3))))
g = over(Iterator(3))
next(g)
try:
    g.send("no send")
except StopIteration:
    pass
g = over([1, 2])
next(g)
try:
    g.throw(KeyError("into a list"))
except StopIteration:
    pass
try:
    list(over(5))
except TypeError as error:
    print(error)


def tree(node):
    if node is None:
        return 0
    left, value, right = node
    count = yield from tree(left)
    yield value
    return count + 1 + (yield from tree(right))


def counted(node):
    total = yield from tree(node)
    yield "total %d" % total


print(list(counted((((None, 1, None), 2, None), 3, (None, 4, None)))))


def running():
    yield from me


me = running()
try:
    next(me)
except ValueError as error:
    print(error)


def lambdas():
    f = lambda: (yield 5)
    x = yield from f()
    return x


print(list(lambdas()))


def nested_try():
    for i in range(2):
        try:
            yield from child("n%d" % i)
        except KeyError:
            print("skip", i)
            continue
        finally:
            print("loop finally", i)


g = nested_try()
print(next(g))
print(g.throw(KeyError()))
g.close()
