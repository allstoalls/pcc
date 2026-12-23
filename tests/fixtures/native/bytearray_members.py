"""bytes and bytearray methods reached as attributes, on instances and types."""


class Index:
    def __init__(self, value):
        self.value = value

    def __index__(self):
        return self.value


class Refuses:
    def __index__(self):
        raise LookupError("no index")


def show(label, call):
    try:
        print(label, repr(call()))
    except Exception as error:
        print(label, "!", type(error).__name__, error)


def names(cls):
    return [name for name in sorted(vars(cls)) if name != "__doc__"]


print(names(bytes))
print(names(bytearray))
print([name for name in dir(bytes) if name != "__doc__"])
print([name for name in dir(bytearray) if name != "__doc__"])
print(dir(b"") == dir(bytes), dir(bytearray()) == dir(bytearray))
print(bytearray.__hash__, bytearray().__hash__, vars(bytearray)["__hash__"])
show("hash", lambda: hash(bytearray()))
show("type hash", lambda: bytes.__hash__(b"a") == hash(b"a"))


def operators():
    target = bytearray(b"abc")
    same = target.__iadd__(b"de")
    print("iadd", same is target, target)
    show("iadd self", lambda: target.__iadd__(target))
    same = target.__imul__(2)
    print("imul", same is target, target)
    same = target.__imul__(Index(0))
    print("imul zero", same is target, target)
    target = bytearray(b"abc")
    print("add", target.__add__(b"d"), target.__add__(memoryview(b"xy")), bytearray.__add__(target, bytearray(b"e")))
    print("mul", target.__mul__(2), target.__rmul__(Index(2)), target.__mul__(-1))
    print("len", target.__len__(), bytearray.__len__(target))
    print("contains", target.__contains__(98), target.__contains__(b"bc"), target.__contains__(b"x"))
    print("getitem", target.__getitem__(0), target.__getitem__(slice(1, None)), target.__getitem__(-1))
    print("compare", target.__eq__(b"abc"), target.__ne__(b"abc"), target.__lt__(b"abd"), target.__le__(b"ab"),
          target.__gt__(b""), target.__ge__(memoryview(b"abc")))
    print("compare other", target.__eq__("abc"), target.__lt__(3), target.__eq__(memoryview(b"abcdef")[::2]))
    print("bytes compare", b"abc".__eq__(target), b"abc".__lt__(target))
    print("repr", target.__repr__(), target.__str__(), bytearray.__repr__(target))
    print("iter", list(target.__iter__()), type(target.__iter__()).__name__)
    print("mod", bytearray(b"%d-%s").__mod__((3, b"x")), target.__rmod__(b"x"), target.__rmod__(bytearray(b"%b")))
    show("add text", lambda: target.__add__("d"))
    show("iadd text", lambda: target.__iadd__("d"))
    show("iadd int", lambda: target.__iadd__(3))
    show("mul text", lambda: target.__mul__("d"))
    show("imul float", lambda: target.__imul__(1.5))
    show("contains text", lambda: target.__contains__("a"))
    show("contains big", lambda: target.__contains__(300))
    show("getitem text", lambda: target.__getitem__("a"))
    show("getitem far", lambda: target.__getitem__(9))
    print(target)


def items():
    target = bytearray(b"abcdef")
    print(target.__setitem__(0, 65), target)
    print(target.__setitem__(Index(-1), Index(90)), target)
    print(target.__setitem__(slice(1, 3), b"xyz"), target)
    print(target.__setitem__(slice(None, None, 2), b"1234"), target)
    print(target.__setitem__(slice(0, 2), [1, 2, 3]), target)
    print(target.__delitem__(0), target)
    print(target.__delitem__(slice(0, 2)), target)
    print(target.__delitem__(Index(-1)), target)
    print(bytearray.__setitem__(target, 0, 1), bytearray.__delitem__(target, 1), target)
    show("set far", lambda: target.__setitem__(50, 1))
    show("set big", lambda: target.__setitem__(0, 256))
    show("set text", lambda: target.__setitem__(0, "a"))
    show("set key", lambda: target.__setitem__("a", 1))
    show("set step", lambda: target.__setitem__(slice(None, None, 2), b"123456"))
    show("del far", lambda: target.__delitem__(50))
    show("del key", lambda: target.__delitem__("a"))
    show("set arity", lambda: target.__setitem__(1))
    show("del arity", lambda: target.__delitem__())
    print(target)


