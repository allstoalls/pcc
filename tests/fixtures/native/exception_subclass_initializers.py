"""Classes over the builtin exceptions with an __init__ of their own.

Printed and compared with CPython."""
import copy
import gc
import weakref


def show(label, action):
    try:
        print(label, action())
    except BaseException as error:
        print(label, "raised", type(error).__name__, error)


class Log:
    def __init__(self, *args, **kwargs):
        print("Log", args, sorted(kwargs.items()))
        super().__init__(*args, **kwargs)


class One(Exception):
    def __init__(self, x):
        super().__init__(x)
        self.x = x


class None_(ValueError):
    def __init__(self, x):
        super().__init__()
        self.x = x


class Two(Exception):
    def __init__(self, x, y):
        super().__init__(x, y)


class Many(Exception):
    def __init__(self, n):
        super().__init__(0, 1, 2, 3, 4, 5, 6, n)


class More(Exception):
    def __init__(self, n):
        super().__init__(0, 1, 2, 3, 4, 5, 6, 7, 8, n)


class Named(Exception):
    def __init__(self, x):
        Exception.__init__(self, x, "named")


class Base(Exception):
    def __init__(self, *args):
        BaseException.__init__(self, *args)


class Star(Exception):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)


class Child(One):
    def __init__(self, x):
        super().__init__(x)
        self.args = self.args + ("child",)


class Mixed(One, Log):
    pass


class Between(Exception):
    def __init__(self, x):
        super().__init__("between", x)


class Side(Between, Star):
    pass


class Slots(Exception):
    __slots__ = ("x",)

    def __init__(self, x):
        self.x = x
        super().__init__(x)


def describe(error):
    return type(error).__name__, error.args, str(error), repr(error)


def plain():
    for error in (One(1), One("text"), One(None), One(()), One((1, 2)), None_(3), Two(1, "b"), Two((), None),
                  Many(7), More(9), Named("n"), Base(), Base(1), Base(1, 2), Star(), Star(5), Child("c"),
                  Slots("s"), Side("x")):
        print(describe(error))
    print(Slots("s").x, One(4).x, None_(3).x)
    show("mixed", lambda: describe(Mixed(1)))
    one = One((1, 2))
    print(one.args[0] is one.x)


def raised():
    def catch(make):
        try:
            try:
                raise KeyError("first")
            except KeyError as first:
                raise make() from first
        except Exception as error:
            return describe(error), error.__cause__, error.__context__, error.__suppress_context__

    for make in (lambda: One("x"), lambda: Two(1, 2), lambda: Child(3), lambda: None_(0)):
        print(catch(make))


def again():
    error = Two(1, 2)
    error.note = "kept"
    error.__init__(3, 4)
    print(error.args, error.note)
    Exception.__init__(error)
    print(error.args, str(error) == "")
    Exception.__init__(error, "one")
    print(error.args, str(error))
    Exception.__init__(error, ("a", "b"))
    print(error.args, str(error))
    Exception.__init__(error, "a", "b")
    print(error.args, str(error))
    Exception.__init__(error, "a", "b")
    print(error.args, str(error))
    error.args = [1]
    print(error.args)
    Exception.__init__(error, error)
    print(error.args[0] is error, len(error.args))
    Exception.__init__(error)
    plain_error = ValueError(1)
    ValueError.__init__(plain_error, 2, 3)
    print(plain_error.args)
    plain_error.__init__("again")
    print(plain_error.args, Exception.__init__(plain_error, 5), plain_error.args)
    stop = SystemExit(3)
    Exception.__init__(stop, 4)
    print(stop.args, stop.code)


def wrong():
    show("keyword", lambda: Star(1, a=2))
    show("keyword only", lambda: Star(a=2))
    show("receiver", lambda: Exception.__init__(1, 2))
    show("receiver list", lambda: Exception.__init__([], 2))
    show("none", lambda: Exception.__init__())
    show("object", lambda: Exception.__init__(object()))
    show("class", lambda: Exception.__init__(Exception, 1))
    show("os", lambda: OSError.__init__(ValueError(1), 2))
    show("key", lambda: KeyError.__init__(ValueError(1), 2))
    show("stop", lambda: StopIteration.__init__(ValueError(1), 2))
    show("exact", lambda: ValueError.__init__(KeyError(1), 2))
    show("keywords of base", lambda: Exception.__init__(One(1), 2, **{"a": 1}))
    show("empty keywords", lambda: (Exception.__init__(One(1), 2, **{}),))


class Key(KeyError):
    def __init__(self, key):
        super().__init__(key)
        self.key = key


class Os(OSError):
    def __init__(self, number, text, name=None):
        super().__init__(number, text, name)
        self.text = text


class OsOne(OSError):
    def __init__(self, text):
        super().__init__(text)


