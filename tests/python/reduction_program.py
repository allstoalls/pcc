"""copy and pickle of objects that describe themselves with a reduction."""
import copy
import copyreg
import pickle


class Point:
    """Rebuilt from a callable, arguments and a state."""

    def __init__(self, x, y=0):
        self.x = x
        self.y = y

    def __reduce__(self):
        return Point, (self.x,), {"y": self.y}

    def __repr__(self):
        return f"Point({self.x!r}, {self.y!r})"


class Versioned(Point):
    def __reduce_ex__(self, protocol):
        return Versioned, (["from", protocol >= 2],)


class Stateful:
    def __init__(self):
        self.log = ["made"]

    def __reduce__(self):
        return Stateful, (), ("state", self.log)

    def __setstate__(self, state):
        self.log = ["restored", state]


class Bag(list):
    def __reduce__(self):
        return Bag, (), None, iter(list(self))


class Table(dict):
    def __reduce__(self):
        return Table, (), None, None, iter(list(self.items()))


class Named:
    """A string names a global: the object itself."""

    def __reduce__(self):
        return "NAMED"


NAMED = Named()


class Registered:
    def __init__(self, value):
        self.value = value


def reduce_registered(obj):
    return Registered, (("registered", obj.value),)


def shallow_copy(value):
    return copy.copy(value)


def deep_copy(value):
    return copy.deepcopy(value)


def attempt(action, *args):
    try:
        return repr(action(*args))
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


inner = [1, 2]
point = Point(inner, inner)
shallow = copy.copy(point)
deep = copy.deepcopy(point)
print(shallow, shallow.x is inner, shallow.y is inner)
print(deep, deep.x is inner, deep.x == inner, deep.x is deep.y)
print(pickle.loads(pickle.dumps(point)), copy.deepcopy([point, point]))
pair = copy.deepcopy([point, point])
print(pair[0] is pair[1], pair[0] is point)

for source in (Versioned(3), Stateful()):
    for make in (shallow_copy, deep_copy):
        made = make(source)
        print(type(made).__name__, made.__dict__)

bag, table = Bag([inner, 2]), Table({"k": inner})
for source in (bag, table):
    for make in (shallow_copy, deep_copy):
        made = make(source)
        first = made[0] if isinstance(made, list) else made["k"]
        print(type(made).__name__, made, first is inner)

print(copy.copy(NAMED) is NAMED, copy.deepcopy(NAMED) is NAMED)

copyreg.pickle(Registered, reduce_registered)
print(copy.copy(Registered(5)).value, copy.deepcopy(Registered(6)).value)


class Wrong:
    def __init__(self, result):
        self.result = result

    def __reduce__(self):
        return self.result


class Raises:
    def __reduce__(self):
        raise ValueError("no reduction")


print(attempt(shallow_copy, Raises()), attempt(deep_copy, Raises()))
print(attempt(shallow_copy, Wrong((Point,)))[:9], attempt(shallow_copy, Wrong((Point, 5)))[:9])
print(Point(1, 2).__reduce_ex__(4), Point(1, 2).__reduce_ex__(2)[0] is Point)
