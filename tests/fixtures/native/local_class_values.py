"""A local bound to a builtin class is the function's own: other scopes read
their binding of the name, and a call goes through the local."""

kind = str


def local():
    kind = int
    return kind("3")


def reads_global():
    return kind(3), kind


print(local(), reads_global(), kind)


def outer():
    kind = float

    def inner():
        return kind("3")
    return inner(), [kind(x) for x in "12"], (lambda: kind)()


print(outer(), kind)


class Holder:
    kind = list

    def method(self):
        kind = tuple
        return kind("ab"), self.kind("ab")


print(Holder().method(), kind)


def hides_function(o):
    len = str
    return len(o)


print(len, len("ab"), hides_function(3))


def hides_class(o):
    str = int
    return isinstance(o, str), str("7")


print(str, isinstance("a", str), hides_class(1), hides_class("a"))


def hides_range(o):
    range = int
    return isinstance(o, range), isinstance(o, (range, float))


print(range, isinstance(3, range), hides_range(3), isinstance(range(3), range))


def chooses(flag):
    make = list
    if flag:
        make = tuple
    return make("ab")


print(chooses(True), chooses(False))


def declares_global():
    global shared
    shared = bytes
    return shared("ab", "ascii")


print(declares_global(), shared)
