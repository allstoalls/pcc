"""memoryview: views, items, slices, casts, release and every error message.

Each line names one case, so a difference from CPython reads by itself.
tests/python/test_binding_programs_match_cpython.py compares the two outputs.
"""
import copy
import gc
import weakref


def attempt(label, action):
    try:
        result = action()
    except Exception as error:
        print(label, "!", type(error).__name__, error)
    else:
        print(label, "=", repr(result))


def store(view, key, value):
    view[key] = value
    return view.obj


def drop(view, key):
    del view[key]


def fresh(size=6):
    return bytearray(b"abcdefghijklmnop"[:size])


# ---- memoryview as an ordinary value
make = memoryview
attempt("variable", lambda: (type(make(b"abc")) is memoryview, make(b"abc")[1], make(b"abc").obj))
attempt("variable int", lambda: make(3))
attempt("direct int", lambda: memoryview(3))
attempt("no argument", lambda: make())
attempt("two arguments", lambda: make(b"a", b"b"))
attempt("keyword", lambda: bytes(memoryview(object=b"kw")))
attempt("wrong keyword", lambda: make(source=b"kw"))
for kind in (bytes, bytearray, memoryview):
    attempt("kind " + kind.__name__, lambda: (type(kind(b"xy")).__name__, bytes(kind(b"xy"))))
attempt("map", lambda: [view.nbytes for view in map(memoryview, (b"a", b"bcd"))])
attempt("new", lambda: memoryview.__new__(memoryview, b"a").tolist())
def subclass():
    class View(memoryview):
        pass
    return View


attempt("subclass", subclass)
attempt("subclass type", lambda: type("View", (memoryview,), {}))
attempt("type", lambda: (memoryview.__name__, memoryview.__mro__, memoryview[int]))
attempt("names", lambda: [name for name in dir(memoryview) if not name.startswith("_")])
attempt("repr", lambda: repr(memoryview(b"a")).startswith("<memory at 0x"))
attempt("copy", lambda: copy.copy(memoryview(b"a")))

# ---- attributes
for label, view in (
        ("bytes", memoryview(b"abcdef")), ("bytearray", memoryview(fresh())), ("empty", memoryview(b"")),
        ("part", memoryview(fresh())[1:4]), ("step", memoryview(fresh())[::2]),
        ("reversed", memoryview(fresh())[::-1]), ("empty reversed", memoryview(b"abc")[3:3:-1]),
        ("short", memoryview(fresh()).cast("h")), ("grid", memoryview(fresh()).cast("B", [2, 3])),
        ("zero", memoryview(b"a").cast("B", []))):
    print(label, view.readonly, view.itemsize, view.nbytes, view.format, view.ndim, view.shape,
          view.strides, view.suboffsets, view.c_contiguous, view.f_contiguous, view.contiguous,
          view.tobytes(), view.tolist(), view.hex())
view = memoryview(fresh())
attempt("attribute store", lambda: setattr(view, "readonly", True))
attempt("attribute missing", lambda: view.missing)
attempt("attribute new", lambda: setattr(view, "missing", 1))

# ---- items and slices share the memory
data = fresh()
view = memoryview(data)
attempt("item", lambda: (view[0], view[-1], view[True]))
attempt("item outside", lambda: view[6])
attempt("item before", lambda: view[-7])
attempt("item float", lambda: view[1.5])
attempt("item text", lambda: view["a"])
attempt("slice text", lambda: view["a":])
attempt("store", lambda: store(view, 0, 65))
attempt("store last", lambda: store(view, -1, 90))
attempt("store slice", lambda: store(view, slice(1, 3), b"BC"))
attempt("store step", lambda: store(view, slice(None, None, 2), b"135"))
attempt("store view", lambda: store(view, slice(0, 3), view[3:6]))
attempt("store overlap", lambda: store(view, slice(0, 5), view[1:6]))
attempt("store reversed", lambda: store(view, slice(None, None, -1), view))
attempt("store big", lambda: store(view, 0, 256))
attempt("store negative", lambda: store(view, 0, -1))
attempt("store text", lambda: store(view, 0, "a"))
attempt("store float", lambda: store(view, 0, 1.0))
attempt("store outside", lambda: store(view, 10, 1))
attempt("store short", lambda: store(view, slice(1, 3), b"B"))
attempt("store int slice", lambda: store(view, slice(0, 2), 5))
attempt("store list slice", lambda: store(view, slice(0, 2), [1, 2]))
attempt("readonly item", lambda: store(memoryview(b"abc"), 0, 1))
attempt("readonly slice", lambda: store(memoryview(b"abc"), slice(0, 1), b"x"))
attempt("toreadonly", lambda: (view.toreadonly().readonly, view.readonly))
attempt("toreadonly store", lambda: store(view.toreadonly(), 0, 1))
attempt("delete", lambda: drop(view, 0))
attempt("delete slice", lambda: drop(view, slice(0, 1)))
attempt("readonly delete", lambda: drop(memoryview(b"abc"), 0))


