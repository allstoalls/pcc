import operator


class Value:
    def __init__(self, value):
        self.value = value

    def __abs__(self):
        return ("abs", self.value)

    def __matmul__(self, other):
        return ("matmul", self.value, other)

    def __imatmul__(self, other):
        self.value = ("imatmul", self.value, other)
        return self

    def __length_hint__(self):
        return self.value


def show(label, call):
    try:
        value = call()
    except Exception as error:
        print(label, type(error).__name__ + ":", error)
    else:
        print(label, value)


numbers = ("lt le eq ne gt ge add and_ floordiv lshift mod mul or_ pow rshift sub truediv xor "
           "iadd iand ifloordiv ilshift imod imul ior ipow irshift isub itruediv ixor is_ is_not")
for name in numbers.split():
    show(name, lambda: getattr(operator, name)(13, 3))
for name in "neg pos inv invert abs not_ truth is_none is_not_none index".split():
    show(name, lambda: (getattr(operator, name)(-7), getattr(operator, "__" + name.rstrip("_") + "__", None) is not None))
show("abs object", lambda: operator.abs(Value(1)))
show("matmul", lambda: operator.matmul(Value(1), 2))
show("imatmul", lambda: operator.imatmul(Value(1), 2).value)
show("iadd list", lambda: operator.iadd([1], (2, 3)))
show("concat", lambda: operator.concat([1], [2]))
show("concat error", lambda: operator.concat(1, 2))
show("iconcat", lambda: operator.iconcat([1], (2,)))
show("contains", lambda: (operator.contains("abc", "b"), operator.contains([1], 2)))
show("countOf", lambda: operator.countOf([1, 2, 1.0, float("nan")], 1))
show("indexOf", lambda: operator.indexOf("abcb", "b"))
show("indexOf missing", lambda: operator.indexOf([1], 2))
show("length_hint", lambda: (operator.length_hint([1, 2]), operator.length_hint(5, 9), operator.length_hint(Value(4))))
show("length_hint error", lambda: operator.length_hint(Value(-1)))
show("length_hint text", lambda: operator.length_hint(Value("x")))
show("call", lambda: operator.call(divmod, 7, 2))
show("getitem", lambda: operator.getitem({"a": 1}, "a"))
box = {"a": 1}
show("setitem", lambda: operator.setitem(box, "b", 2))
show("delitem", lambda: operator.delitem(box, "a"))
print(box)
show("itemgetter", lambda: (operator.itemgetter(1)("abc"), operator.itemgetter(0, 2)("abc")))
nested = Value(Value(Value(3)))
show("attrgetter", lambda: operator.attrgetter("value.value.value")(nested))
show("attrgetter two", lambda: operator.attrgetter("value.value.value", "__class__.__name__")(nested))
show("attrgetter missing", lambda: operator.attrgetter("value.other")(nested))
show("attrgetter text", lambda: operator.attrgetter(3))
show("methodcaller", lambda: operator.methodcaller("split", "b", maxsplit=1)("abcbd"))
show("methodcaller text", lambda: operator.methodcaller(3))
show("dunder", lambda: (operator.__add__(1, 2), operator.__index__(True)))
