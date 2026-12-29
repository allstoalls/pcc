"""Names a lambda reads from its module, and lambdas that yield."""
import collections.abc


def refused(call):
    try:
        call()
    except NameError as error:
        return str(error)


def plain():
    return missing


def outer():
    return lambda: missing + 1


print(refused(plain), refused(outer()), refused(lambda: (missing, 1)))


def late():
    read = lambda: value
    first = refused(read)
    value = 3
    return first, read()


print(late())


def define():
    global Made

    class Made:
        pass
    return lambda n: (Made().__class__.__name__, n)


print(define()(2))
generator = (lambda: (yield))()
print(isinstance(generator, collections.abc.Generator), next(generator))
pairs = lambda items: (yield from items)
print(list(pairs([1, 2])), pairs.__name__, pairs.__qualname__)


def counted(n):
    return lambda k, step=2: (yield n + k + step)


print(list(counted(3)(4)), counted(1).__qualname__)


class Reader:
    def items(self, n):
        return [make() for make in (lambda: (yield self), lambda: (yield n))]


reader = Reader()
print([list(item) == [reader] for item in reader.items(1)])


class Keyed:
    def __init__(self, key):
        self.__key = key

    each = lambda self, step=2: (yield self.__key + step)


print(list(Keyed(3).each()), list(Keyed(3).each(4)), "__pcc_lambda1__" in vars(Keyed))