def alias():
    base = fresh()
    part = memoryview(base)[2:5]
    part[0] = 48
    again = part[1:]
    again[0] = 49
    base[4] = 50
    return base, bytes(part), again.tolist(), part.obj is base, memoryview(again).obj is base


attempt("alias", alias)
attempt("multiple", lambda: view[0, 1])
grid = memoryview(fresh()).cast("B", [2, 3])
attempt("grid item", lambda: (grid[1, 2], grid[-1, 0]))
attempt("grid store", lambda: (store(grid, (1, 2), 33), grid.tolist()))
attempt("grid row", lambda: grid[0])
attempt("grid short", lambda: grid[0,])
attempt("grid outside", lambda: grid[2, 0])
attempt("grid iter", lambda: list(grid))
attempt("grid len", lambda: len(grid))
zero = memoryview(b"a").cast("B", [])
attempt("zero item", lambda: (zero[()], zero[...].ndim))
attempt("zero index", lambda: zero[0])
attempt("zero len", lambda: len(zero))
attempt("zero iter", lambda: list(zero))

# ---- cast and element formats
for code, values in (
        ("b", (-128, 127)), ("B", (0, 255)), ("h", (-32768, 32767)), ("H", (0, 65535)),
        ("i", (-2 ** 31, 2 ** 31 - 1)), ("I", (0, 2 ** 32 - 1)), ("l", (-5, 7)), ("L", (5, 7)),
        ("q", (-2 ** 63, 2 ** 63 - 1)), ("Q", (0, 2 ** 64 - 1)), ("n", (-1, 1)), ("N", (1, 2)),
        ("f", (0.5, float("inf"))), ("d", (1e300, -0.0)), ("e", (1.5, -2.0)),
        ("?", (True, False)), ("c", (b"x", b"\0")), ("@I", (3, 4))):
    base = bytearray(16)
    view = memoryview(base).cast(code)
    view[0], view[1] = values
    print("format", code, view.format, view.itemsize, len(view), view[0], view.tolist()[1], base.hex())
for code, value in (("b", 128), ("H", 65536), ("i", 2 ** 31), ("Q", -1), ("Q", 2 ** 64), ("f", "1"),
                    ("d", None), ("c", b"ab"), ("c", 3), ("I", 1.5)):
    attempt("range " + code + " " + repr(value), lambda: store(memoryview(bytearray(8)).cast(code), 0, value))
quads = memoryview(bytearray(range(16)))
attempt("cast length", lambda: memoryview(bytearray(7)).cast("I"))
attempt("cast format", lambda: quads.cast("<I"))
attempt("cast unknown", lambda: quads.cast("z"))
attempt("cast type", lambda: quads.cast(3))
attempt("cast none", lambda: quads.cast())
attempt("cast step", lambda: quads[::2].cast("H"))
attempt("cast between", lambda: quads.cast("H").cast("I"))
attempt("cast back", lambda: quads.cast("H").cast("B")[3])
attempt("cast shape", lambda: quads.cast("I", [2, 2]).tolist())
attempt("cast tuple", lambda: quads.cast("B", shape=(2, 2, 4))[1, 1, 3])
attempt("cast product", lambda: quads.cast("B", [3, 5]))
attempt("cast text shape", lambda: quads.cast("B", ["2", 8]))
attempt("cast zero shape", lambda: quads.cast("B", [0, 16]))
attempt("cast bad shape", lambda: quads.cast("B", 16))
attempt("cast grid", lambda: quads.cast("B", [4, 4]).cast("B", [2, 8]))
attempt("cast flat", lambda: quads.cast("B", [4, 4]).cast("H").shape)
attempt("fortran", lambda: grid.tobytes("F"))
attempt("order", lambda: (grid.tobytes(None), grid.tobytes(order="A")))
attempt("order text", lambda: grid.tobytes("X"))
attempt("order int", lambda: grid.tobytes(5))
attempt("hex", lambda: (view.hex(":"), quads[:4].hex(sep="-", bytes_per_sep=2)))

