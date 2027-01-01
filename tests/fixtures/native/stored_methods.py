"""A method that a program keeps: what it is, what its calls do, and when it goes."""

import functools
import gc
import inspect
import threading
import types
import weakref


class Base:
    """A class with every kind of method."""

    shared = 3

    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return f"<{type(self).__name__} {self.name}>"

    def none(self):
        """Takes nothing."""
        return self.name

    def one(self, a):
        return self.name, a

    def two(self, a, b=7, *, c="c"):
        return self.name, a, b, c

    def many(self, *items, **more):
        return self.name, items, more

    def only_stars(*items, **more):
        return items, more

    @classmethod
    def made(cls, a, b=2):
        return cls.__name__, a, b

    @staticmethod
    def still(a=1):
        return a

    def numbers(self, count):
        for number in range(count):
            yield self.name, number

    def fails(self, a):
        raise ValueError(self.name, a)


class Derived(Base):
    def one(self, a):
        return ("derived", super().one(a))


class Items(list):
    pass


class Callable:
    def __call__(self, *items, **more):
        return "called", items, more


def shown(call):
    try:
        return call()
    except Exception as error:
        return type(error).__name__, str(error)


def loads(o, i):
    """One place loads from many objects."""
    return o.one(i), o.one, o.made, o.still, o.none


