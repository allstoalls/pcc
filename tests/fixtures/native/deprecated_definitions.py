# warnings.deprecated on functions, classes and methods, called as a decorator.
import warnings
from warnings import catch_warnings, deprecated, simplefilter


@warnings.deprecated("use g")
def f(value=1):
    """The docstring."""
    return value


@deprecated("use h", category=None)
def quiet():
    return "quiet"


@deprecated("use Other", category=PendingDeprecationWarning)
class Old:
    def __init__(self, size):
        self.size = size


class Holder:
    @deprecated("use other_method")
    def method(self, value):
        return value * 2

    @staticmethod
    @deprecated("use other_static")
    def static():
        return "static"


def shown(call):
    with catch_warnings(record=True) as log:
        simplefilter("always")
        result = call()
    print(result, [(w.category.__name__, str(w.message)) for w in log])


print(f.__deprecated__, f.__name__, f.__doc__, f.__wrapped__.__deprecated__, quiet.__deprecated__)
print(Old.__deprecated__, Holder.method.__deprecated__)
shown(lambda: f(3))
shown(quiet)
shown(lambda: Old(4).size)
shown(lambda: Holder().method(5))
shown(Holder.static)