# ---- comparison, hashing, searching and iteration
data = fresh()
view = memoryview(data)
nan = memoryview(bytearray(8)).cast("d")
nan[0] = float("nan")
attempt("equal", lambda: (view == data, data == view, view == memoryview(bytes(data)), view != b"zz"))
attempt("equal other", lambda: (view == 5, view == "abcdef", view == None, view != 5))
attempt("equal formats", lambda: (view.cast("b") == view, view.cast("c") == view, view.cast("H") == view))
attempt("equal nan", lambda: (nan == nan, nan != nan))
attempt("equal step", lambda: view[::2] == b"ace")
attempt("equal grid", lambda: view.cast("B", [2, 3]) == data)
attempt("order bytes", lambda: view < b"b")
attempt("order bytearray", lambda: (memoryview(b"a") < bytearray(b"b"), bytearray(b"b") > memoryview(b"a")))
attempt("hash", lambda: (hash(memoryview(b"ab")) == hash(b"ab"), {memoryview(b"a"): 1}[b"a"]))
attempt("hash writable", lambda: hash(view))
attempt("hash format", lambda: hash(memoryview(b"ab").cast("H")))
attempt("contains", lambda: (97 in view, 7 in view, b"a" in view))
attempt("iterate", lambda: (list(view), list(reversed(view)), sorted(view[::-1]), sum(view), max(view)))
attempt("enumerate", lambda: [(index, value) for index, value in enumerate(view[4:])])
attempt("unpack", lambda: (lambda *items: items)(*view[:3]))
attempt("zip", lambda: list(zip(view, view.cast("H"))))
attempt("index", lambda: (view.index(98), view.index(98, 1, 3), view.index(102, -1)))
attempt("index missing", lambda: view.index(98, 2))
attempt("index none", lambda: view.index(97, None))
attempt("index empty", lambda: view.index())
attempt("count", lambda: (memoryview(b"abca").count(97), view.count("a")))
attempt("truth", lambda: (bool(memoryview(b"")), bool(view), bool(grid)))

# ---- views where bytes are expected
odd = memoryview(b"a1b2")[1::2]
attempt("bytes", lambda: (bytes(odd), bytearray(odd), bytes(grid)))
attempt("join", lambda: b"-".join([memoryview(b"ab")[1:], b"c"]))
attempt("join step", lambda: b"-".join([odd]))
attempt("add", lambda: (b"a" + memoryview(b"bc")[1:], bytearray(b"a") + view[:1]))
attempt("add step", lambda: b"a" + odd)
attempt("multiply", lambda: view * 2)
attempt("text", lambda: (str(memoryview(b"abc")[1:], "ascii"), b"%b" % odd))
attempt("text step", lambda: str(odd, "ascii"))
attempt("numbers", lambda: (int(memoryview(b"123")[1:]), float(memoryview(b"1.5")[:3]), int(memoryview(b"ff"), 16)))
attempt("numbers step", lambda: int(odd))
attempt("from bytes", lambda: int.from_bytes(memoryview(b"\x01\x02\x03")[1:], "big"))
attempt("from bytes step", lambda: int.from_bytes(odd, "big"))
attempt("search", lambda: (b"abc".find(memoryview(b"xbc")[1:]), b"abc".startswith(memoryview(b"ab"))))
attempt("search step", lambda: b"abc".find(odd))
attempt("split", lambda: (b"a,b".split(memoryview(b",")), b"a,b".replace(memoryview(b"x,")[1:], b"-")))
attempt("from hex", lambda: bytes.fromhex(memoryview(b"6162")))


def grow(change):
    target = bytearray(b"zz")
    change(target)
    return target


def add_in_place(target):
    target += memoryview(b"abc")[1:]


