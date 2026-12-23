"""Names that an import and a class or function statement both bind."""
import sys

import rebound_provider
from rebound_provider import Stopped, pick

# The import succeeds.
try:
    from rebound_provider import Provided
except ImportError:
    class Provided(Exception):
        "fallback"

try:
    from rebound_provider import typed, plain
except ImportError:
    def typed(x: int) -> int:
        return x + 1000

    def plain(x):
        return x * 2

# It fails: no such module, then no such name.
try:
    from no_such_module import Absent
except ImportError:
    class Absent(Exception):
        "fallback"

        def __init__(self, *args):
            super().__init__(*args)
            self.count = len(args)

try:
    from rebound_provider import Shape, Missing, absent
except ImportError as error:
    print(type(error).__name__, error.name)

    class Missing:
        tag = "fallback"

        def copy(self):
            return type(self) is Missing and Missing()

    def absent(x: int, *, by: int = 2) -> int:
        "doubles"
        return x * by


def fails(kind, *args):
    try:
        if not args:
            raise kind
        raise kind(*args)
    except Provided as e:
        return "Provided", type(e).__module__, e.args
    except Absent as e:
        return "Absent", type(e).__module__, e.args, e.count
    except Stopped as e:
        return "Stopped", type(e).__module__, e.args


def calls(n: int):
    return typed(n), plain(n), absent(n), absent(n, by=5), pick([n, 9])


print(fails(Provided, 1), fails(Provided), fails(Absent, 1, 2), fails(Absent), fails(Stopped, 3))
print(calls(3), typed(1) + "!", absent(1) + 1)
for value in (Provided, Absent, Missing, typed, plain, absent, Stopped, pick):
    print(value.__name__, value.__qualname__, value.__module__, value.__doc__)
print(Missing().copy().tag, isinstance(Missing().copy(), Missing))
print(rebound_provider.Stopped is Stopped, rebound_provider.pick is pick, issubclass(Stopped, Exception))


class Narrower(Absent):
    def __init__(self, *args):
        super().__init__(*args, "more")


print(fails(Narrower, 1), Narrower.__mro__[1] is Absent, isinstance(Narrower(), (Provided, Absent)))


# Every read sees the statement that ran last.
def describe(shape: Shape):
    return shape.a, shape.b, shape.describe(), shape.kind, isinstance(shape, Shape)


first = Shape(1, 2)
print(describe(first))


class Shape(Shape):
    kind = "derived"

    def __init__(self, a, b):
        self.c = a + b
        super().__init__(b, a)

    def describe(self):
        return "derived " + super().describe()


second = Shape(1, 2)
print(describe(first), describe(second), second.c, second.extra)
from rebound_provider import Shape
print(describe(first), describe(second), Shape is type(first))


def typed(x: int) -> float:
    return x / 2


print(calls(3)[0])
from rebound_provider import typed
print(calls(3)[0])

if len(sys.argv) > 100:
    class Chosen:
        size = 1
elif first.a:
    class Chosen:
        name = "second"
        size = 2

        def twice(self):
            return self.size * 2
else:
    def Chosen():
        return None
print(Chosen.size, Chosen().twice(), Chosen.__name__)


def rebind():
    global Chosen, plain
    Chosen = plain
    plain = None


rebind()
print(Chosen(1), plain)
print([name for name in vars(sys.modules[__name__]) if name.startswith("__pcc")])
print([name for name in dir(rebound_provider) if not name.startswith("__")])
