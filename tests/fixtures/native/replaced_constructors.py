"""A constructor stored after the class statement, and what an exception
class's own __new__ gives the builtin one."""


class Plain:
    def __init__(self, value=0):
        print("own", value)


class Below(Plain):
    pass


def replaced(self, value=0):
    print("replaced", value)


Plain()
Plain.__init__ = replaced
Plain(1)
Below(2)
del Plain.__init__
print(type(Below()).__name__)


class Empty:
    pass


Empty()
Empty.__init__ = lambda self: print("added")
Empty()


class Maker:
    def __new__(cls):
        print("own new")
        return object.__new__(cls)


Maker()
setattr(Maker, "__new__", staticmethod(lambda cls: print("stored new")))
print(Maker())


def store(kind):
    kind.__init__ = lambda self: print("stored by a function")


class Given:
    pass


Given()
store(Given)
Given()


def make(kind, *arguments):
    return kind(*arguments)


def show(error):
    print(repr(error), error.args, str(error), sorted(vars(error)))


class Counted(Exception):
    def __new__(cls, *arguments):
        return super().__new__(cls, "from new", len(arguments))

    def __init__(self, *arguments):
        self.given = arguments


class Defaulted(ValueError):
    def __new__(cls, *arguments):
        made = super().__new__(cls, "from new")
        made.first = made.args
        return made


class Bare(KeyError):
    def __new__(cls, key):
        return super().__new__(cls)

    def __init__(self, key):
        pass


class System(OSError):
    def __new__(cls, *arguments):
        return super().__new__(cls, 5, "mine")

    def __init__(self, *arguments):
        pass


class Quiet(OSError):
    def __new__(cls, *arguments):
        return super().__new__(cls, 7, "quiet", "file")


class Silent(OSError):
    def __init__(self, *arguments):
        pass


class Late(OSError):
    pass


class Stop(StopIteration):
    def __new__(cls, value):
        return super().__new__(cls, value + 1)


class Derived(Counted):
    pass


for kind, arguments in ((Counted, (1, 2)), (Derived, (3,)), (Defaulted, (4, 5)), (Bare, ("key",)),
                        (System, (2, "x", "f")), (Quiet, (2, "x")), (Silent, (2, "x")), (Stop, (6,))):
    show(make(kind, *arguments))
    show(kind(*arguments))
print(make(Quiet, 1).filename, make(Quiet, 1).errno, make(System, 1).strerror, make(Silent, 2, "x").errno)
print(make(Stop, 6).value, Defaulted(1).first)
Late.__new__ = staticmethod(lambda cls, *arguments: OSError.__new__(cls, 7, "late"))
show(make(Late, 2, "x"))
try:
    raise Counted("raised")
except Counted as error:
    show(error)