class OsNew(OSError):
    def __new__(cls, text):
        return super().__new__(cls, 2, text)

    def __init__(self, text):
        super().__init__(5, "ignored?")


class Import(ImportError):
    def __init__(self, message, name=None, path=None):
        super().__init__(message, name=name, path=path)


class Attribute(AttributeError):
    def __init__(self, message, name, obj):
        super().__init__(message, name=name, obj=obj)


class Name(NameError):
    def __init__(self, name):
        super().__init__("no " + name, name=name)


class Syntax(SyntaxError):
    def __init__(self, message, *details):
        super().__init__(message, details if details else None)


class SyntaxOne(SyntaxError):
    def __init__(self, message):
        super().__init__(message)


class Stop(StopIteration):
    def __init__(self, value):
        super().__init__(value, "more")


class Exit(SystemExit):
    def __init__(self, *codes):
        super().__init__(*codes)


class Interrupt(KeyboardInterrupt):
    def __init__(self, reason):
        super().__init__(reason)


class Group(ExceptionGroup):
    def __init__(self, message, errors):
        super().__init__(message, errors)
        self.count = len(errors)


def families():
    key = Key(("a", 1))
    print(describe(key), key.key)
    for error in (Os(2, "gone", "file"), Os(13, "no"), OsOne("text"), OsNew("made")):
        print(describe(error), error.errno, error.strerror, error.filename)
    for error in (Import("m"), Import("m", "n"), Import("m", "n", "p")):
        print(describe(error), error.msg, error.name, error.path)
    error = Attribute("m", "n", 5)
    print(describe(error), error.name, error.obj)
    print(describe(Name("x")), Name("x").name)
    error = Syntax("bad", "file", 3, 4, "text")
    print(error.args, error.msg, error.filename, error.lineno, error.offset, error.text, str(error))
    print(SyntaxOne("bad").msg, SyntaxOne("bad").args, SyntaxOne("bad").lineno)
    print(describe(Stop(4)), Stop(4).value)
    for error in (Exit(), Exit(3), Exit(3, 4), Exit(None)):
        print(describe(error), error.code)
    print(describe(Interrupt("i")))
    group = Group("g", [ValueError(1), One(2)])
    print(group.message, group.exceptions, group.count, group.args)
    error = Stop(4)
    Exception.__init__(error, 9)
    print(error.args, error.value)
    StopIteration.__init__(error, 7)
    print(error.args, error.value)
    show("import keyword", lambda: ImportError.__init__(Import("m"), "x", bad=1))

    def values():
        yield 1
        return "result"

    iterator = values()
    next(iterator)
    try:
        next(iterator)
    except StopIteration as stop:
        print(stop.value, stop.args)


class Loud:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        print("gone", self.name)


def lifetimes():
    error = One(Loud("first"))
    del error.x
    Exception.__init__(error, "second")
    print(error.args)
    loud = Loud("third")
    Exception.__init__(error, loud, loud)
    del loud
    print("held", len(error.args))
    error.args = ()
    print("empty", error.args)

    class Looks:
        def __del__(self):
            print("sees", error.args)

    Exception.__init__(error, Looks())
    Exception.__init__(error, "after", 2)
    Exception.__init__(error, Looks(), 1)
    Exception.__init__(error, "after")

    cycle = One(1)
    Exception.__init__(cycle, cycle)
    cycle.x = None
    seen = weakref.ref(cycle)
    del cycle
    gc.collect()
    print("cycle", seen() is None)


def moves():
    error = One([1, 2])
    other = copy.copy(error)
    print(other.args, other.x is error.x, type(other).__name__)
    called = One.__init__
    called(other, 8)
    print(other.args, other.x)
    initialize = other.__init__
    initialize(9)
    print(other.args, other.x)
    bound = super(One, other).__init__
    print(bound(1, 2, 3), other.args)
    print(bound(), other.args)
    show("bound keyword", lambda: bound(1, a=1))

    class Later(Exception):
        pass

    def initialize_later(self, x):
        super(Later, self).__init__(x, "later")

    Later.__init__ = initialize_later
    print(describe(Later(1)))
    created = Later.__new__(Later, 5, 6)
    print(created.args)
    created.__init__(7)
    print(created.args)


def many():
    total = 0
    for index in range(3000):
        try:
            raise Two(index, One(index))
        except Two as error:
            total += error.args[0] + error.args[1].args[0]
    print(total)


class Order(Exception):
    def __init__(self, x):
        super().__init__(note("a"), note("b"), x)


def note(name):
    print("argument", name)
    return name


for part in (plain, raised, again, wrong, families, lifetimes, moves, many):
    print("==", part.__name__)
    part()
print("== order")
print(Order(1).args)
