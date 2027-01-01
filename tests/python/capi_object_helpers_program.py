import atexit
import sys

import objprobe as c


def show(label, function, *args):
    try:
        print(label, repr(function(*args)))
    except Exception as error:
        # CPython's SystemError names its source file.
        print(label, type(error).__name__, "" if type(error) is SystemError else error)


BIG = sys.maxsize
for value in ([0, 1, 2, 3, 4], (0, 1, 2, 3, 4), "abcde", b"abcde", bytearray(b"abcde"), range(5)):
    print(c.get_slice(value, 1, 3), c.get_slice(value, -2, BIG), c.get_slice(value, 4, 2))
show("view", lambda: bytes(c.get_slice(memoryview(b"abcde"), 1, 4)))


class Keys:
    def __getitem__(self, key):
        return key

    def __setitem__(self, key, value):
        print("set", key, value)

    def __delitem__(self, key):
        print("del", key)


show("keys", c.get_slice, Keys(), -4, BIG)
c.set_slice(Keys(), 1, 2, "v")
c.del_slice(Keys(), 3, 4)
items = [0, 1, 2, 3, 4]
c.set_slice(items, 1, 3, "xyz")
c.del_slice(items, -2, BIG)
print(items)
for function, args in ((c.get_slice, (5, 0, 1)), (c.get_slice, ({1, 2}, 0, 1)), (c.set_slice, ((1, 2), 0, 1, ())),
                       (c.del_slice, ("ab", 0, 1)), (c.del_slice, (7, 0, 1))):
    show("refused", function, *args)

numbers = {3}
print(c.set_pop(numbers), numbers)
show("pop", c.set_pop, numbers)
numbers.update((1, 2))
c.set_clear(numbers)
print(numbers)
show("clear", c.set_clear, [1])
show("clear", c.set_clear, frozenset((1,)))
show("pop", c.set_pop, frozenset((1,)))

data = bytearray(b"abc")
c.resize(data, 1)
print(data)
c.resize(data, 0)
print(data, len(data))
data += b"xyz"
c.resize(data, 6)
print(len(data), data[:3])
show("resize", c.resize, data, -1)
with memoryview(data):
    show("resize", c.resize, data, 100)
    show("resize", c.resize, data, 1)
print(len(data))


class Text(str):
    def __eq__(self, other):
        raise RuntimeError("not asked")

    __hash__ = str.__hash__


print(c.str_equal("aé", "aé"), c.str_equal("a", "b"), c.str_equal(Text("k"), "k"), c.str_equal("", ""))
show("equal", c.str_equal, 1, "a")
show("equal", c.str_equal, "a", b"a")

for order in (0, -1, 1, 9):
    show("utf-16", c.decode, "hé😀".encode("utf-16-le"), None, order)
    show("utf-16", c.decode, "hi".encode("utf-16-be"), "strict", order)
for text in (b"\xff\xfea\0", b"\xfe\xff\0a", b"", b"\xff", b"a\0\xff"):
    show("bom", c.decode, text, None, 0)
show("bom kept", c.decode, b"\xff\xfea\0", None, -1)
show("replaced", c.decode, b"a\0\x00\xdcb\0", "replace", -1)
show("refused", c.decode, b"\xff\xfea\0\x00\xdc", "strict", 0)
assert c.format_double(100.0, ord("f"), 0, 2) == ("100.0", 0)
assert c.format_double(-0.001, ord("f"), 2, 8) == ("0.00", 0)
assert c.format_double(1.5, ord("G"), 4, 5) == ("+1.500", 0)
assert c.format_double(0.125, ord("e"), 2, 1) == ("+1.25e-01", 0)
assert c.format_double(0.1, ord("r"), 0, 0) == ("0.1", 0)
assert c.format_double(float("-inf"), ord("F"), 1, 0) == ("-INF", 1)
assert c.format_double(float("nan"), ord("g"), 2, 0) == ("nan", 2)
assert c.format_double(0.5, ord("f"), 500, 0) == ("0.5" + "0" * 499, 0)
little = b"\xff\xfe\0\0"
big = b"\0\0\xfe\xff"
assert c.decode32(b"", None, 0) == ("", 0)
assert c.decode32(b"a\0\0\0", None, 0) == ("a", 0)
assert c.decode32(little + b"\0\xf6\x01\0", None, 0) == ("😀", -1)
assert c.decode32(big + b"\0\0\0a", None, 0) == ("a", 1)
assert c.decode32(big + b"\0\0\0a", None, 9) == ("a", 9)
assert c.decode32(little, None, -1) == ("\ufeff", -1)
assert c.decode32(big, None, 1) == ("\ufeff", 1)
assert c.decode32(b"\0\xd8\0\0", "surrogatepass", -1) == ("\ud800", -1)
assert c.decode32(b"\0\0\xd8\0z", "replace", 1) == ("��", 1)
assert c.decode32(b"\0\0\x11\0b\0\0\0", "ignore", -1) == ("b", -1)
for invalid in (b"\x00", b"\0\0\xd8\0", b"\xff\xff\xff\xff"):
    try:
        c.decode32(big + invalid, "strict", 0)
    except UnicodeDecodeError as exc:
        assert exc.encoding == "utf-32-be" and exc.start == 4 and exc.end == 4 + len(invalid)
    else:
        raise AssertionError("invalid UTF-32 was accepted")

