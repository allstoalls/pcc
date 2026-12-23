"""Subclasses of the builtin exceptions that have members of their own.

OSError, ImportError, AttributeError, StopIteration and SystemExit fill errno,
name, value and the like in their __init__ (OSError in __new__ too). A
subclass reaches them through super(), below a mixin as well, and stores its
own attributes beside them.
"""

import copy
import pickle

OS = ("errno", "strerror", "filename", "filename2")
IMPORT = ("msg", "name", "path", "name_from")


def show(error, *names):
    members = []
    for name in names:
        try:
            members.append((name, getattr(error, name)))
        except AttributeError as missing:
            members.append((name, "missing", str(missing)))
    print(type(error).__name__, str(error), repr(error), error.args, *members)


def refused(call):
    try:
        print("accepted", call())
    except Exception as error:
        print(type(error).__name__, error)


class Mixin:
    label = "mixin"


class Plain(OSError):
    pass


class Below(OSError):
    def __init__(self, *args):
        super().__init__(*args)

    def __str__(self):
        return "<" + super().__str__() + ">"

    def __repr__(self):
        return "[" + super().__repr__() + "]"


class Mixed(Mixin, OSError):
    def __init__(self, *args):
        super().__init__(*args)


class Silent(OSError):
    def __init__(self, *args):
        pass


class Shorter(OSError):
    def __init__(self, *args):
        super().__init__(*args[:2])


class Lost(Mixin, FileNotFoundError):
    pass


class Connection(OSError):
    def __init__(self, code, note):
        self.errno = code
        self.note = note
        super().__init__(note)


def os_errors():
    for args in ((), ("m",), (2, "x"), (2, "x", "f"), (2, "x", "f", None, "g"),
                 (None, None), (2, "x", None), (1, 2, 3, 4, 5, 6)):
        for cls in (Plain, Below, Mixed, Lost):
            show(cls(*args), *OS)
    show(Silent(2, "x", "f"), *OS)
    show(Shorter(2, "x", "f"), *OS)
    error = Connection(5, "note")
    show(error, *OS)
    print(error.errno, error.strerror, error.note, vars(error))
    error.errno = 7
    print(error.errno, vars(error))

    error = Shorter(1, "a")
    OSError.__init__(error, 9, "z", "file")
    show(error, *OS)
    OSError.__init__(error, 8, "y")
    show(error, *OS)
    del error.errno
    error.strerror = "set"
    show(error, *OS)
    error.args = (1, 2)
    show(error, *OS)
    error = Plain(1, "a", "f")
    error.__init__(3, "b", "g")
    show(error, *OS)
    refused(lambda: Plain(1, key=2))
    refused(lambda: Silent(1, key=2))
    refused(lambda: OSError.__init__(ValueError(), 1))
    refused(lambda: OSError.__str__(ValueError()))


class Import(ImportError):
    def __str__(self):
        return "<" + super().__str__() + ">"


class Module(Mixin, ImportError):
    def __init__(self, text, module):
        super().__init__(text, name=module, path="here")


class Nothing(ImportError):
    def __init__(self, *args, **members):
        pass


class Named(AttributeError):
    def __init__(self, text, **members):
        super().__init__(text, **members)


class NamedMixed(Mixin, AttributeError):
    def __init__(self, text, name):
        super().__init__(text)
        self.name = name


def names():
    show(Import("m"), *IMPORT)
    show(Import("m", name="n", path="p"), *IMPORT)
    show(Import("a", "b", name="n"), *IMPORT)
    show(Import(), *IMPORT)
    show(Module("no", "m"), *IMPORT)
    show(Nothing("m", name="n"), *IMPORT)
    error = Import("m", name="n")
    error.__init__("q")
    show(error, *IMPORT)
    error.args = ("z",)
    show(error, *IMPORT)
    error.msg = "set"
    show(error, *IMPORT)
    show(Named("m", name="n", obj=[3]), "name", "obj")
    show(Named("m"), "name", "obj")
    error = NamedMixed("m", "n")
    show(error, "name", "obj")
    print(error.name, error.obj, vars(error))
    refused(lambda: Exception.__init__(error, "x", name="n"))
    refused(lambda: Named("m", other=1))


