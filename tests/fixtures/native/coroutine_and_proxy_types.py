"""The class of a coroutine, and the errors of a mappingproxy."""


async def work():
    return 1


def check(o, t):
    return isinstance(o, t)


c = work()
T = type(c)
print(check(c, T), check(c, (T, int)), T is type(c), c.__class__ is T, check(c, object), check(1, T))
print(isinstance(c, T))
c.close()
d = work()
print(isinstance(c, T), isinstance(d, T), type(d) is T)
d.close()


class C:
    pass


proxy = {"a": 1}.keys().mapping


def attempt(f):
    try:
        print(f())
    except KeyError as e:
        print("KeyError:", e)


attempt(lambda: proxy["a"])
attempt(lambda: proxy["zz"])
attempt(lambda: C.__dict__["zz"])
attempt(lambda: proxy.__getitem__("zz"))
attempt(lambda: {}["zz"])
