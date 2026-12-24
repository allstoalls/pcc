"""Arrays of every type code: fixed cases, then a random sequence of operations."""

import array
import copy
import operator
import os
import warnings
from array import array as A


class Index:
    def __index__(self):
        return 7


def show(function):
    try:
        print(ascii(function()))
    except Exception as error:
        # The interpreter names C's type array.array and pcc's class array.
        print(type(error).__name__, ascii(str(error).replace("array.array", "array")))


print(array.typecodes, array.ArrayType is A, A)
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    A("u")
print(caught[0].category.__name__, caught[0].message)
warnings.simplefilter("ignore")
for code in array.typecodes:
    items = ["a", "\xe9", "z"] if code in "uw" else [1, 2, 3]
    a = A(code, items)
    print(code, ascii(a), a.itemsize, len(a), ascii(a[0]), a.tobytes() == bytes(a), a.typecode)
    a.append(a[0])
    a.extend(a)
    a.insert(1, a[2])
    print(ascii(a), a.count(a[0]), a.index(a[2]), a[0] in a)
    print(ascii((a.pop(), a.pop(0), a[1:3], a[::-1], a[::2])))
    a.reverse()
    a[1:2] = A(code, items)
    del a[0]
    del a[::2]
    print(ascii((a, a + a, a * 2)))
    b = A(code)
    b.frombytes(a.tobytes())
    print(b == a, b != a, b <= a, ascii(b.tolist()))
    view = memoryview(a)
    print(view.format, view.itemsize, view.shape, view.nbytes, view.readonly)
    show(lambda: a.append(a[0]))
    show(lambda: view.tolist())
    view.release()
    a.append(a[0])
    a.byteswap()
    print(a.tobytes())
    a.byteswap()
    print(ascii(a), ascii(copy.copy(a)), ascii(a.__reduce_ex__(3)[1][1:]))

show(lambda: A("b", [128]))
show(lambda: A("B", [-1]))
show(lambda: A("i", [2 ** 31]))
show(lambda: A("I", [-1]))
show(lambda: A("q", [2 ** 63]))
show(lambda: A("Q", [2 ** 64]))
show(lambda: A("h", [1.5]))
show(lambda: A("f", ["x"]))
show(lambda: A("x"))
show(lambda: A(1))
show(lambda: A("i", "abc"))
show(lambda: A("b", b"abc"))
show(lambda: A("i", b"123"))
show(lambda: A("w", "h\xe9llo").tounicode())
show(lambda: A("i").tounicode())
show(lambda: A("i").pop())
show(lambda: A("i", [1])[5])
show(lambda: A("i", [1]).index(2))
show(lambda: A("i", [1]).remove(2))
show(lambda: A("i", [1]) + [1])
show(lambda: A("i", [Index()]))
show(lambda: A("b").frombytes("x"))
show(lambda: A("i", [1, 2]) < A("i", [1, 3]))
show(lambda: A("i", [1]) == A("d", [1.0]))
show(lambda: A("q", [2 ** 63 - 1, -2 ** 63]))
show(lambda: A("Q", [2 ** 64 - 1]).tolist())
show(lambda: A("d", [float("inf"), -0.0, 1e300]))
show(lambda: A("Zd", [1 + 2j, 3]))

text = memoryview(A("w", "ab"))
show(lambda: text[0])
show(lambda: text == text)
show(lambda: text.tobytes())
numbers = A("d", [1.5, 2.5])
view = memoryview(numbers)
view[0] = 9.25
view.release()
print(numbers)
file = "numbers.bin"
with open(file, "wb") as out:
    numbers.tofile(out)
    print(out.write(A("H", [1, 2])))
back = A("d")
with open(file, "rb") as source:
    back.fromfile(source, 2)
    show(lambda: back.fromfile(source, 2))
print(back)
os.remove(file)
big = A("i", range(100000))
print(sum(big), len(big.tobytes()), bytearray(A("b", [1, 2])))


class Points(A):
    pass


points = Points("i", [1, 2])
points.name = "p"
print(type(points).__name__, points.name, points, points[0], type(points[:]).__name__)

state = 12345


def pick(choices):
    global state
    state = (state * 1103515245 + 12345) & 0x7FFFFFFF
    return choices[(state >> 8) % len(choices)]


def value(code):
    if code in "uw":
        return pick(["a", "b", "\xe9", "z", "a", "b", "ab", 5])
    if code in ("e", "f", "d", "Zf", "Zd"):
        return pick([0, 1.5, 2.25, 3.0, -0.0, 2, 1.5, "x", None])
    return pick([0, 1, 2, 3, 100, 1, 2, 3, 127, 128, 255, 256, -1, 2 ** 31, 2 ** 63, 2 ** 64, 1.5, "x"])


def values(code):
    return [value(code) for _ in range(pick(range(4)))]


def index():
    return pick([None, 0, 1, 2, 3, -1, -2, -3, 5, 100, -100])


def key():
    if pick("ab") == "a":
        return slice(index(), index(), pick([None, 1, 2, 3, -1, -2]))
    return pick([0, 1, 2, -1, -2, 5, -100, "x", 1.5, None, Index()])


def store(a, k, v):
    a[k] = v


def remove(a, k):
    del a[k]


for trial in range(400):
    code = pick(array.typecodes)
    a = A(code)
    for step in range(12):
        other = A(code)
        try:
            other.extend(values(code))
        except Exception as error:
            print("other", type(error).__name__, error)
        k, v, n = key(), value(code), pick([0, 1, 2, 3, -1])
        rest = values(code)
        name, operation = pick([
            ("getitem", lambda: a[k]), ("setitem", lambda: store(a, k, v)), ("setslice", lambda: store(a, k, other)),
            ("delitem", lambda: remove(a, k)), ("append", lambda: a.append(v)), ("insert", lambda: a.insert(n, v)),
            ("pop", lambda: a.pop(n)), ("remove", lambda: a.remove(v)), ("index", lambda: a.index(v, n)),
            ("count", lambda: a.count(v)), ("contains", lambda: v in a), ("reverse", lambda: a.reverse()),
            ("add", lambda: a + other), ("extend", lambda: a.extend(other)), ("iadd", lambda: operator.iadd(a, other)),
            ("mul", lambda: a * n), ("imul", lambda: operator.imul(a, n)), ("compare", lambda: (a == other, a < other)),
            ("fromlist", lambda: a.fromlist(rest)), ("extend list", lambda: a.extend(rest)),
            ("new", lambda: A(code, rest)), ("copy", lambda: copy.copy(a)), ("append", lambda: a.append(v)),
            ("extend", lambda: a.extend(other)), ("append", lambda: a.append(v)),
        ])
        print(name, end=" ")
        show(operation)
        if len(a) > 30:
            del a[5:]
    print(code, ascii(a.tolist()), a.tobytes())