def store_slice(target):
    target[0:1] = memoryview(b"abc")[1:]


def store_slice_step(target):
    target[0:1] = odd


def store_item(target):
    target[1] = 63


def delete_item(target):
    del target[0]


attempt("extend", lambda: grow(lambda target: target.extend(memoryview(b"abc")[1:])))
attempt("extend step", lambda: grow(lambda target: target.extend(odd)))
attempt("add in place", lambda: grow(add_in_place))
attempt("slice in place", lambda: grow(store_slice))
attempt("slice in place step", lambda: grow(store_slice_step))

# ---- release, with, and exports of a bytearray
view = memoryview(fresh())
view.release()
view.release()
for label, action in (
        ("item", lambda: view[0]), ("store", lambda: store(view, 0, 1)), ("len", lambda: len(view)),
        ("nbytes", lambda: view.nbytes), ("obj", lambda: view.obj), ("bytes", lambda: bytes(view)),
        ("tolist", lambda: view.tolist()), ("iter", lambda: list(view)), ("again", lambda: memoryview(view)),
        ("truth", lambda: bool(view)), ("hash", lambda: hash(view)), ("join", lambda: b"".join([view])),
        ("find", lambda: b"ab".find(view)), ("text", lambda: str(view, "ascii")), ("extend", lambda: grow(lambda target: target.extend(view))),
        ("number", lambda: int(view)), ("concat", lambda: b"a" + view),
        ("equal", lambda: (view == b"abcdef", view == view)), ("enter", lambda: view.__enter__()),
        ("repr", lambda: repr(view).startswith("<released memory at 0x"))):
    attempt("released " + label, action)


def context():
    data = fresh()
    with memoryview(data) as view:
        size = len(view)
    data.append(1)
    return size, view.nbytes


def exported(change):
    data = fresh()
    view = memoryview(data)[1:3]
    try:
        change(data)
    finally:
        view.release()
        data.append(33)
        print("grown", data)


attempt("context", context)
for label, change in (("append", lambda data: data.append(1)), ("extend", lambda data: data.extend(b"ab")),
                      ("clear", lambda data: data.clear()), ("delete", delete_item),
                      ("item", store_item)):
    attempt("exported " + label, lambda: exported(change))


class Releases:
    def __init__(self, view):
        self.view = view

    def __index__(self):
        self.view.release()
        return 1


view = memoryview(fresh())
hashed = memoryview(b"ab")
attempt("hash kept", lambda: (hash(hashed) == hash(b"ab"), hashed.release(), hash(hashed) == hash(b"ab")))
attempt("release while storing", lambda: store(view, 0, Releases(view)))
view = memoryview(fresh())
attempt("release while indexing", lambda: view[Releases(view)])
view = memoryview(fresh())
part = view[2:]
view.release()
attempt("other view", lambda: (part.tobytes(), part.obj))


# ---- a view, its slices and its casts keep the exporter alive
def lifetime():
    base = bytearray(b"kept" * 64)
    parts = [memoryview(base)[index:index + 4] for index in range(0, 16, 4)]
    words = memoryview(base).cast("I")
    del base
    gc.collect()
    churn = [bytearray(256) for _ in range(200)]
    del churn
    gc.collect()
    first = parts.pop(0)
    owner = first.obj
    del first, parts
    gc.collect()
    return bytes(owner[:4]), len(owner), words[0] == int.from_bytes(b"kept", "little"), words.obj is owner


attempt("lifetime", lifetime)


class Token:
    pass


def cycle():
    token = Token()
    token.view = memoryview(bytearray(b"cycle"))[1:]
    token.self = token
    seen = weakref.ref(token)
    kept = token.view
    del token
    gc.collect()
    return seen() is None, bytes(kept)


attempt("cycle", cycle)


# ---- typed code
def total(view: memoryview) -> int:
    result = 0
    for index in range(len(view)):
        result += view[index]
    return result


def fill(view: memoryview, value: int) -> None:
    for index in range(0, len(view), 2):
        view[index] = value
    view[1:3] = b"\x07\x08"


typed = bytearray(8)
fill(memoryview(typed)[1:7], 5)
print("typed", typed, total(memoryview(typed)), total(memoryview(typed)[2:4]), [value + 1 for value in memoryview(typed)])