def calls(o, i):
    none, one, two, many, stars, made, still = o.none, o.one, o.two, o.many, o.only_stars, o.made, o.still
    print(none(), one(i), one(a=i), two(i), two(i, 8), two(i, c=9), two(b=i, a=1), two(*(1, 2), **{"c": 3}))
    print(many(), many(i), many(i, i + 1, k=i), many(**{"x": 1}), stars(), stars(i, k=2))
    print(made(i), made(i, b=3), made(b=i, a=4), still(), still(i), still(a=i))
    for call in (
        lambda: none(1), lambda: one(), lambda: one(1, 2), lambda: one(b=1), lambda: one(1, a=2), lambda: two(1, 2, 3),
        lambda: two(c=1), lambda: made(), lambda: made(1, 2, 3), lambda: made(nothing=1), lambda: o.fails(i), lambda: none(**{"k": 1}),
        lambda: one(*"ab"), lambda: one(1 // (i - i)),
    ):
        print(shown(call))
    print([list(o.numbers(3)), next(o.numbers(2))], list(map(one, [1, 2])), sorted([3, 1, 2], key=lambda n: o.one(-n)))
    print(functools.partial(two, 1, c=i)(5), functools.reduce(lambda total, n: total + len(o.many(n)[1]), range(5), 0))


def identity(o):
    method = o.one
    print(method == o.one, method is o.one, method != o.two, hash(method) == hash(o.one), method == Base("other").one)
    print(method.__self__ is o, method.__func__ is type(o).one, method.__name__, method.__qualname__, type(method) is types.MethodType)
    print(o.none.__doc__, o.two.__defaults__, o.two.__kwdefaults__, o.two.__code__.co_varnames[:4], o.two.__code__.co_argcount)
    print(repr(o.none), repr(o.made), inspect.signature(o.two), inspect.signature(o.made), inspect.ismethod(method), callable(method))
    print(o.made.__self__ is type(o), o.made == type(o).made, {o.one: 1}[o.one], isinstance(o.still, types.FunctionType))
    print(shown(lambda: method.nothing), bool(method), method.__module__ == __name__)
    for name in ("extra", "__name__", "__doc__", "__self__", "__func__", "__defaults__", "__dict__", "__code__"):
        print(shown(lambda: setattr(method, name, 1)), shown(lambda: delattr(method, name)))
    Base.one.note = "a note"
    print(Base("x").one.note)


def defaults(i):
    """A kept method has the defaults that its function has when it is called."""
    kept = Base("kept").two
    print(kept(i))
    Base.two.__defaults__ = (i + 20,)
    Base.two.__kwdefaults__ = {"c": "new"}
    print(kept(i), kept.__defaults__)
    Base.two.__defaults__ = (7,)
    Base.two.__kwdefaults__ = {"c": "c"}
    print(kept(i))


def changes(i):
    """A kept method stays what it was; a new load at the same place sees the change."""
    o = Base("changing")
    kept, original = o.one, Base.one
    seen = []
    for step in range(6):
        if step == 1:
            Base.one = lambda self, a: ("new", a)
        elif step == 2:
            o.one = "own value"
        elif step == 3:
            del o.one
            Base.one = property(lambda self: "a property")
        elif step == 4:
            Base.one = 5
        elif step == 5:
            Base.one = original
        load = o.one
        seen.append(load(i) if callable(load) else load)
    print(seen, kept(i))


def others(i):
    """Methods of things that are no function."""
    o = Base("others")
    bind = types.MethodType
    print(bind(Callable(), o)(i, k=1), bind(Base.one, o)(i), bind(Base, "given")(), bind(o.many, "first")(i, k=2), bind(print, "printed")(i))
    print(bind(len, [1, 2])(), bind(str.join, ",")(["a", "b"]), bind(bind(pow, 2), 3)(), bind(functools.partial(max, 1), 4)(i))
    print(shown(lambda: bind(len, 5)()), shown(lambda: bind(len, [1])(2)), shown(lambda: bind(5, 6)()), shown(lambda: bind(len, None)))
    twice = bind(o.one, 4)
    print(twice.__func__ == o.one, twice.__self__, shown(twice), twice == bind(o.one, 4), type(twice).__name__)
    print(hash(twice) == hash(bind(o.one, 4)), twice == bind(o.two, 4), bind(o.one, o) != bind(o.one, Base("others")))

    class Holder:
        instance = Callable()
        wrapped = classmethod(Callable())
        again = classmethod(o.many)
        shape = staticmethod(o.one)
        builtin = len

    holder = Holder()
    print(holder.instance(i), holder.wrapped(i)[2], holder.again(i)[1][1:], holder.shape(i), holder.builtin([1, 2]))


def builtin_members(i):
    items = Items([3, 1, 2])
    append, pop, index, sort = items.append, items.pop, items.index, items.sort
    append(i)
    print(pop(), index(1), sort(), items, sort(reverse=True), items, append.__name__, append.__self__ is items)
    for call in (lambda: index(), lambda: pop(1, 2), lambda: index("nothing"), lambda: pop(99), lambda: sort(1)):
        print(shown(call))
    append = [].append
    print(shown(lambda: append()), shown(lambda: append(1, 2)), shown(lambda: append(x=1)))
    text, number = "a-b", True
    split, conjugate = text.split, number.conjugate
    print(split("-"), split(sep="-", maxsplit=0), conjugate(), shown(lambda: conjugate(1)), shown(lambda: split(1, 2, 3)))


class Counted:
    alive = 0

    def __init__(self):
        Counted.alive += 1

    def __del__(self):
        Counted.alive -= 1

    def me(self):
        return self

    def drop(self, holder):
        """The call runs to its end although it drops the last method."""
        holder.clear()
        return Counted.alive, type(self).__name__


class Last:
    """Its instance has no other owner than the method that runs."""

    def leave(self, a, *more):
        global last
        last = None
        gc.collect()
        return type(self).__name__, a, more, last


def leaves():
    global last
    for call in (lambda: last(1), lambda: last(1, 2), lambda: last(a=3), lambda: last(*(4, 5))):
        last = Last().leave
        print(call())
    last = types.MethodType(Callable(), Counted())
    print(last(1)[0], Counted.alive)
    last = None
    print(Counted.alive)


def lifetime():
    o = Counted()
    kept, reference = o.me, weakref.ref(o)
    del o
    print(Counted.alive, kept() is reference(), reference() is not None)
    del kept
    print(Counted.alive, reference())
    cycle = Counted()
    cycle.method = cycle.me
    del cycle
    gc.collect()
    print(Counted.alive)
    holder = [Counted().drop]
    print(holder[0](holder), Counted.alive)
    for _ in range(2000):
        Counted().me()
        [Counted().me for _ in range(2)]
    gone = weakref.WeakMethod(Base("weak").none)
    there = Base("there")
    method = weakref.WeakMethod(there.none)
    print(Counted.alive, gone(), method()())


class Adder:
    def __init__(self):
        self.total = 0
        self.lock = threading.Lock()

    def add(self, n):
        with self.lock:
            self.total += n

    def work(self, count):
        for n in range(count):
            method = self.add
            method(n)


def threads():
    adder = Adder()
    workers = [threading.Thread(target=adder.work, args=(500,)) for _ in range(4)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    print(adder.total)


for i in range(3):
    for o in (Base("b"), Derived("d"), Base("e")):
        print(loads(o, i)[0], [method == again for method, again in zip(loads(o, i)[1:], loads(o, i)[1:])])
        print([shown(method) for method in loads(o, i)[1:]])
    calls(Base("b"), i)
    defaults(i)
    changes(i)
    others(i)
    builtin_members(i)
identity(Base("b"))
identity(Derived("d"))
lifetime()
leaves()
threads()
