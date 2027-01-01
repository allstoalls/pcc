"""A class method called through an object, with arguments that are worked out after it was found.

Python finds the method and its class first. What an argument then does to the
object, to the class or to the program's names changes nothing in that call.
Each call runs several times: the first time a lookup decides, and later what
the place has kept.
"""
import gc
import weakref

log = []


def note(what, value):
    log.append(what)
    return value


def fails(what):
    log.append(what)
    raise KeyError(what)


class Base:
    @classmethod
    def made(cls, a):
        return (cls.__name__, a)

    @classmethod
    def pair(cls, a, b=5):
        return (cls.__name__, a, b)

    @classmethod
    def many(cls, first, *rest, key=3, **more):
        return (cls.__name__, first, rest, key, sorted(more.items()))

    @classmethod
    def wide(cls, a, b, c, d, e, f, g, h):
        return (cls.__name__, a + b + c + d, e + f + g + h)

    @classmethod
    def steps(cls, n):
        for i in range(n):
            yield (cls.__name__, i)

    @classmethod
    def broken(cls, a):
        raise ValueError(cls.__name__, a)

    @classmethod
    def again(cls, n):
        o = cls()
        return [] if n == 0 else [n, *o.again(n - 1)]

    @staticmethod
    def still(a, b=1):
        return ("static", a, b)

    def plain(self, a):
        return (type(self).__name__, "plain", a)

    shown = classmethod(repr)
    typed = classmethod(lambda cls, a: (cls, a))

    # Names that lists, dicts and strings have as well.
    @classmethod
    def get(cls, a, b=None):
        return ("get", cls.__name__, a, b)

    @classmethod
    def index(cls, a):
        return ("index", cls.__name__, a)

    @classmethod
    def append(cls, a):
        return ("append", cls.__name__, a)

    @classmethod
    def extend(cls, a):
        return ("extend", cls.__name__, a)

    @classmethod
    def count(cls, a):
        return ("count", cls.__name__, a)

    @classmethod
    def pop(cls, a):
        return ("pop", cls.__name__, a)

    @classmethod
    def strip(cls, a):
        return ("strip", cls.__name__, a)

    @classmethod
    def join(cls, a):
        return ("join", cls.__name__, a)

    @classmethod
    def ljust(cls, a):
        return ("ljust", cls.__name__, a)

    @classmethod
    def decode(cls, a):
        return ("decode", cls.__name__, a)

    @classmethod
    def find(cls, a):
        return ("find", cls.__name__, a)

    @classmethod
    def send(cls, a):
        return ("send", cls.__name__, a)


class Derived(Base):
    @classmethod
    def made(cls, a):
        return ("derived", super().made([a]))


class Own(Base):
    def __init__(self):
        self.made = lambda a: ("own", a)


class Asked(Base):
    def __getattribute__(self, name):
        log.append("asked " + name)
        return object.__getattribute__(self, name)


def shapes(o, i):
    yield o.made(i + 1)
    yield o.pair(i + 1)
    yield o.pair(i + 1, i * 2)
    yield o.many(i + 1)
    yield o.many(i + 1, i + 2, i + 3)
    yield o.wide(i + 1, i + 2, i + 3, i + 4, i + 5, i + 6, i + 7, i + 8)
    yield list(o.steps(i + 2))
    yield o.again(i + 2)
    yield o.still(i + 1)
    yield o.still(i + 1, i + 2)
    yield o.plain(i + 1)
    yield o.typed(i + 1)[1]


def one_after_the_other(o, i):
    return [
        o.made(i + 1), o.pair(i + 1, i - 1), o.still(i + 1), o.plain(i + 1), o.get(i + 1), o.get(i + 1, i + 2),
        o.index(i + 1), o.append(i + 1), o.extend([i + 1]), o.count(i + 1), o.pop(i + 1), o.strip(str(i + 1)),
        o.join([i + 1]), o.ljust(i + 1), o.decode(str(i + 1)), o.find(i + 1), o.send(i + 1),
    ]


