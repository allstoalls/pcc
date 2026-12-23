"""A StopIteration raised inside a with statement leaves it unchanged."""

from contextlib import contextmanager


@contextmanager
def plain(name):
    print("enter", name)
    try:
        yield name
    finally:
        print("exit", name)


@contextmanager
def raises(error):
    yield
    raise error


def body(error):
    with plain("a"):
        raise error


for error in (StopIteration(1), StopAsyncIteration(2), ValueError(3), RuntimeError(4)):
    try:
        body(error)
    except Exception as caught:
        print(caught is error, repr(caught), repr(caught.__cause__))
    try:
        with raises(error):
            pass
    except Exception as caught:
        print(caught is error, repr(caught), repr(caught.__cause__))
    managers = [plain, raises]
    try:
        with managers[0]("b"):
            raise error
    except Exception as caught:
        print(caught is error, repr(caught), repr(caught.__cause__))


def reader(source):
    it = iter(source)
    while True:
        try:
            item = next(it)
        except StopIteration:
            return "read"
        yield item


def outer():
    print("outer", (yield from reader("ab")))


print(list(outer()))