def methods():
    target = bytearray(b"cab")
    for name in ("append", "clear", "copy", "extend", "insert", "pop", "remove", "resize", "reverse"):
        print(name, callable(getattr(target, name)), callable(getattr(bytearray, name)), name in vars(bytearray))
    print(bytearray.append(target, 100), target)
    print(bytearray.append(target, Index(101)), target)
    print(bytearray.extend(target, b"fg"), target)
    print(bytearray.extend(target, [104, Index(105)]), target)
    print(bytearray.insert(target, 0, 48), target)
    print(bytearray.insert(target, Index(-1), Index(49)), target)
    print(bytearray.insert(target, 99, 50), target)
    print(bytearray.pop(target), bytearray.pop(target, 0), bytearray.pop(target, Index(-1)), target)
    print(bytearray.remove(target, 97), target)
    print(bytearray.remove(target, Index(98)), target)
    print(bytearray.reverse(target), target)
    copied = bytearray.copy(target)
    print(type(copied).__name__, copied == target, copied is target)
    print(bytearray.resize(target, 3), target)
    print(bytearray.resize(target, 5), target)
    print(target.resize(Index(1)), target)
    print(bytearray.clear(target), target, copied)
    copied.append(1)
    copied.insert(1, 2)
    copied.remove(1)
    copied.reverse()
    copied.resize(4)
    print(copied, copied.copy(), copied.pop(), copied.pop(0))
    copied.clear()
    print(copied)


def method_errors():
    target = bytearray(b"ab")
    show("append text", lambda: target.append("a"))
    show("append big", lambda: target.append(256))
    show("append refuses", lambda: target.append(Refuses()))
    show("append arity", lambda: bytearray.append(target))
    show("append unbound", lambda: bytearray.append())
    show("append receiver", lambda: bytearray.append(b"a", 1))
    show("extend text", lambda: target.extend("ab"))
    show("extend int", lambda: target.extend(3))
    show("extend big", lambda: target.extend([1, 300]))
    show("insert big", lambda: target.insert(0, 256))
    show("insert text", lambda: target.insert(0, "a"))
    show("insert index", lambda: target.insert("a", 1))
    show("insert refuses", lambda: target.insert(0, Refuses()))
    show("insert arity", lambda: target.insert(1))
    show("pop far", lambda: target.pop(9))
    show("pop empty", lambda: bytearray().pop())
    show("pop text", lambda: target.pop("a"))
    show("remove missing", lambda: target.remove(1))
    show("remove big", lambda: target.remove(256))
    show("remove text", lambda: target.remove("a"))
    show("resize negative", lambda: target.resize(-1))
    show("resize text", lambda: target.resize("a"))
    show("copy arity", lambda: target.copy(1))
    show("clear arity", lambda: target.clear(1))
    print(target)


def dynamic_calls(value, item):
    value.append(item)
    value.insert(0, item)
    value.extend(value)
    print(value.pop(), value.pop(0), value.copy(), value.remove(item), value.reverse(), value)
    value.resize(3)
    value.__setitem__(0, 7)
    value.__iadd__(b"!")
    print(value, value.clear(), value)


def exports():
    target = bytearray(b"abcd")
    view = memoryview(target)
    show("iadd", lambda: target.__iadd__(b"x"))
    show("imul", lambda: target.__imul__(2))
    show("append", lambda: target.append(1))
    show("insert", lambda: target.insert(0, 1))
    show("pop", lambda: target.pop())
    show("remove", lambda: target.remove(97))
    show("clear", lambda: target.clear())
    show("resize", lambda: target.resize(9))
    show("delitem", lambda: target.__delitem__(0))
    show("setitem", lambda: target.__setitem__(slice(0, 1), b"xyz"))
    show("init", lambda: target.__init__(b"new"))
    print(target.__setitem__(0, 65), target.reverse(), target, bytes(view))
    view.release()
    print(target.__iadd__(b"x"))


def buffers():
    view = b"abc".__buffer__(0)
    print(type(view).__name__, bytes(view), view.readonly)
    target = bytearray(b"abc")
    view = target.__buffer__(0)
    view[0] = 65
    print(target, view.readonly)
    show("append exported", lambda: target.append(1))
    print(target.__release_buffer__(view), target.append(1), target)
    show("release again", lambda: target.__release_buffer__(view))
    show("released", lambda: view[0])
    show("not a view", lambda: target.__release_buffer__(b"a"))
    show("other view", lambda: target.__release_buffer__(memoryview(b"a")))
    show("writable bytes", lambda: b"abc".__buffer__(1))


def construction():
    target = bytearray(b"abc")
    print(target.__init__(b"xyz"), target)
    print(target.__init__(3), target)
    print(target.__init__("héllo", "utf-8"), target)
    print(target.__init__("h\u20acllo", encoding="ascii", errors="replace"), target)
    print(target.__init__([1, 2]), target)
    print(target.__init__(), target)
    target.extend(b"kept")
    show("init text", lambda: target.__init__("abc"))
    print(target)
    show("init float", lambda: target.__init__(1.5))
    print(bytearray.__new__(bytearray), bytearray.__new__(bytearray, b"ignored"))
    show("new other", lambda: bytearray.__new__(int))
    show("new value", lambda: bytearray.__new__(3))


