"""%-formatting converts objects through their number methods; every line must agree with CPython."""
from fractions import Fraction


class Floats:
    def __float__(self):
        return 2.5


class Indexes:
    def __index__(self):
        return 70


class Ints:
    def __int__(self):
        return 9


class WrongType:
    def __float__(self):
        return "x"

    def __int__(self):
        return "x"


class Fails:
    def __float__(self):
        raise KeyError("in float")

    def __index__(self):
        raise KeyError("in index")

    def __int__(self):
        raise KeyError("in int")


class Refuses:
    def __float__(self):
        raise TypeError("no")

    def __int__(self):
        raise TypeError("no")


class Whole(int):
    pass


class Text(str):
    def __float__(self):
        return 1.5


VALUES = (Floats(), Indexes(), Ints(), WrongType(), Fails(), Refuses(), Whole(65), Text("12"),
          Fraction(5, 2), 2.5, 1j, True, None, "12", b"3", [1])
for code in ("%d", "%i", "%u", "%x", "%#X", "%o", "%f", "%.2e", "%G", "%c"):
    for value in VALUES:
        for form in (code, code.encode()):
            try:
                print(form, type(value).__name__, form % (value,))
            except Exception as error:
                print(form, type(value).__name__, type(error).__name__, error, repr(error.__context__))

print("%+08.2f|%-6d|%06d" % (Fraction(-7, 4), Indexes(), Ints()))
print("%(a)d %(b).1f" % {"a": Ints(), "b": Floats()})
print("%*d|%-*d|%.*f" % (Whole(5), 1, True, 2, Whole(2), Floats()))
for width in (Indexes(), 1.0, "3"):
    try:
        print("%*d" % (width, 1))
    except TypeError as error:
        print(error)