READ, WRITE = 0x100, 0x200
grid = memoryview(bytes(range(12))).cast("B", (3, 4))
strided = memoryview(bytearray(range(10)))[::3]
for name, source in (("bytes", b"abc"), ("bytearray", bytearray(b"abc")), ("grid", grid), ("strided", strided)):
    print(name, c.is_contiguous(source))
    for order in "CFA":
        view = c.contiguous(source, READ, order)
        print(order, view.tolist(), view.shape, view.strides, view.format, view.readonly, view.contiguous)
same = bytearray(b"abc")
c.contiguous(same, WRITE, "C")[0] = 122
print(same)
show("write", c.contiguous, b"abc", WRITE, "C")
show("write", c.contiguous, strided, WRITE, "C")
show("write", c.contiguous, 5, READ, "C")

try:
    try:
        raise KeyError("first")
    except KeyError:
        raise ValueError("second", 2) from OSError(3, "third")
except ValueError as error:
    print(c.exception_state(error))
    c.set_args(error, ("changed",))
    print(error, error.args)
print(c.exception_state(StopIteration()))


class Own(Exception):
    def __init__(self, first, second):
        super().__init__(second)


print(c.exception_state(Own(1, 2)))

n = c.Number
a, b = n(7), n(3)
print(int(a), float(a), bool(a), bool(n(0)), [10, 20, 30, 40][b], -a, ~a, a + b, a - b, a * b, a % b, a // b)
print(a & b, a | b, a ^ b, a << b, a >> n(1), a @ b)
kept = a
a += b
print(a, kept is a, hex(a))
show("mixed", lambda: a + 1)


def steps(result):
    got = yield 1
    print("got", got)
    yield 2
    return result


def just_one():
    yield 42


one = just_one()
assert c.generator(one) and list(one) == [42] and c.generator(one)
assert not c.generator(iter([1])) and not c.generator(1)
assert not c.generator(just_one)


class Pause:
    def __await__(self):
        yield "pause"
        return "awaited"


class Counted:
    def __init__(self, result):
        self.left, self.result = 1, result

    def __iter__(self):
        return self

    def __next__(self):
        if self.left:
            self.left -= 1
            return "one"
        raise StopIteration(*self.result)


async def waits(result):
    return [await Pause(), result]


def fails():
    yield 1
    raise LookupError("in the body")


for make in (lambda: steps("done"), lambda: steps(None), lambda: steps((1, 2)), lambda: steps(ValueError("made")),
             lambda: iter([1, 2]), lambda: map(str, [5, 6]), lambda: Counted(()), lambda: Counted((7,)),
             lambda: Pause().__await__(), fails):
    made = make()
    show("slot", lambda: [c.next_slot(made) for _ in range(3)])
    made = make()
    show("send", lambda: [c.send_value(made, None) for _ in range(3)])
made = steps("sent")
show("send value", lambda: [c.send_value(made, value) for value in (None, "x", "y")])
made = waits("value")
show("coroutine", lambda: [c.send_value(made, value) for value in (None, "x")])
made = waits("value").__await__()
show("wrapper", lambda: [c.next_slot(made) for _ in range(2)])
show("no send", c.send_value, 5, None)
show("no send", c.send_value, iter([1]), 5)


class Standard:
    pass


for value in (Standard(), 5, "caf\u00e9 \U0001f600", [1], ValueError("v"), KeyError, c.Number(5)):
    if isinstance(value, Standard):
        Standard.__repr__ = lambda self: "<standard \u00e9>"
    texts = c.texts(value)
    print(texts[:-2], len(texts[-2]), texts[-2][:4], repr(texts[-1]))
for text in ("%c", "a%q %d", "%3c", "%k", "%5", "%"):
    show("format", c.bad_text, text)


Derived, made = c.Derived, c.Derived()
print(Derived.__bases__ is Derived.__bases__, Derived.__mro__ is Derived.__mro__, isinstance(made, Standard))
bases, mro = c.replace_base(Derived, Standard)
print(Derived.__bases__ is bases, bases == (Standard,), Derived.__mro__ is mro, mro == (Derived, Standard, object))
print(isinstance(made, Standard), issubclass(Derived, Standard), isinstance(made, c.Stand), Derived.__base__ is c.Stand)

seen = []
sys.excepthook = lambda *args: seen.append(args)
fault = ValueError("shown")
print(c.print_error(fault, 0), hasattr(sys, "last_exc"))
print(seen[0][0], seen[0][1] is fault, seen[0][2])
print(c.print_error(fault, 1), sys.last_exc is fault, sys.last_value is fault, sys.last_type, sys.last_traceback)
other = KeyError("again")
print(c.print_error(other, 2), sys.last_exc is other, len(seen))
atexit.register(print, "at exit")
c.print_error(SystemExit(0), 1)
print("not reached")