def inside(o, i):
    a = o.made(o.made(o.made(i + 1)))
    b = {"x": o.made(i + 1), o.pair(i + 2): [o.pair(i + 1, o.still(i + 1))]}
    c = f"{o.made(i + 1)} and {o.made(i + 2)!r:>24}"
    d = o.pair(i + 1)[1] + o.pair(i + 2)[1] if o.made(i + 1) != o.made(i + 2) else None
    return a, b, c, d, str(o.made(i + 1)) + str(o.made(i + 2)), (o.made(i + 1), *o.made(i + 2))


def refused(o, i):
    answers = []
    for call in (
        lambda: o.made(i + 1, i + 2),
        lambda: o.broken(i + 1),
        lambda: o.shown(i + 1),
        lambda: o.nothing(fails("argument of nothing")),
        lambda: o.made(fails("argument")),
        lambda: o.pair(i + 1, fails("second")),
        lambda: o.made(o.broken(i + 1)),
        lambda: [o.made(i + 1), o.made(fails("in a list"))],
    ):
        try:
            answers.append(call())
        except Exception as error:
            answers.append((type(error).__name__, str(error)))
    try:
        o.made(fails("in a try"))
    except KeyError as error:
        answers.append(repr(error))
    try:
        r = o.made(i + 1)
        r = o.broken(r)
    except ValueError as error:
        answers.append((r, repr(error)))
    return answers


class First:
    @classmethod
    def made(cls, a):
        return ("first", cls.__name__, a)


class Second:
    @classmethod
    def made(cls, a):
        return ("second", cls.__name__, a)


class Callable:
    def __call__(self, *given):
        return ("called", [getattr(a, "__name__", a) for a in given])


def other_class(o, cls):
    o.__class__ = cls
    return "changed"


def other_method(cls, method):
    cls.made = method
    return "replaced"


def nothing():
    return "nothing"


def known(o, last):
    """Calls at one place, where the class is known from the second on. The
    argument of the last one does something."""
    return [o.made(last() if step == 3 else step) for step in range(4)]


def changed():
    o = First()
    out = [known(o, lambda: other_class(o, Second)), known(o, lambda: other_class(o, First))]
    kept = First.__dict__["made"]
    for method in (classmethod(lambda cls, a: ("new", cls.__name__, a)), staticmethod(lambda a: ("new static", a)),
                   lambda self, a: ("new plain", a), classmethod(Callable()), kept):
        try:
            out.append(known(o, lambda: other_method(First, method)))
        except TypeError as error:
            out.append(str(error))
    out.append(known(o, nothing))
    for step in range(4):
        out.append(o.made((o := None, step) if step == 3 else step))
    out.append(o)
    o = First()
    for step in range(6):
        if step == 3:
            o.made = lambda a: ("own", a)
        elif step == 5:
            del o.made
        out.append(o.made(step + 1))
    return out


def last_class(error):
    """The last call has the last reference to the class."""
    class Short:
        @classmethod
        def made(cls, a):
            if a is True and error:
                raise ValueError(a)
            return (cls.__name__, a, gone() is cls)

    gone = weakref.ref(Short)
    o = Short()
    del Short

    def leave():
        o.__class__ = First
        gc.collect()
        return gone() is not None

    try:
        answer = known(o, leave)
    except ValueError as raised:
        answer = str(raised)
    gc.collect()
    return answer, gone() is None, type(o).__name__


class Tracked:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        log.append("gone " + self.name)

    @classmethod
    def made(cls, a):
        log.append("made")
        return a


def temporary(i):
    r = Tracked("receiver").made(note("argument", i))
    s = Tracked("other").made(Tracked("argument"))
    name = s.name
    del s
    return r, name


def objects():
    for i in range(3):
        for o in (Base(), Derived(), Own(), Asked()):
            print(i, list(shapes(o, i)))
            print(i, one_after_the_other(o, i))
            print(i, inside(o, i))
            print(i, refused(o, i))
    print(len(log), log[:40])


objects()
log.clear()
for i in range(2):
    print(changed())
    print(last_class(False), last_class(True))
for i in range(3):
    print(temporary(i))
print(log)
