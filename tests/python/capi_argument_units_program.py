import warnings

import argparse_probe as probe


def show(label, function, *args):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            result = repr(function(*args))
        except Exception as error:
            result = type(error).__name__ + ": " + str(error)
    print(label, result, [str(w.message) for w in caught] or "")


class Index:
    def __index__(self):
        return 7


class Float:
    def __float__(self):
        return 2.5


class Text(str):
    pass


INTS = [0, -1, 255, 256, 32767, -32768, 32768, 2147483647, 2147483648, -2147483649, 2 ** 63 - 1, 2 ** 63, -2 ** 63 - 1,
        2 ** 64 + 5, True, Index(), 1.5, "7", None]
for unit in "bBhHiIlkLKn":
    for value in INTS:
        name = value if not isinstance(value, Index) else "Index"
        show(f"{unit} {name!r}", probe.one, unit, (value,))
for unit in "fdD":
    for value in (1, 0.1, 2 ** 70, 1 + 2j, Float(), Index(), "x", None):
        name = value if not isinstance(value, (Index, Float)) else type(value).__name__
        show(f"{unit} {name!r}", probe.one, unit, (value,))
TEXTS = ["", "abc", "h\u00e9", "a\0b", Text("sub"), b"", b"abc", b"a\0b", bytearray(b"ba"), memoryview(b"view"),
         memoryview(bytearray(b"wv")), None, 5, ["l"], "x", b"y", bytearray(b"z")]
for unit in ("c", "C", "p", "U", "S", "Y", "O", "O!", "s", "z", "y", "s#", "z#", "y#", "s*", "z*", "y*", "w*", "es", "et",
             "es#", "et#"):
    for value in TEXTS:
        name = repr(value) if not isinstance(value, memoryview) else "memoryview"
        if unit == "O" and name == "memoryview":
            continue
        show(f"{unit} {name}", probe.one, unit, (value,))
show("O! dict", probe.one, "O!", ({1: 2},))
for value in (4, 3, 200, "x"):
    show(f"O& {value!r}", probe.one, "O&", (value,))
show("cleanup", probe.one, "O&O&", (200, 3))
show("cleanup", probe.one, "O&O&", (4, 3))
show("cleanup", probe.one, "O&O&", (200, 300))
show("count", probe.one, "i", ())
show("count", probe.one, "i", (1, 2))

show("shape", probe.shape, "OO", (1, 2))
show("shape", probe.shape, "O|OO:named", (1,))
show("shape", probe.shape, "O|OO:named", ())
show("shape", probe.shape, "O|OO:named", (1, 2, 3, 4))
show("shape", probe.shape, "OO;custom message", (1,))
show("shape", probe.shape, "(OO)O", ((1, 2), 3))
show("shape", probe.shape, "(OO)O", ([1, 2], 3))
show("shape", probe.shape, "(OO)O:nested", ((1,), 3))
show("shape", probe.shape, "(OO)O:nested", (5, 3))
show("shape", probe.shape, "(OO)O:nested", ("ab", 3))
show("shape", probe.shape, "(OO)O:nested", ([1], 3))
show("shape", probe.shape, "O(O(OU))", (1, (2, (3, "four"))))
show("shape", probe.shape, "O(O(OU)):deep", (1, (2, (3, 4))))
show("shape", probe.shape, "O(O(OU));sorry", (1, (2, (3, 4))))
show("shape", probe.shape, ":empty", ())
show("shape", probe.shape, ":empty", (1,))
show("shape", probe.shape, "OO", [1, 2])
show("shape", probe.shape, "OQ", (1, 2))

show("mixed", probe.mixed, 1, (2, "x"))
show("mixed", probe.mixed, 1, (2, "x"), 4)
show("mixed", probe.mixed, 1, (2, "x"), 4.25, 9)
show("mixed", probe.mixed, 1, (2, 3))
show("mixed", probe.mixed, 1, (2, "x"), "y")
show("mixed", probe.mixed, 1, [2, "x"])
show("single", probe.single, 5)
show("single", probe.single, "5")
show("single", probe.single, (1, 2))
show("single", probe.single, (1, 2, 3))

CALLS = [((), None), ((1,), None), ((1, 2), None), ((1, 2, 3), None), ((1, 2, 3, 4), None), ((), {"a": 1}),
         ((), {"b": 2}), ((1,), {"b": 2}), ((1,), {"c": 3}), ((1,), {"b": 2, "c": 3}), ((1,), {"a": 1}),
         ((1, 2), {"b": 2}), ((1, 2), {"a": 2}), ((1,), {"zz": 2}), ((1, 2), {"zz": 2}), ((), {"a": 1, "b": 2, "c": 3, "d": 4}),
         ((1,), {5: 2}), ((1, [2], 3), None), ((1,), {"b": [2], "c": 3}), ((1,), {"b": [2], "c": "x"}),
         ((1, (2, 3)), None), ((1, (2, 3)), {"c": 4}), ((1, (2,)), {})]
for kind in range(10):
    for args, kwargs in CALLS:
        show(f"keywords {kind} {args} {kwargs}", probe.keywords, kind, args, kwargs)

for named in (1, 0):
    for least, most, args in ((1, 2, ()), (1, 2, (1,)), (1, 2, (1, 2, 3)), (2, 2, (1,)), (1, 1, (1, 2)), (0, 0, ()), (0, 3, (int, 2))):
        show(f"unpack {named} {least} {most} {args}", probe.unpack, named, least, most, args)
show("unpack", probe.unpack, 1, 1, 1, [1])