def class_methods():
    print(bytes.fromhex("00 ff10"), bytearray.fromhex("00ff 10"), type(bytearray.fromhex("")).__name__)
    print(b"".fromhex("41"), bytearray().fromhex("42"))
    print(vars(bytes)["fromhex"].__func__ is not None if hasattr(vars(bytes)["fromhex"], "__func__") else True)
    build = bytearray.fromhex
    print(build("4142"), getattr(bytes, "fromhex")("43"))
    print(bytes.fromhex(b"4344"), bytes.fromhex(bytearray(b"45")))
    show("odd", lambda: bytes.fromhex("abc"))
    show("bad", lambda: bytes.fromhex("a0 zz"))
    show("gap", lambda: bytes.fromhex("a b0"))
    show("int", lambda: bytes.fromhex(3))
    show("arity", lambda: bytes.fromhex())
    table = bytes.maketrans(b"abc", b"xyz")
    print(len(table), b"aabbcc".translate(table), bytearray.maketrans(b"a", b"b")[97])
    translate = getattr(bytearray, "maketrans")
    print(type(translate(b"a", bytearray(b"b"))).__name__, b"".maketrans(b"a", b"c")[97])
    show("lengths", lambda: bytes.maketrans(b"a", b"bc"))
    show("text", lambda: bytes.maketrans("a", b"b"))
    show("table arity", lambda: bytes.maketrans(b"a"))


def reductions():
    target = bytearray(b"a\xff")
    print(target.__reduce__(), target.__reduce_ex__(2), target.__reduce_ex__(4), target.__reduce_ex__())
    print(bytearray().__reduce__(), bytearray().__reduce_ex__(5))
    print(target.__alloc__() >= 2, target.__sizeof__() > 2)
    print(b"ab".__bytes__(), b"ab".__getnewargs__())
    show("no getnewargs", lambda: bytearray().__getnewargs__())
    show("no bytes", lambda: bytearray().__bytes__())


def store(target, key, value):
    target[key] = value
    return target


def syntax(values, text):
    """The same operations written as statements."""
    for value in values:
        show("store", lambda: store(bytearray(b"abc"), -1, value))
    show("store far", lambda: store(bytearray(b"abc"), 5, 1))
    show("store far text", lambda: store(bytearray(b"abc"), 5, text))
    show("store key", lambda: store(bytearray(b"abc"), text, 1))
    for value in (b"xyz", [120, 121], (7, 8, 9), range(3), iter([1, 2]), {5: 6}, memoryview(b"mv"),
                  5, 1.5, text, None, [300], [text]):
        show("slice", lambda: store(bytearray(b"abcd"), slice(1, 3), value))
        show("steps", lambda: store(bytearray(b"abcd"), slice(None, None, 2), value))
    for value in (97, True, text, 1.5, 256, 10**30, -1, None, b"bc", bytearray(b"cb"), memoryview(b"b"), Index(98)):
        show("in bytes", lambda: value in b"abc")
        show("in bytearray", lambda: value in bytearray(b"abc"))
    target = bytearray(b"abcdef")
    show("read far", lambda: target[9])
    del target[0], target[::2]
    print(target)
    try:
        del target[::0]
    except ValueError as error:
        print("step", error)
    same = target
    target += b"xy"
    target *= 2
    print(same is target, target)
    try:
        target += text
    except TypeError as error:
        print("iadd", error)


def directories():
    for value in (b"", bytearray(), bytes, bytearray):
        names = dir(value)
        print([name for name in names if not name.startswith("__")])
        print([name for name in SPECIAL if name in names])


SPECIAL = (
    "__add__", "__alloc__", "__buffer__", "__bytes__", "__contains__", "__delitem__", "__eq__", "__ge__",
    "__getitem__", "__getnewargs__", "__gt__", "__hash__", "__iadd__", "__imul__", "__init__", "__iter__",
    "__le__", "__len__", "__lt__", "__mod__", "__mul__", "__ne__", "__new__", "__reduce__", "__reduce_ex__",
    "__release_buffer__", "__repr__", "__rmod__", "__rmul__", "__setitem__", "__sizeof__", "__str__",
)


def bases():
    for base in (range, slice, bool, memoryview):
        try:
            type("Derived", (base,), {})
        except TypeError as error:
            print("base", error)
    try:
        class Span(range):
            pass
    except TypeError as error:
        print("class", error)
    try:
        class Cut(slice):
            pass
    except TypeError as error:
        print("class", error)


operators()
items()
methods()
method_errors()
dynamic_calls(bytearray(b"mn"), 65)
exports()
buffers()
construction()
class_methods()
reductions()
syntax([90, True, Index(65), "a", 1.5, 256, -1, 10**30, None, b"a"], "text")
directories()
bases()