class Exit(SystemExit):
    pass


class ExitBelow(Mixin, SystemExit):
    def __init__(self, *args):
        super().__init__(*args)


class ExitSilent(SystemExit):
    def __init__(self, *args):
        pass


class ExitNext(SystemExit):
    def __init__(self, code):
        super().__init__()
        self.code = code + 1


class Stop(StopIteration):
    pass


class StopBelow(Mixin, StopIteration):
    def __init__(self, *args):
        super().__init__(*args)


class StopSilent(StopIteration):
    def __init__(self, *args):
        pass


def codes_and_values():
    for args in ((), (3,), (1, 2)):
        for cls in (SystemExit, Exit, ExitBelow, ExitSilent):
            show(cls(*args), "code")
        for cls in (StopIteration, Stop, StopBelow, StopSilent):
            show(cls(*args), "value")
    show(ExitNext(3), "code")
    for error in (SystemExit(3), Exit(3)):
        error.args = (9,)
        show(error, "code")
        error.__init__()
        show(error, "code")
        error.__init__(5)
        show(error, "code")
        del error.code
        show(error, "code")
    for error in (StopIteration(3), Stop(3)):
        error.args = (9,)
        show(error, "value")
        error.value = 4
        show(error, "value")
        del error.value
        show(error, "value")
    show(ValueError(3), "value", "code", "errno")


class Ends:
    """An iterator that ends with the value its error's __init__ stores."""

    def __init__(self, error):
        self.error = error

    def __iter__(self):
        return self

    def __next__(self):
        raise self.error


class Doubled(StopIteration):
    def __init__(self, value):
        super().__init__(value)
        self.value = value * 2


def finished(error):
    result = yield from Ends(error)
    print("result", result)


def generator_results():
    # StopSilent stays out: CPython 3.15 crashes on a value never set.
    changed = StopIteration(3)
    changed.value = 8
    for error in (StopIteration(3), changed, Stop(3), StopBelow(3), Doubled(3)):
        for item in finished(error):
            print(item)


def build(base):
    class Built(base):
        def __init__(self, *args):
            super().__init__(*args)

        def __str__(self):
            return "<" + super().__str__() + ">"

        def __repr__(self):
            return "[" + super().__repr__() + "]"

    return Built


class First(Exception):
    def __init__(self, *args):
        print("First", args)
        super().__init__(*args)


class Second(Exception):
    def __init__(self, *args):
        print("Second", args)
        super().__init__("second", *args)


class Both(First, Second):
    pass


class Announced:
    def __init__(self, *args):
        print("Announced", args)


class After(Exception, Announced):
    pass


class Before(Announced, Exception):
    pass


def bases():
    for base in (Exception, ValueError, KeyError, OSError, ImportError,
                 AttributeError, StopIteration, SystemExit):
        show(build(base)("a"), "errno", "msg", "name", "value", "code")
    show(Both(1))
    show(After(1))
    show(Before(1))
    for pair in ((OSError, SystemExit), (ImportError, AttributeError),
                 (KeyError, AttributeError), (OSError, ValueError)):
        try:
            print(type("Pair", pair, {}).__mro__[1:3])
        except TypeError as error:
            print(pair[0].__name__, pair[1].__name__, error)


def copies():
    for make in (copy.copy, copy.deepcopy, lambda e: pickle.loads(pickle.dumps(e))):
        for error in (Plain(2, "x", "f"), Plain(2, "x", "f", None, "g"), Plain("m"),
                      Below(2, "x"), Exit(3), Stop(4), OSError(2, "x", "f")):
            show(make(error), "errno", "filename", "filename2", "code", "value")


os_errors()
names()
codes_and_values()
generator_results()
bases()
copies()
